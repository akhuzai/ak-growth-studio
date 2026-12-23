"""One place for every decision of the owner. A proposal reaches it only after two other employees checked it; an approved one is
carried out at once and the result is verified and written down."""
from __future__ import annotations

import re
from datetime import timedelta

from sqlalchemy.orm import Session

from .. import activity
from ..models import CalendarItem, Idea, Lesson, Production, Sponsor, StrategyVersion, utcnow
from . import memory, tools
from .models import Proposal, ensure

AI_TALK = re.compile(r"\b(elevate|unleash|unlock|game[- ]?changer|dive into|delve|seamless|synergy|cutting[- ]edge)\b|في عالم|اكتشف سحر|لا تفوت", re.I)
OUTSIDE = re.compile(r"\b(send|sent) (him|her|them|you) a (dm|message)|direct message|رسالة خاصة|على الخاص", re.I)


# --------------------------------------------------------------------------- colleagues check first
def review(db: Session, p: Proposal) -> bool:
    """quality_assurance: is it proven, complete and new? brand_voice: does it sound like him and stay in his rules?"""
    from difflib import SequenceMatcher
    qa, voice = [], []
    if len(p.title.strip()) < 4 or len(p.body.strip()) < 15:
        qa.append("ناقص تفاصيل")
    if p.kind in ("idea", "collab") and p.agent in ("content_planner", "partnerships") and not p.evidence:
        qa.append("ما فيه رقم يثبته")
    t = memory._norm(p.title)
    for o in db.query(Proposal).filter(Proposal.id != p.id, Proposal.kind == p.kind, Proposal.created_at >= utcnow() - timedelta(days=60),
                                       Proposal.status.in_(("pending", "rejected", "done"))):
        if SequenceMatcher(None, t, memory._norm(o.title)).ratio() > 0.85:
            qa.append("رفضته قبل" if o.status == "rejected" else "نفسه موجود")
            break
    if p.kind == "collab" and re.search(r"[؀-ۿ]", p.body) is None and len(p.body) > 1800:
        voice.append("الرسالة طويلة")
    if AI_TALK.search(p.title + " " + p.body):
        voice.append("كلام دعائي مو أسلوبه")
    if OUTSIDE.search(p.body) and p.kind != "collab":
        voice.append("يطلب رسائل خاصة، ممنوع")
    now = utcnow().isoformat(timespec="seconds")
    p.reviews = [{"by": "quality_assurance", "ok": not qa, "note": "، ".join(qa) or "مثبت وجديد", "at": now},
                 {"by": "brand_voice", "ok": not voice, "note": "، ".join(voice) or "على أسلوبه وقوانينه", "at": now}]
    ok = not qa and not voice
    p.status = "pending" if ok else "blocked"
    activity.log(db, "quality_assurance", f"Reviewed: {p.title[:120]}", "ok" if ok else "warn", result="; ".join(r["note"] for r in p.reviews), evidence={"proposal": p.id})
    return ok


def review_new(db: Session) -> dict:
    ensure(db)
    ps = db.query(Proposal).filter_by(status="new").order_by(Proposal.id).limit(30).all()
    ok = sum(review(db, p) for p in ps)
    old = utcnow() - timedelta(days=21)
    gone = db.query(Proposal).filter(Proposal.status == "pending", Proposal.created_at < old).update({"status": "expired"}, synchronize_session=False)
    if ok:
        activity.notify(db, "office_inbox", f"{ok} اقتراح جديد ينتظر قرارك", ps[0].title, level="action", dedupe_key=f"office_inbox:{ps[-1].id}")
    return {"reviewed": len(ps), "passed": ok, "blocked": len(ps) - ok, "expired": gone}


# --------------------------------------------------------------------------- the inbox itself
def _p(p: Proposal) -> dict:
    return {"id": p.id, "kind": p.kind, "agent": p.agent, "title": p.title, "body": p.body, "payload": p.payload, "evidence": p.evidence, "reviews": p.reviews,
            "status": p.status, "created_at": p.created_at.isoformat() + "Z", "decided_at": p.decided_at.isoformat() + "Z" if p.decided_at else None,
            "note": p.note, "result": p.result}


def view(db: Session) -> dict:
    ensure(db)
    from ..studio import daily, factory
    ps = [_p(p) for p in db.query(Proposal).filter_by(status="pending").order_by(Proposal.id.desc())]
    vids = [{"id": s["id"], "kind": "video", "title": s.get("title"), "target": s.get("target") or "youtube"} for s in daily.waiting() + factory.waiting()]
    more = []
    n = db.query(Production).filter_by(stage="ready").count()
    if n:
        more.append({"id": "studio", "kind": "link", "title": f"{n} فيديو خلص من الاستوديو", "to": "/studio"})
    n = db.query(Lesson).filter(Lesson.needs_review.is_(True)).count()
    if n:
        more.append({"id": "lessons", "kind": "link", "title": f"{n} قاعدة ردود تعلمها من تصحيحك", "to": "/brain"})
    s = db.query(StrategyVersion).order_by(StrategyVersion.id.desc()).first()
    if s is not None and getattr(s, "status", "") == "draft":
        more.append({"id": "strategy", "kind": "link", "title": "استراتيجية جديدة", "to": "/reports"})
    from ..partners import engine as partners
    from ..partners.models import ensure as partner_tables
    partner_tables(db)
    n = partners.drafts(db).count()
    if n:
        more.append({"id": "partners", "kind": "link", "title": f"{n} رسالة شراكة تنتظر موافقتك", "to": "/partners", "count": n})
    return {"items": ps + vids + more, "counts": {"proposals": len(ps), "videos": len(vids), "other": len(more)}}


def decide(db: Session, pid: int, verdict: str, *, note: str | None = None, title: str | None = None, body: str | None = None,
           keep: list[str] | None = None) -> dict:
    """The owner's own press. Approve carries it out now; reject is remembered; an edit is remembered and carried out his way."""
    ensure(db)
    p = db.get(Proposal, pid)
    if p is None or p.status != "pending":
        raise ValueError("هذا الاقتراح انتهى")
    if p.kind == "trials" and verdict == "approved" and keep is not None:
        from ..studio import trials
        trials.choose(p, keep)
    changes = {}
    for f, v in (("title", title), ("body", body)):
        if verdict == "approved" and v and v.strip() != getattr(p, f).strip():
            changes[f] = {"from": getattr(p, f)[:500], "to": v.strip()[:500]}
            setattr(p, f, v.strip()[:300] if f == "title" else v.strip())
    memory.decide(db, p.kind, p.id, "edited" if changes else verdict, features={"agent": p.agent, "title": p.title}, changes=changes, note=note)
    p.decided_at, p.note = utcnow(), (note or None) and note[:500]
    if verdict != "approved":
        p.status = "rejected"
        if p.kind == "trials":
            from ..studio import trials
            trials.rejected(db, p)
        if note and len(note.strip()) >= 8:
            memory.remember(db, "content", f"رفض \"{p.title[:80]}\" لأن: {note.strip()[:200]}", source="decision", key=f"decision:proposal:{p.id}")
        activity.log(db, "operations", f"Owner rejected: {p.title[:120]}", "ok", evidence={"proposal": p.id, "note": note})
        return _p(p)
    try:
        with db.begin_nested():
            p.result = carry_out(db, p)
        p.status = "done"
    except Exception as e:  # noqa: BLE001 - said to him, never hidden
        p.status, p.result = "failed", str(e)[:300]
    activity.log(db, "operations", f"Approved and carried out: {p.title[:120]}", "ok" if p.status == "done" else "failed", result=p.result, evidence={"proposal": p.id})
    return _p(p)


def carry_out(db: Session, p: Proposal) -> str:
    if p.kind == "idea":
        i = Idea(title=p.title, description=p.body, source="owner", evidence=p.evidence or {}, status="planned", dedupe_key=f"proposal:{p.id}")
        db.add(i)
        db.flush()
        c = CalendarItem(title=p.title, kind="shoot", stage="TO SHOOT", date=utcnow().replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=3),
                         notes=p.body, idea_id=i.id, created_by="ai", approved=True)
        db.add(c)
        db.flush()
        return f"انحطت في التقويم يوم {c.date:%Y-%m-%d}"
    if p.kind == "collab":
        u, b = (p.payload or {}).get("username"), (p.payload or {}).get("brand") or p.title
        s = db.query(Sponsor).filter(Sponsor.ig_username == u).first() if u else None
        if s is None:
            s = Sponsor(brand=str(b)[:200], ig_username=u, status="prospect", verified_by_owner=False, requirements=p.body)
            db.add(s)
            db.flush()
        return "الرسالة جاهزة للنسخ. إنت ترسلها، البرنامج ما يرسل لأحد"
    if p.kind == "setting":
        from ..intel.chat import apply_action
        return apply_action(db, (p.payload or {})["action"], who="owner (approval)")
    if p.kind == "hire":
        x = p.payload or {}
        bad = tools.check_hire(x)
        if bad:
            raise ValueError(bad)
        e = tools.hire(db, p.title, x["mission"], x["tools"], int(x["every_hours"]), p.body, x.get("goal"))
        if e is None:
            raise ValueError("الفريق وصل الحد أو الموظف موجود")
        return f"توظف، ويشتغل كل {e.every_hours} ساعة"
    if p.kind == "replies":
        from .. import settings
        settings.set_(db, "ai.local_replies", True)
        return "شغال: يرد بالكلام وبأسلوبك، وكل رد ينفحص قبل ما ينزل"
    if p.kind == "trials":
        from ..studio import trials
        return trials.start(db, p)
    if p.kind == "languages":
        from ..crosspost import languages
        from ..jobs.core import enqueue
        items = languages.from_text((p.payload or {}).get("items") or [], p.body)
        if not items:
            raise ValueError("ما في عنوان مترجم")
        p.payload = {"items": items}
        enqueue(db, "youtube_languages", {"proposal": p.id}, priority=6, dedupe_key=f"languages:{p.id}", trigger="owner")
        return f"قاعد ينكتب على {len(items)} فيديوات في يوتيوب"
    if p.kind == "rule":
        m = memory.remember(db, "rule", p.body, source="owner", key=f"rule:proposal:{p.id}")
        if m is None:
            raise ValueError("ما انحفظت القاعدة")
        return "انحفظت كقاعدة دائمة"
    raise ValueError(f"نوع غير معروف: {p.kind}")
