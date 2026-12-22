"""The owner's company: chat with the central AI, one approvals inbox, the team, memory, research, costs."""
from __future__ import annotations

import subprocess
from datetime import timedelta

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import settings
from ..ai import router as ai
from ..jobs.core import enqueue
from ..models import ChatMessage, Sponsor, utcnow
from ..office import brain, director, inbox, memory, research, results, tools
from ..office.models import Decision, Employee, Memory, Mission, Proposal, Report, ensure
from .deps import Auth, get_db

router = APIRouter(prefix="/api/office", dependencies=[Auth])


def _z(d):
    return d.isoformat() + "Z" if d else None


def _msg(m: ChatMessage) -> dict:
    return {"id": m.id, "role": m.role, "text": m.text, "at": _z(m.ts), "info": m.grounding or {}}


class Say(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


@router.get("/chat")
def chat(limit: int = 60, db: Session = Depends(get_db)):
    rows = db.query(ChatMessage).order_by(ChatMessage.id.desc()).limit(max(1, min(limit, 200))).all()[::-1]
    for m in rows:                                                # the app was closed in the middle of an answer
        if (m.grounding or {}).get("state") == "thinking" and m.ts < utcnow() - timedelta(minutes=20):
            m.text, m.grounding = "انقطعت وأنا أفكر. اكتبها مرة ثانية.", {"state": "failed"}
    ids = {i for m in rows for i in (m.grounding or {}).get("proposals") or []}
    ensure(db)
    cards = {p.id: inbox._p(p) for p in db.query(Proposal).filter(Proposal.id.in_(ids))} if ids else {}
    return {"messages": [{**_msg(m), "proposals": [cards[i] for i in (m.grounding or {}).get("proposals") or [] if i in cards]} for m in rows],
            "missions": [{"id": x.id, "goal": x.goal, "steps": x.steps, "status": x.status} for x in db.query(Mission).filter_by(status="running")],
            "ai": ai.available(db, "chat"), "model": ":".join(ai.resolve_route(db, "chat") or ()) or None}


@router.post("/chat")
def say(body: Say, db: Session = Depends(get_db)):
    return _msg(brain.ask(db, body.text))


@router.post("/voice")
async def voice(request: Request, db: Session = Depends(get_db)):
    """A recording from the page; the answer is its text. Made on this computer, nothing is stored or sent out."""
    from starlette.concurrency import run_in_threadpool
    from ..ai import local
    data = await request.body()
    if not 1000 < len(data) < 40_000_000:
        raise HTTPException(400, "التسجيل فاضي أو كبير وايد")
    try:
        return {"text": await run_in_threadpool(local.hear, db, data)}
    except (RuntimeError, OSError, subprocess.SubprocessError, httpx.HTTPError) as e:
        raise HTTPException(503, str(e)[:200]) from e


@router.get("/inbox")
def box(db: Session = Depends(get_db)):
    return inbox.view(db)


class Verdict(BaseModel):
    verdict: str = Field(pattern=r"^(approved|rejected)$")
    note: str | None = Field(default=None, max_length=500)
    title: str | None = Field(default=None, max_length=300)
    body: str | None = Field(default=None, max_length=6000)
    keep: list[str] | None = Field(default=None, max_length=5)     # trials: the versions he left ticked


@router.post("/proposals/{pid}")
def verdict(pid: int, body: Verdict, db: Session = Depends(get_db)):
    try:
        return inbox.decide(db, pid, body.verdict, note=body.note, title=body.title, body=body.body, keep=body.keep)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/company")
def company(db: Session = Depends(get_db)):
    ensure(db)
    rounds = db.query(Report).filter_by(kind="round").order_by(Report.id.desc()).limit(60).all()
    day = db.query(Report).filter_by(kind="day").order_by(Report.id.desc()).first()
    return {"team": director.scorecard(db),
            "hired": [{"id": e.id, "title": e.title, "mission": e.mission, "tools": e.tools, "every_hours": e.every_hours, "why": e.why, "status": e.status, "runs": e.runs,
                       "useful": e.useful, "goal": e.goal and {**e.goal, "label": results.METRICS.get(e.goal["metric"]), "now": results.measure(db, e)}, "cost": round(e.cost_usd, 4), "last": e.last_result, "next": _z(e.next_run_at)} for e in db.query(Employee).order_by(Employee.status, Employee.id)],
            "actions": [{"at": _z(r.at), **a} for r in rounds for a in (r.data or {}).get("actions", [])][:30],
            "last_round": _z(rounds[0].at) if rounds else None, "report": {"at": _z(day.at), "text": day.text} if day else None,
            "budget": ai.budget_status(db), "routing": settings.get(db, "ai.routing"),
            "done": [inbox._p(p) for p in db.query(Proposal).filter(Proposal.status.in_(("done", "failed", "rejected", "blocked"))).order_by(Proposal.id.desc()).limit(25)]}


@router.post("/staff/{eid}/{verb}")
def staff(eid: int, verb: str, db: Session = Depends(get_db)):
    e = db.get(Employee, eid)
    if e is None or verb not in ("dismiss", "rehire", "work"):
        raise HTTPException(404)
    if verb == "work":
        e.next_run_at = utcnow()
        enqueue(db, "office_staff", {}, priority=5, dedupe_key="sched:office_staff", trigger="owner")
    else:
        e.status = "dismissed" if verb == "dismiss" else "active"
    return {"ok": True}


@router.get("/memory")
def mem(db: Session = Depends(get_db)):
    memory.seed(db)
    ds = db.query(Decision).order_by(Decision.id.desc()).limit(40)
    return {"lines": [{"id": m.id, "topic": m.topic, "text": m.statement, "source": m.source, "at": _z(m.updated_at)} for m in
                      db.query(Memory).filter(Memory.active.is_(True)).order_by(Memory.updated_at.desc())],
            "decisions": [{"id": d.id, "at": _z(d.at), "kind": d.kind, "verdict": d.verdict, "about": (d.features or {}).get("title") or (d.features or {}).get("car"),
                           "changes": d.changes, "note": d.note} for d in ds]}


class Line(BaseModel):
    text: str = Field(min_length=6, max_length=400)
    topic: str = "rule"


@router.post("/memory")
def teach(body: Line, db: Session = Depends(get_db)):
    m = memory.remember(db, body.topic, body.text, source="owner")
    if m is None:
        raise HTTPException(400, "ما انحفظت. لا تحط فيها كلمات سر أو أرقام بطاقات")
    return {"id": m.id}


@router.delete("/memory/{mid}")
def forget(mid: int, db: Session = Depends(get_db)):
    m = db.get(Memory, mid)
    if m is None:
        raise HTTPException(404)
    m.active, m.updated_at = False, utcnow()
    return {"ok": True}


@router.get("/center")
def center(seen: bool = False, db: Session = Depends(get_db)):
    from ..office import lead
    r = lead.center(db)
    last = settings.get(db, "office.seen_at") or ""
    if seen and last < (utcnow() - timedelta(hours=4)).isoformat():       # a new visit, not a reload
        settings.set_(db, "office.seen_at", utcnow().isoformat())
    return r


@router.get("/proof")
def proof(db: Session = Depends(get_db)):
    from ..office import lead
    return lead.proof(db)


@router.get("/ai")
def local_ai(db: Session = Depends(get_db)):
    from ..ai import local
    return local.status(db)


class LocalAi(BaseModel):
    candidates: list[str] | None = Field(default=None, max_length=6)
    retest: bool = False


@router.post("/ai")
def local_ai_set(body: LocalAi, db: Session = Depends(get_db)):
    """Other open models to try, or test the installed ones again. Local models only: a cloud name is refused."""
    from ..ai import local
    if body.candidates is not None:
        if any(not local.NAME.match(m) or "cloud" in m for m in body.candidates):
            raise HTTPException(400, "local model names only")
        settings.set_(db, local.K_CAND, body.candidates)
        settings.set_(db, local.K_STATE, {**(settings.get(db, local.K_STATE) or {}), "skip": {}})
    if body.retest:
        settings.set_(db, local.K_BENCH, {})
    enqueue(db, "ai_local", {}, priority=6, dedupe_key="sched:ai_local", trigger="owner")
    return local.status(db)


@router.get("/market")
def market(db: Session = Depends(get_db)):
    return {**research.market_view(db), "why": settings.get(db, research.K_WHY),
            "offers": [inbox._p(p) for p in db.query(Proposal).filter_by(kind="collab").order_by(Proposal.id.desc())],
            "sponsors": [{"brand": s.brand, "username": s.ig_username, "status": s.status} for s in db.query(Sponsor)]}


@router.post("/run/{kind}")
def run(kind: str, db: Session = Depends(get_db)):
    if kind not in tools.SAFE_JOBS and kind not in ("office_direct", "office_review", "office_learn"):
        raise HTTPException(400, "not allowed")
    return {"queued": enqueue(db, kind, {}, priority=6, dedupe_key=f"sched:{kind}", trigger="owner") is not None}
