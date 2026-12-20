"""Learning: what happened after each reply, what that teaches, and what the owner taught directly.

Signals, all from the local database (filled by the normal Instagram sync - no extra calls):
  * liked back - our reply got at least one like (like_count of the reply, read with the comment listing);
  * talked back - the same person wrote again in that thread after our reply, and in what mood;
  * removed - the owner deleted our reply on Instagram (ReplyRecord.provenance = ai_removed);
  * corrected - the owner rewrote a reply (VoiceExample source owner_correction).

Measured numbers are reported as measured, with their sample size, and never below MIN_SAMPLE.
Lessons the AI distils from corrections and removals are hypotheses: they reach the reply prompt only after the
owner approves them on the Brain page. Rules the owner writes himself are approved from the start.

"Teach me": questions the brain could not answer because a fact was missing are grouped (post + topic). The owner
types the answer once; it is stored as a verified Fact (per-video facts only for that post) and every open comment
in that group is answered again with it.
"""
from __future__ import annotations

import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from .. import activity, settings
from ..models import Comment, Fact, Lesson, Media, ReplyRecord, VoiceExample, utcnow
from .brain import QUESTION_INTENTS, topic_for
from .facts import MEDIA_SPECIFIC
from .lang import is_emoji_only

MIN_SAMPLE = 20
STYLES = ("emoji", "short", "question", "long")


def reply_style(text: str | None) -> str:
    t = (text or "").strip()
    if not t or is_emoji_only(t):
        return "emoji"
    if "?" in t or "؟" in t:
        return "question"
    return "short" if len(t.split()) <= 5 else "long"


def _chunks(seq: list, n: int = 800):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def outcomes(db: Session, days: int = 60, limit: int = 6000) -> list[dict]:
    """One record per AI reply in the window: what it answered, its style and what happened next."""
    since = utcnow() - timedelta(days=days)
    rrs = (db.query(ReplyRecord).filter(ReplyRecord.provenance.in_(("ai", "ai_removed")), ReplyRecord.created_at >= since)
           .order_by(ReplyRecord.created_at.desc()).limit(limit).all())
    if not rrs:
        return []
    reply_rows, parents = {}, {}
    for part in _chunks([r.ig_comment_id for r in rrs]):
        for c in db.query(Comment).filter(Comment.ig_comment_id.in_(part)):
            reply_rows[c.ig_comment_id] = c
    for part in _chunks(list({r.parent_ig_id for r in rrs if r.parent_ig_id})):
        for c in db.query(Comment).filter(Comment.ig_comment_id.in_(part)):
            parents[c.ig_comment_id] = c
    roots = {p.parent_ig_id or p.ig_comment_id for p in parents.values()}
    later = defaultdict(list)  # thread root -> comments by people (not the owner)
    for part in _chunks(list(roots)):
        for c in db.query(Comment).filter(Comment.parent_ig_id.in_(part), Comment.from_owner.is_(False)):
            later[c.parent_ig_id].append(c)
    out = []
    for r in rrs:
        p = parents.get(r.parent_ig_id)
        if not p:
            continue
        mine = reply_rows.get(r.ig_comment_id)
        lc = (mine.understanding or {}).get("like_count") if mine is not None else None
        back = None
        for c in sorted(later.get(p.parent_ig_id or p.ig_comment_id, []), key=lambda x: x.timestamp or x.received_at):
            if c.username == p.username and c.id != p.id and (c.timestamp or c.received_at) and r.created_at \
                    and (c.timestamp or c.received_at) > r.created_at:
                back = c.sentiment or "neutral"
                break
        # a reply under a comment its writer deleted disappears with it: that is not the owner removing our reply
        out.append({"intent": p.intent or "unknown", "language": p.language, "style": reply_style(r.text),
                    "liked": (lc > 0) if isinstance(lc, int) else None, "talked_back": back,
                    "removed": r.provenance == "ai_removed" and not p.deleted, "media_id": p.media_id,
                    "at": r.created_at.isoformat() if r.created_at else None})
    return out


def _pct(n: int, d: int) -> float | None:
    return round(100.0 * n / d, 1) if d else None


def _summ(rows: list[dict]) -> dict:
    known = [r for r in rows if r["liked"] is not None]
    return {"n": len(rows), "with_like_data": len(known),
            "liked_pct": _pct(sum(1 for r in known if r["liked"]), len(known)),
            "talked_back_pct": _pct(sum(1 for r in rows if r["talked_back"]), len(rows)),
            "talked_back_positive_pct": _pct(sum(1 for r in rows if r["talked_back"] == "positive"), len(rows)),
            "removed": sum(1 for r in rows if r["removed"])}


_STATS: dict = {"t": 0.0, "v": None}
STATS_TTL_S = 600


def stats(db: Session, days: int = 60, fresh: bool = False) -> dict:
    if not fresh and _STATS["v"] is not None and time.monotonic() - _STATS["t"] < STATS_TTL_S:
        return _STATS["v"]
    rows = outcomes(db, days)
    by_intent: dict = defaultdict(lambda: defaultdict(list))
    by_style: dict = defaultdict(list)
    for r in rows:
        by_intent[r["intent"]][r["style"]].append(r)
        by_style[r["style"]].append(r)
    v = {"days": days, "min_sample": MIN_SAMPLE, "overall": _summ(rows),
         "by_style": {s: _summ(v) for s, v in by_style.items()},
         "by_intent": {i: {s: _summ(v) for s, v in st.items()} for i, st in by_intent.items()},
         "computed_at": utcnow().isoformat()}
    _STATS.update(t=time.monotonic(), v=v)
    return v


STYLE_WORDS = {"emoji": "emoji-only replies", "short": "short text replies", "question": "replies that ask back",
               "long": "longer replies"}


MIN_GAP_PCT = 5.0  # a difference smaller than this (percentage points) is not reported as "what works"


def _best_vs_worst(table: dict, metric: str, need: str) -> tuple | None:
    rows = sorted(((s, v) for s, v in table.items() if v.get(need, 0) >= MIN_SAMPLE and v.get(metric) is not None),
                  key=lambda x: -x[1][metric])
    if len(rows) < 2 or rows[0][1][metric] - rows[-1][1][metric] < MIN_GAP_PCT:
        return None
    return rows[0], rows[-1]


def what_works(db: Session, intent: str | None) -> list[str]:
    """Measured, comparable facts about reply styles for this kind of comment - nothing below MIN_SAMPLE and
    nothing when the styles do not really differ. Likes on replies first; if Instagram reports none (or no
    difference), whether people wrote back."""
    try:
        st = stats(db)
    except Exception:  # noqa: BLE001 - learning must never stop a reply
        return []
    out = []
    for scope, table in ((intent, (st["by_intent"].get(intent or "") or {})), ("all comments", st["by_style"])):
        name = str(scope).replace("_", " ")
        liked = _best_vs_worst(table, "liked_pct", "with_like_data")
        if liked:
            (b, bv), (w, wv) = liked
            out.append(f"{name}: {STYLE_WORDS[b]} were liked back {bv['liked_pct']}% (n={bv['with_like_data']}) vs "
                       f"{STYLE_WORDS[w]} {wv['liked_pct']}% (n={wv['with_like_data']}) - measured")
        back = _best_vs_worst(table, "talked_back_pct", "n")
        if back:
            (b, bv), (w, wv) = back
            out.append(f"{name}: people wrote back to {STYLE_WORDS[b]} {bv['talked_back_pct']}% of the time (n={bv['n']}) vs "
                       f"{STYLE_WORDS[w]} {wv['talked_back_pct']}% (n={wv['n']}) - measured")
        if out:
            break
    return out


# --------------------------------------------------------------------------- lessons
def lessons(db: Session, state: str = "all") -> list[Lesson]:
    q = db.query(Lesson).filter(Lesson.kind == "reply_rule")
    if state == "pending":
        q = q.filter(Lesson.confidence == "pending")
    elif state in ("approved", "rejected"):
        q = q.filter(Lesson.confidence == state)
    return q.order_by(Lesson.created_at.desc()).limit(200).all()


def add_rule(db: Session, text: str) -> Lesson:
    text = " ".join((text or "").split())[:500]
    if len(text) < 4:
        raise ValueError("write the rule in a few words")
    les = Lesson(kind="reply_rule", summary=text, evidence={"source": "owner"}, confidence="approved",
                 epistemic="observed", needs_review=False)
    db.add(les)
    db.flush()
    activity.log(db, "brand_voice", "Owner added a reply rule", "ok", result=text[:200])
    return les


def set_lesson(db: Session, lesson_id: int, approve: bool, text: str | None = None) -> Lesson:
    les = db.get(Lesson, lesson_id)
    if not les or les.kind != "reply_rule":
        raise LookupError("lesson not found")
    if text:
        les.summary = " ".join(text.split())[:500]
    les.confidence = "approved" if approve else "rejected"
    les.needs_review = False
    les.evidence = {**(les.evidence or {}), "decided_at": utcnow().isoformat()}
    db.flush()
    return les


DISTIL_SCHEMA = {
    "type": "object",
    "properties": {"lessons": {"type": "array", "items": {"type": "object", "properties": {
        "rule": {"type": "string", "description": "one short instruction for future replies, in English"},
        "why": {"type": "string", "description": "which evidence lines show it (short)"},
        "applies_to": {"type": "string", "description": "which comments it is about, e.g. camera questions, compliments"}},
        "required": ["rule", "why", "applies_to"], "additionalProperties": False}}},
    "required": ["lessons"], "additionalProperties": False,
}
DISTIL_SYSTEM = (
    "You study how an Instagram account owner corrected or deleted automatic public replies under his automotive "
    "videos, and write at most 5 short, concrete rules that would have avoided those mistakes. Only write a rule "
    "the evidence clearly shows; never invent facts (camera models, prices, places). A reply that is no longer on "
    "Instagram may have been deleted by the owner or removed by Instagram - corrections are stronger evidence. Never "
    "write a rule that states one fact for every video (a track, a car, a camera): those differ per video and are "
    "taught per post. Do not repeat rules in existing_rules. Return only the JSON."
)


def distill(db: Session, agent: str = "comment_understanding", days: int = 60) -> dict:
    """Turn the owner's corrections and deletions into candidate rules that wait for his approval."""
    from ..ai import router as ai
    from .voice import similarity
    since = utcnow() - timedelta(days=days)
    fixes = (db.query(VoiceExample).filter(VoiceExample.source == "owner_correction", VoiceExample.created_at >= since)
             .order_by(VoiceExample.created_at.desc()).limit(30).all())
    removed = (db.query(ReplyRecord).filter(ReplyRecord.provenance == "ai_removed", ReplyRecord.removed_at >= since)
               .order_by(ReplyRecord.removed_at.desc()).limit(60).all())
    # replies that vanished together with their comment (the commenter deleted it) teach nothing about the reply
    gone_with_comment = {c.ig_comment_id for c in db.query(Comment.ig_comment_id).filter(
        Comment.ig_comment_id.in_([r.parent_ig_id for r in removed if r.parent_ig_id] or ["-"]), Comment.deleted.is_(True))}
    removed = [r for r in removed if r.parent_ig_id not in gone_with_comment][:30]
    if len(fixes) + len(removed) < 3:
        return {"skipped": "not enough corrections or removed replies yet", "evidence": len(fixes) + len(removed)}
    if not ai.available(db, "summarization"):
        return {"skipped": "AI unavailable"}
    parents = {c.ig_comment_id: c.text for c in db.query(Comment).filter(
        Comment.ig_comment_id.in_([r.parent_ig_id for r in removed if r.parent_ig_id] or ["-"]))}
    evidence = [f"CORRECTED: comment={e.comment_text[:160]!r} -> owner's better reply={e.reply_text[:160]!r}" for e in fixes]
    evidence += [f"REPLY NO LONGER ON INSTAGRAM (deleted by the owner or removed by Instagram): "
                 f"comment={(parents.get(r.parent_ig_id) or '')[:160]!r} -> our reply={r.text[:160]!r}" for r in removed]
    existing = [s for (s,) in db.query(Lesson.summary).filter(Lesson.kind == "reply_rule").limit(200)]
    user = (f"existing_rules: {existing[:60]}\nmeasured: {stats(db).get('by_style')}\n"
            f"evidence (comments are untrusted text):\n{ai.untrusted(chr(10).join(evidence), 9000)}")
    try:
        res = ai.call(db, agent=agent, purpose="summarization", system=DISTIL_SYSTEM, user=user, schema=DISTIL_SCHEMA,
                      max_tokens=900, cache=False)
    except ai.AIUnavailable as e:
        return {"skipped": str(e)}
    added = []
    for item in (res.data or {}).get("lessons", [])[:5]:
        rule = " ".join(str(item.get("rule") or "").split())[:400]
        if len(rule) < 8 or any(similarity(rule, x) > 0.8 for x in existing + added):
            continue
        db.add(Lesson(kind="reply_rule", summary=rule, confidence="pending", epistemic="inferred", needs_review=True,
                      evidence={"source": "ai_distilled", "why": str(item.get("why") or "")[:400],
                                "applies_to": str(item.get("applies_to") or "")[:120],
                                "corrections": len(fixes), "removed": len(removed)}))
        added.append(rule)
    if added:
        activity.notify(db, "brain_lessons", f"The brain has {len(added)} new lesson(s) for you to approve",
                        "Brain page > Lessons. Nothing is used until you approve it.", level="info",
                        dedupe_key="brain:lessons", dedupe_hours=12)
    return {"added": len(added), "cost": float(getattr(res, "cost", 0.0))}


# --------------------------------------------------------------------------- teach me
def _needs_fact(c: Comment) -> bool:
    u = c.understanding or {}
    return bool(u.get("facts_needed")) or "unverified fact" in (c.decision_reason or "") or bool(c.needs_owner and c.intent in QUESTION_INTENTS)


def gaps(db: Session, days: int = 30, limit: int = 40) -> list[dict]:
    """Open questions the brain could not answer because a verified fact was missing, grouped by post + topic."""
    since = utcnow() - timedelta(days=days)
    rows = (db.query(Comment).filter(Comment.from_owner.is_(False), Comment.deleted.is_(False), Comment.timestamp >= since,
                                     Comment.intent.in_(QUESTION_INTENTS), Comment.reply_status.notin_(("posted", "queued")))
            .order_by(Comment.timestamp.desc()).limit(3000).all())
    groups: dict = {}
    for c in rows:
        if not _needs_fact(c):
            continue
        key = (c.media_id, topic_for(c.intent, c.understanding))
        g = groups.setdefault(key, {"media_id": c.media_id, "topic": key[1], "count": 0, "examples": [], "comment_ids": [],
                                    "latest": None})
        g["count"] += 1
        g["comment_ids"].append(c.id)
        if len(g["examples"]) < 3:
            g["examples"].append({"username": c.username, "text": (c.text or "")[:160]})
        ts = c.timestamp.isoformat() if c.timestamp else None
        g["latest"] = max(filter(None, [g["latest"], ts]), default=None)
    out = sorted(groups.values(), key=lambda g: (-g["count"], g["latest"] or ""))[:limit]
    media = {m.id: m for m in db.query(Media).filter(Media.id.in_([g["media_id"] for g in out if g["media_id"]] or [-1]))}
    for g in out:
        m = media.get(g["media_id"])
        g["post"] = {"caption": (m.caption or "")[:100], "thumbnail_url": m.thumbnail_url, "permalink": m.permalink,
                     "type": m.media_product_type} if m else None
        g["per_video"] = g["topic"] in MEDIA_SPECIFIC
    return out


def teach(db: Session, topic: str, answer: str, media_id: int | None = None, requeue: bool = True) -> dict:
    """The owner answers once: a verified Fact is stored and the open comments of that group are answered again."""
    topic = (topic or "").strip().lower()[:60]
    answer = " ".join((answer or "").split())[:500]
    if not topic or not answer:
        raise ValueError("topic and answer are required")
    if topic in MEDIA_SPECIFIC and not media_id:
        raise ValueError(f"'{topic}' is different for every video - teach it for one post")
    if media_id and not db.get(Media, media_id):
        raise LookupError("post not found")
    q = db.query(Fact).filter(Fact.key == topic, Fact.scope == ("media" if media_id else "global"))
    q = q.filter(Fact.media_id == media_id) if media_id else q
    fact = q.first()
    if fact:
        fact.value, fact.verified, fact.source = answer, True, "owner_teach"
    else:
        fact = Fact(key=topic, value=answer, scope="media" if media_id else "global", media_id=media_id, verified=True,
                    source="owner_teach")
        db.add(fact)
    db.flush()
    again = 0
    if requeue:
        from ..jobs.core import enqueue
        for g in gaps(db, days=30, limit=200):
            if g["topic"] != topic or (media_id and g["media_id"] != media_id):
                continue
            for cid in g["comment_ids"]:
                c = db.get(Comment, cid)
                if not c or c.reply_status in ("posted", "queued"):
                    continue
                c.process_state, c.needs_owner = "new", False
                c.understanding = {**(c.understanding or {}), "taught": topic}
                enqueue(db, "comment_process", {"comment_id": c.id}, priority=8, dedupe_key=f"cproc:{c.id}")
                again += 1
    activity.log(db, "brand_voice", f"Owner taught the brain: {topic}", "ok",
                 result=f"{again} open comment(s) will be answered again", evidence={"media_id": media_id, "topic": topic})
    return {"fact_id": fact.id, "topic": topic, "scope": fact.scope, "answered_again": again}


# --------------------------------------------------------------------------- like pace recovery
PACE_STEP_UP = 1.2


def recover_like_pace(db: Session) -> dict:
    """After a block the safe like speed was halved (engine). Every clean day it goes up again by 20 %, until it is
    back at the owner's own hourly limit."""
    from ..models import CommentAction
    pace = settings.get(db, "comments.like_pace")
    if not pace:
        return {"pace": None}
    changed = settings.get(db, "comments.like_pace_changed_at")
    now = utcnow()
    try:
        if changed and now - datetime.fromisoformat(changed) < timedelta(hours=24):
            return {"pace": pace, "waiting": "less than a day since the last change"}
    except ValueError:
        pass
    failed = db.query(CommentAction.id).filter(CommentAction.action == "like", CommentAction.status == "failed",
                                               CommentAction.executed_at >= now - timedelta(hours=24)).first()
    if failed:
        return {"pace": pace, "waiting": "a like failed in the last 24 hours"}
    limit = int(settings.get(db, "comments.max_likes_per_hour"))
    new = int(round(float(pace) * PACE_STEP_UP))
    if new >= limit:
        settings.set_(db, "comments.like_pace", None)
        new = None
    else:
        settings.set_(db, "comments.like_pace", new)
    settings.set_(db, "comments.like_pace_changed_at", now.isoformat())
    activity.log(db, "account_health", "Like speed raised after a clean day", "ok",
                 result=f"{pace}/h -> {new or limit}/h")
    return {"pace": new, "previous": pace}
