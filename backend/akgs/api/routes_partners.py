"""Brand Partnerships page. Approve & Send is the only way a letter leaves, and it carries the exact text he saw."""
from __future__ import annotations

import hashlib
import re
import subprocess
import sys

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import activity, settings
from ..config import get_config
from ..jobs.core import enqueue
from ..models import Job
from ..partners import engine, mailbox, web
from ..partners.catalog import CATEGORIES
from ..partners.wishlist import ARABIC, COUNTRY_AR
from ..partners.models import Company, Event, Letter, ensure
from .deps import Auth, client_ip, get_db

def _tables(db: Session = Depends(get_db)):
    ensure(db)


router = APIRouter(prefix="/api/partners", dependencies=[Auth, Depends(_tables)])


def _z(d):
    return d.isoformat() + "Z" if d else None


def _letter(x: Letter) -> dict:
    return {"id": x.id, "kind": x.kind, "status": x.status, "address": x.address, "subject": x.subject, "body": x.body, "info": x.info or {}, "at": _z(x.sent_at or x.at), "how": x.how}


def _row(c: Company, letters: list[Letter]) -> dict:
    d = c.data or {}
    p = engine.letters.pick(d, c.category)
    sent = [x for x in letters if x.status == "sent"]
    answers = [x for x in letters if x.kind == "in"]
    asks = {f["key"]: f["ar"] for x in answers for f in (x.info or {}).get("found") or [] if f["key"] in ("rights", "exclusive", "shipping", "refund", "loan", "deposit", "discount")}
    return {"id": c.id, "name": c.name, "domain": c.domain, "category": CATEGORIES.get(c.category, ("أخرى",))[0], "stage": c.stage, "score": c.score, "source": c.source, "note": c.note, "updated_at": _z(c.updated_at), "logo": d.get("logo"),
            "product": p, "waiting": next((x.kind for x in letters if x.status == "draft"), None), "mails_before": d.get("mails_before"),
            "website": d.get("website"), "instagram": (d.get("social") or {}).get("instagram"), "account": d.get("account"), "country": COUNTRY_AR.get(d.get("country") or "", d.get("country")), "his": bool(d.get("his")),
            "latest": [x["title"] for x in (d.get("products") or [])[:3]], "idea": (ARABIC.get(c.category) or ARABIC["other"])[1][c.id % 2],
            "price": p.get("price") if p else None, "asks": asks, "last_contact": _z(max((x.sent_at for x in sent if x.sent_at), default=None)), "answers": len(answers)}


def _get(db: Session, cid: int) -> Company:
    c = db.get(Company, cid)
    if c is None:
        raise HTTPException(404, "ما لقيت الشركة")
    return c


@router.get("")
def board(db: Session = Depends(get_db)):
    engine.prepare(db)
    by: dict[int, list[Letter]] = {}
    for x in db.query(Letter).order_by(Letter.id):
        by.setdefault(x.company_id, []).append(x)
    rows = [_row(c, by.get(c.id, [])) for c in db.query(Company).filter(Company.stage != "queued").order_by(Company.score.desc(), Company.id)]
    busy = db.query(Job.id).filter(Job.kind == "partners_scan", Job.status.in_(("queued", "running"))).first() is not None
    return {"companies": rows, "queued": db.query(Company.id).filter(Company.stage == "queued").count(), "high": engine.HIGH, "mail": mailbox.state(db), "last": settings.get(db, engine.K_LAST), "phone": settings.get(db, engine.K_PHONE), "searching": busy,
            "categories": {k: v[0] for k, v in CATEGORIES.items()}}


@router.get("/{cid}/picture/{which}")
def picture(cid: int, which: str, db: Session = Depends(get_db)):
    """which: logo, or the number of a product. Only addresses found on the company's own website; kept on this computer."""
    d = _get(db, cid).data or {}
    if which == "logo":
        url = d.get("logo")
    else:
        ps = d.get("products") or []
        url = ps[int(which)].get("image") if which.isdigit() and int(which) < len(ps) else None
    if not url:
        raise HTTPException(404, "no picture")
    db.commit()
    folder = get_config().data_dir / "partners"
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / (hashlib.sha256(url.encode()).hexdigest()[:32] + ".png")
    if not f.exists():
        b = web.picture(url)
        if b is None:
            raise HTTPException(404, "no picture")
        f.write_bytes(b)
    return FileResponse(f, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/{cid}")
def company(cid: int, db: Session = Depends(get_db)):
    c = _get(db, cid)
    L = db.query(Letter).filter(Letter.company_id == cid).order_by(Letter.id).all()
    ps = sorted(((c.data or {}).get("products") or []), key=lambda p: -engine.letters.suits(p, c.category))      # the pictures follow this order too
    return {**_row(c, L), "reasons": c.reasons, "data": {**(c.data or {}), "products": [{**p, "n": (c.data["products"]).index(p)} for p in ps[:12]]}, "handles": c.handles, "examined_at": _z(c.examined_at), "letters": [_letter(x) for x in L if x.status != "dropped"],
            "events": [{"at": _z(e.at), "who": e.who, "text": e.text} for e in db.query(Event).filter(Event.company_id == cid).order_by(Event.id.desc()).limit(60)]}


class LetterBody(BaseModel):
    subject: str = Field(max_length=300)
    body: str = Field(max_length=8000)
    address: str | None = Field(default=None, max_length=200)
    how: str = "mail"
    lang: str | None = None                      # which of the two versions he approved


@router.post("/letters/{lid}/approve")
def approve(lid: int, b: LetterBody, db: Session = Depends(get_db)):
    if b.how not in ("mail", "hand"):
        raise HTTPException(400, "how must be mail or hand")
    try:
        lt = engine.approve(db, lid, subject=b.subject, body=b.body, address=b.address, how=b.how, lang=b.lang)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    if lt.status == "approved":
        enqueue(db, "partners_send", {}, priority=8, dedupe_key="partners_send", trigger="owner")
    return _letter(lt)


def _mac(cmd: list[str], text: str | None = None) -> bool:
    try:
        return subprocess.run(cmd, input=text.encode() if text is not None else None, env={"LC_CTYPE": "UTF-8", "PATH": "/usr/bin:/bin"}, capture_output=True, timeout=8, check=False).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


@router.post("/letters/{lid}/chat")
def chat(lid: int, b: LetterBody, request: Request, db: Session = Depends(get_db)):
    """One press on his computer: the exact text is approved and copied, and that company's chat opens in his own browser. The last step, pasting and
    sending, stays his: Meta lets no app start a conversation, and this app has no access to messages. From his phone the page copies and opens by itself."""
    lt = db.get(Letter, lid)
    ig = engine.account(_get(db, lt.company_id)) if lt is not None else None
    if ig is None or not re.fullmatch(r"[A-Za-z0-9_.]{1,30}", ig["name"]):
        raise HTTPException(400, "ما عندي حسابهم في إنستغرام")
    try:
        lt = engine.approve(db, lid, subject=b.subject, body=b.body, address=b.address, how="hand", lang=b.lang, opened=True)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    here = sys.platform == "darwin" and client_ip(request) in ("127.0.0.1", "::1") and not request.headers.get("x-forwarded-for")
    copied = here and _mac(["/usr/bin/pbcopy"], lt.body)
    opened = copied and _mac(["/usr/bin/open", f"https://ig.me/m/{ig['name']}"])
    return {**_letter(lt), "copied": copied, "opened": opened}


@router.post("/letters/{lid}/save")
def save(lid: int, b: LetterBody, db: Session = Depends(get_db)):
    lt = db.get(Letter, lid)
    if lt is None or lt.status != "draft":
        raise HTTPException(400, "هالرسالة انتهت")
    lt.subject, lt.body, lt.address = b.subject.strip(), b.body.strip(), (b.address or "").strip() or None
    if b.lang in ("ar", "en"):
        old = lt.info or {}
        ours = {b.lang: (old.get(b.lang) or {}).get("body") or "", **(old.get("ours") or {})}       # how the app wrote it, to learn from his change
        lt.info = {**old, "ours": ours, "lang": b.lang, b.lang: {"subject": lt.subject, "body": lt.body}}
    lt.info = {**(lt.info or {}), **engine.letters.check(lt.body, engine.facts(db), lt.kind)}
    return _letter(lt)


@router.post("/letters/{lid}/drop")
def drop(lid: int, db: Session = Depends(get_db)):
    lt = db.get(Letter, lid)
    if lt is None or lt.status not in ("draft", "unsure"):
        raise HTTPException(400, "هالرسالة انتهت")
    lt.status = "dropped"
    return {"ok": True}


class Unsure(BaseModel):
    sent: bool


@router.post("/letters/{lid}/settle")
def settle(lid: int, b: Unsure, db: Session = Depends(get_db)):
    """He says whether a letter really went out: one that was interrupted, or one that he marked as sent by hand and did not send."""
    lt = db.get(Letter, lid)
    if lt is not None and lt.status == "sent" and lt.how == "hand" and not b.sent and not db.query(Letter.id).filter(Letter.company_id == lt.company_id, Letter.kind == "in").first():
        engine.not_sent(db, _get(db, lt.company_id), lt)
        return _letter(lt)
    if lt is None or lt.status != "unsure":
        raise HTTPException(400, "هالرسالة انتهت")
    lt.info = {k: v for k, v in (lt.info or {}).items() if k != "error"}
    if b.sent:
        lt.status, lt.sent_at = "sent", lt.approved_at
        engine._went_out(db, _get(db, lt.company_id), lt)
    else:
        lt.status, lt.approved_at = "draft", None
    return _letter(lt)


class Move(BaseModel):
    stage: str
    note: str | None = Field(default=None, max_length=1000)


@router.post("/{cid}/stage")
def stage(cid: int, b: Move, db: Session = Depends(get_db)):
    try:
        c = engine.move(db, _get(db, cid), b.stage, b.note)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"stage": c.stage}


@router.post("/{cid}/write")
def write(cid: int, db: Session = Depends(get_db)):
    lt = engine.write_first(db, _get(db, cid))
    if lt is None:
        raise HTTPException(400, "في رسالة موجودة لهالشركة")
    return _letter(lt)


@router.post("/{cid}/look")
def look(cid: int, db: Session = Depends(get_db)):
    """Read their website again now."""
    c = _get(db, cid)
    ok = engine.examine(db, c)
    return {"ok": ok, "note": c.note}


class Answer(BaseModel):
    text: str = Field(min_length=5, max_length=12000)


@router.post("/{cid}/answer")
def answer(cid: int, b: Answer, db: Session = Depends(get_db)):
    """Their answer, pasted by him (they wrote on Instagram, or the mailbox is not connected)."""
    from ..models import utcnow
    c = _get(db, cid)
    last = db.query(Letter).filter(Letter.company_id == cid, Letter.status == "sent").order_by(Letter.id.desc()).first()
    lt = engine.take_in(db, c, sender=(last.address if last else None) or "", subject=last.subject if last else c.name, text=b.text, message_id=None, at=utcnow())
    return _letter(lt)


class New(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    website: str = Field(default="", max_length=200)
    instagram: str = Field(default="", max_length=60)
    category: str


@router.post("")
def add(b: New, db: Session = Depends(get_db)):
    engine.prepare(db)
    site, ig = b.website.strip(), b.instagram.strip().lstrip("@").lower().rstrip("/").split("/")[-1]
    if ig and not re.fullmatch(r"[a-z0-9_.]{2,30}", ig):
        raise HTTPException(400, "اسم حساب إنستغرام مو صحيح")
    if len(site) < 4 and not ig:
        raise HTTPException(400, "اكتب موقعهم أو حسابهم في إنستغرام")
    old = engine.find(db, b.name, site or None, ig or None)
    if old and old.stage != "unverified":
        raise HTTPException(400, f"موجودة عندنا باسم {old.name}")
    if old:                                                      # he knows their real website or account
        old.category = b.category
        if site:
            if not engine.find(db, None, site):
                engine.move_site(db, old, b.name, site)
        else:
            old.stage, old.handles, old.note = "queued", [ig], None
            old.data = {k: v for k, v in (old.data or {}).items() if k != "start"}
        c = old
    else:
        c = engine.add(db, b.name, site or None, b.category, "ضفتها إنت", handles=[ig] if ig else ())
    if c is None:
        raise HTTPException(400, "ما قدرت أضيفها")
    if site:
        engine.examine(db, c)
    else:                                                        # accounts are read by the search job, through Meta's official API
        enqueue(db, "partners_scan", {}, priority=6, dedupe_key="sched:partners_scan", trigger="owner")
    return {"id": c.id, "stage": c.stage, "note": c.note or (None if site else "بفحص الحساب الحين، شوفها بعد دقايق")}


class Phone(BaseModel):
    phone: str = Field(default="", max_length=30)


@router.post("/phone")
def phone(b: Phone, db: Session = Depends(get_db)):
    """The number he wants under his letters. Kept in his own settings on this computer."""
    v = re.sub(r"[^\d+ ]", "", b.phone).strip()
    settings.set_(db, engine.K_PHONE, v or None)
    return {"phone": v or None}


@router.post("/scan")
def scan(db: Session = Depends(get_db)):
    enqueue(db, "partners_scan", {}, priority=6, dedupe_key="sched:partners_scan", trigger="owner")
    return {"queued": True}


class Mail(BaseModel):
    address: str = Field(max_length=200)
    password: str = Field(max_length=200)
    smtp: str | None = Field(default=None, max_length=120)
    imap: str | None = Field(default=None, max_length=120)


@router.post("/mail/connect")
def mail_connect(b: Mail, db: Session = Depends(get_db)):
    try:
        out = mailbox.connect(db, b.address, b.password, b.smtp, b.imap)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    activity.log(db, "partnerships", "Owner connected his mailbox for partnership letters", "ok")
    return out


@router.post("/mail/disconnect")
def mail_disconnect(db: Session = Depends(get_db)):
    return mailbox.disconnect(db)


@router.post("/mail/check")
def mail_check(db: Session = Depends(get_db)):
    enqueue(db, "partners_mail", {}, priority=7, dedupe_key="sched:partners_mail", trigger="owner")
    return {"queued": True}
