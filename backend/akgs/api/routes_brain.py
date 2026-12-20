"""Brain API (v3): what the app understands, what it learned, and the owner's teaching tools.

Read-only views of local data plus three owner actions: approve/reject/add a reply rule, teach a missing fact,
run the learning pass now. Nothing here writes to Instagram (likes/replies still go through the action queue).
Public comments only.
"""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import settings
from ..comments import brain, learning
from ..comments import engine as cengine
from ..comments.facts import facts_for_media
from ..intel import pulse
from ..jobs.core import enqueue
from ..models import Comment, Lesson, Media, utcnow
from .deps import Auth, get_db, iso

router = APIRouter(prefix="/api/brain", dependencies=[Auth])


def _post(m: Media | None) -> dict | None:
    if not m:
        return None
    return {"id": m.id, "caption": (m.caption or "")[:300], "type": m.media_product_type or m.media_type,
            "thumbnail_url": m.thumbnail_url, "permalink": m.permalink, "timestamp": iso(m.timestamp),
            "like_count": m.like_count, "comments_count": m.comments_count}


def _comment(c: Comment) -> dict:
    u = c.understanding or {}
    return {"id": c.id, "username": c.username, "text": c.text, "timestamp": iso(c.timestamp), "media_id": c.media_id,
            "intent": c.intent, "sentiment": c.sentiment, "language": c.language, "decision": c.decision,
            "reason": c.decision_reason, "reply": c.ai_reply_text, "reply_status": c.reply_status,
            "like_status": c.like_status, "brain": u.get("brain"), "self_check": u.get("self_check")}


def _lesson(les: Lesson) -> dict:
    return {"id": les.id, "rule": les.summary, "state": les.confidence, "kind": les.epistemic,
            "evidence": les.evidence or {}, "created_at": iso(les.created_at)}


def _pacing(db: Session) -> dict:
    return {"enabled": bool(settings.get(db, "comments.smart_like_pacing", True)),
            "configured_per_hour": int(settings.get(db, "comments.max_likes_per_hour")),
            "per_hour_now": cengine.hourly_limit(db, "like"), "learned_pace": settings.get(db, "comments.like_pace"),
            "spacing_seconds": round(cengine.like_spacing_seconds(db)), "changed_at": settings.get(db, "comments.like_pace_changed_at"),
            "per_day": cengine.like_day_cap(db)}


@router.get("/overview")
def overview(db: Session = Depends(get_db)):
    st = learning.stats(db)
    traces = (db.query(Comment).filter(Comment.from_owner.is_(False), Comment.handled_at.isnot(None))
              .order_by(Comment.handled_at.desc()).limit(40).all())
    gaps = learning.gaps(db)
    return {
        "pulse": pulse.compute(db),
        "account": brain.account_now(db),
        "learning": {"overall": st["overall"], "by_style": st["by_style"], "min_sample": st["min_sample"], "days": st["days"]},
        "lessons": {k: db.query(Lesson).filter(Lesson.kind == "reply_rule", Lesson.confidence == k).count()
                    for k in ("pending", "approved", "rejected")},
        "gaps": {"groups": len(gaps), "comments": sum(g["count"] for g in gaps)},
        "pacing": _pacing(db),
        "switches": {k: bool(settings.get(db, f"comments.{k}", True))
                     for k in ("brain", "self_check", "smart_like_pacing", "pause_on_negative_spike")},
        "recent": [_comment(c) for c in traces if (c.understanding or {}).get("brain")][:12],
    }


@router.get("/comment/{comment_id}")
def comment_brain(comment_id: int, db: Session = Depends(get_db)):
    c = db.get(Comment, comment_id)
    if not c:
        raise HTTPException(404, "comment not found")
    media = db.get(Media, c.media_id) if c.media_id else None
    return {"comment": _comment(c), "post": _post(media), "dossier": brain.dossier(db, c, fresh=True),
            "facts": facts_for_media(db, media), "understanding": {k: (c.understanding or {}).get(k) for k in
                                                                  ("meaning", "dialect", "humor", "sarcasm", "facts_needed", "risk", "qc")}}


@router.get("/posts")
def posts(limit: int = 12, db: Session = Depends(get_db)):
    out = []
    for m in db.query(Media).filter(Media.is_story.is_(False)).order_by(Media.timestamp.desc()).limit(max(1, min(limit, 40))):
        brief = (m.features or {}).get("brief") or {}
        out.append({**_post(m), "state": brain.post_state(db, m), "facts": facts_for_media(db, m),
                    "brief": {k: v for k, v in brief.items() if not str(k).startswith("_")} or None})
    return out


@router.get("/post/{media_id}")
def post_detail(media_id: int, db: Session = Depends(get_db)):
    m = db.get(Media, media_id)
    if not m:
        raise HTTPException(404, "post not found")
    brief = (m.features or {}).get("brief") or {}
    recent = (db.query(Comment).filter(Comment.media_id == m.id, Comment.from_owner.is_(False))
              .order_by(Comment.timestamp.desc()).limit(30).all())
    return {"post": _post(m), "state": brain.post_state(db, m), "facts": facts_for_media(db, m),
            "brief": {k: v for k, v in brief.items() if not str(k).startswith("_")} or None,
            "comments": [_comment(c) for c in recent]}


@router.get("/people")
def people(limit: int = 30, days: int = 0, db: Session = Depends(get_db)):
    q = db.query(Comment.username, func.count(Comment.id), func.max(Comment.timestamp), func.min(Comment.timestamp)) \
        .filter(Comment.from_owner.is_(False), Comment.username.isnot(None))
    if days:
        q = q.filter(Comment.timestamp >= utcnow() - timedelta(days=days))
    rows = q.group_by(Comment.username).order_by(func.count(Comment.id).desc()).limit(max(1, min(limit, 100))).all()
    return [{"username": u, "comments": n, "tier": brain.tier_for(n - 1), "last_seen": iso(last), "first_seen": iso(first)}
            for u, n, last, first in rows]


@router.get("/person/{username}")
def person(username: str, db: Session = Depends(get_db)):
    prof = brain.commenter(db, username)
    if not prof.get("earlier_comments"):
        raise HTTPException(404, "no public comments from this person")
    rows = (db.query(Comment).filter(Comment.username == username, Comment.from_owner.is_(False))
            .order_by(Comment.timestamp.desc()).limit(40).all())
    media = {m.id: m for m in db.query(Media).filter(Media.id.in_([r.media_id for r in rows if r.media_id] or [-1]))}
    return {"profile": prof, "timeline": [{**_comment(c), "post": _post(media.get(c.media_id))} for c in rows]}


# --------------------------------------------------------------------------- lessons
class RuleIn(BaseModel):
    text: str = Field(min_length=4, max_length=500)


class DecideIn(BaseModel):
    text: str | None = Field(default=None, max_length=500)


@router.get("/lessons")
def lessons(state: str = "all", db: Session = Depends(get_db)):
    return [_lesson(x) for x in learning.lessons(db, state)]


@router.post("/lessons")
def add_lesson(body: RuleIn, db: Session = Depends(get_db)):
    try:
        les = learning.add_rule(db, body.text)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    db.commit()
    return _lesson(les)


@router.post("/lessons/{lesson_id}/approve")
def approve_lesson(lesson_id: int, body: DecideIn | None = None, db: Session = Depends(get_db)):
    try:
        les = learning.set_lesson(db, lesson_id, True, (body.text if body else None))
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    db.commit()
    return _lesson(les)


@router.post("/lessons/{lesson_id}/reject")
def reject_lesson(lesson_id: int, db: Session = Depends(get_db)):
    try:
        les = learning.set_lesson(db, lesson_id, False)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    db.commit()
    return _lesson(les)


@router.post("/learn-now")
def learn_now(db: Session = Depends(get_db)):
    j = enqueue(db, "brain_learn", {}, priority=6, dedupe_key="brain:learn-now", trigger="owner")
    db.commit()
    return {"queued": bool(j)}


@router.get("/outcomes")
def outcomes(days: int = 60, db: Session = Depends(get_db)):
    return learning.stats(db, days=max(7, min(days, 365)), fresh=True)


# --------------------------------------------------------------------------- teach me
class TeachIn(BaseModel):
    topic: str = Field(min_length=2, max_length=60)
    answer: str = Field(min_length=1, max_length=500)
    media_id: int | None = None


@router.get("/gaps")
def gaps(days: int = 30, db: Session = Depends(get_db)):
    return learning.gaps(db, days=max(1, min(days, 90)))


@router.post("/teach")
def teach(body: TeachIn, db: Session = Depends(get_db)):
    try:
        out = learning.teach(db, body.topic, body.answer, body.media_id)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    db.commit()
    return out


@router.get("/pulse")
def pulse_now(db: Session = Depends(get_db)):
    return pulse.compute(db)
