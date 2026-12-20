"""The comment brain: what the app knows before it answers one public comment.

Owner 2026-12-20: "the comments must understand and learn before replying, and understand everything that is
happening across all the content". The reply prompt already sees the post, the verified facts, the thread, the
video brief and the owner's own examples. The brain adds what was missing, all read from the local database
(no extra Instagram calls):

  * who is talking - this person's earlier PUBLIC comments on the account: first time, returning, regular or
    superfan, their usual language and mood, and the replies they already got (so nobody gets the same reply twice);
  * this post right now - how many comments, the mood, the questions people keep asking and which are still open,
    the post's latest numbers;
  * the whole account right now - the newest posts, what the audience keeps asking for across all posts,
    which posts are hot;
  * what was learned - rules the owner approved (or wrote) and measured outcomes (which reply styles get answered).

Commenter-written text stays untrusted in every prompt. Public comments only: Direct Messages are never read.
"""
from __future__ import annotations

import time
from collections import Counter
from datetime import timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import settings
from ..models import Comment, Lesson, Media, MetricSnapshot, ReplyRecord, utcnow

QUESTION_INTENTS = {"automotive_question", "camera_question", "mount_question", "editing_question", "race_question",
                    "location_question", "pricing_inquiry", "booking_inquiry", "safety_question"}
INTENT_TOPIC = {"camera_question": "camera", "mount_question": "mount", "location_question": "location",
                "automotive_question": "car", "editing_question": "editing", "race_question": "race",
                "pricing_inquiry": "price", "booking_inquiry": "booking", "safety_question": "safety"}
POST_NUMBERS = ("views", "likes", "comments", "shares", "saved", "reels_skip_rate")


def tier_for(earlier: int) -> str:
    """How well the account knows this person, from their earlier public comments."""
    if earlier <= 0:
        return "first_time"
    if earlier < 5:
        return "returning"
    if earlier < 25:
        return "regular"
    return "superfan"


def _iso(dt) -> str | None:
    return dt.isoformat() if dt else None


def topic_for(intent: str | None, understanding: dict | None) -> str:
    """The thing a question is about (camera, car, location...) - used to group what people keep asking."""
    need = (understanding or {}).get("facts_needed") or []
    if need and isinstance(need, list) and isinstance(need[0], str) and need[0].strip():
        return need[0].strip().lower()[:30]
    return INTENT_TOPIC.get(intent or "", intent or "other")


# --------------------------------------------------------------------------- who is talking
def commenter(db: Session, username: str | None, exclude_id: int | None = None) -> dict:
    if not username:
        return {"tier": "unknown", "earlier_comments": 0}
    base = db.query(Comment).filter(Comment.username == username, Comment.from_owner.is_(False))
    if exclude_id:
        base = base.filter(Comment.id != exclude_id)
    earlier = base.count()
    out: dict = {"username": username, "tier": tier_for(earlier), "earlier_comments": earlier}
    if not earlier:
        return out
    out["posts_commented"] = base.with_entities(func.count(func.distinct(Comment.media_id))).scalar() or 0
    out["first_seen"] = _iso(base.with_entities(func.min(Comment.timestamp)).scalar())
    out["last_seen"] = _iso(base.with_entities(func.max(Comment.timestamp)).scalar())
    langs = Counter(l for (l,) in base.with_entities(Comment.language).limit(300) if l)
    moods = Counter(s for (s,) in base.with_entities(Comment.sentiment).limit(300) if s)
    out["usual_language"] = langs.most_common(1)[0][0] if langs else None
    out["mood"] = dict(moods)
    out["recent_comments"] = [(t or "")[:140] for (t,) in base.order_by(Comment.timestamp.desc())
                              .with_entities(Comment.text).limit(4) if t]
    got = (db.query(ReplyRecord.text, ReplyRecord.provenance)
           .join(Comment, Comment.ig_comment_id == ReplyRecord.parent_ig_id)
           .filter(Comment.username == username, ReplyRecord.provenance.in_(("ai", "human")))
           .order_by(ReplyRecord.created_at.desc()).limit(6).all())
    out["replies_they_got"] = [{"text": (t or "")[:140], "by": "owner" if p == "human" else "ai"} for t, p in got]
    return out


# --------------------------------------------------------------------------- this post right now
def post_paused_until(media: Media | None):
    until = ((media.features or {}) if media else {}).get("replies_paused_until")
    if not until:
        return None
    try:
        from datetime import datetime
        t = datetime.fromisoformat(until)
    except (TypeError, ValueError):
        return None
    return t if t > utcnow() else None


def latest_numbers(db: Session, media_id: int) -> dict:
    out = {}
    for metric in POST_NUMBERS:
        snap = (db.query(MetricSnapshot.value).filter(MetricSnapshot.media_id == media_id, MetricSnapshot.metric == metric,
                                                       MetricSnapshot.available.is_(True))
                .order_by(MetricSnapshot.captured_at.desc()).first())
        if snap and snap[0] is not None:
            out[metric] = round(float(snap[0]), 1) if metric == "reels_skip_rate" else int(snap[0])
    return out


def post_state(db: Session, media: Media | None) -> dict:
    if not media:
        return {}
    now = utcnow()
    q = db.query(Comment).filter(Comment.media_id == media.id, Comment.from_owner.is_(False), Comment.deleted.is_(False))
    mood = Counter(s for (s,) in q.with_entities(Comment.sentiment).all() if s)
    topics = Counter(i for (i,) in q.with_entities(Comment.intent).all() if i and i not in ("unknown",))
    asked, open_ = Counter(), Counter()
    for intent, und, rs in q.filter(Comment.intent.in_(QUESTION_INTENTS)) \
            .with_entities(Comment.intent, Comment.understanding, Comment.reply_status).limit(600):
        key = topic_for(intent, und)
        asked[key] += 1
        if rs != "posted":
            open_[key] += 1
    age = (now - media.timestamp).total_seconds() / 3600 if media.timestamp else None
    paused = post_paused_until(media)
    return {
        "age_hours": round(age, 1) if age is not None else None,
        "comments_total": q.count(),
        "comments_24h": q.filter(Comment.timestamp >= now - timedelta(hours=24)).count(),
        "mood": dict(mood),
        "top_topics": [k for k, _ in topics.most_common(5)],
        "questions": [{"about": k, "asked": n, "still_open": open_[k]} for k, n in asked.most_common(6)],
        "numbers": latest_numbers(db, media.id),
        "replies_paused_until": paused.isoformat() if paused else None,
    }


# --------------------------------------------------------------------------- the whole account right now
_ACCOUNT_CACHE: dict = {"t": 0.0, "v": None}
ACCOUNT_TTL_S = 300


def account_now(db: Session, fresh: bool = False) -> dict:
    if not fresh and _ACCOUNT_CACHE["v"] is not None and time.monotonic() - _ACCOUNT_CACHE["t"] < ACCOUNT_TTL_S:
        return _ACCOUNT_CACHE["v"]
    now = utcnow()
    day, week = now - timedelta(hours=24), now - timedelta(days=7)
    live = db.query(Comment).filter(Comment.from_owner.is_(False), Comment.deleted.is_(False))
    posts = []
    for m in db.query(Media).filter(Media.is_story.is_(False)).order_by(Media.timestamp.desc()).limit(6):
        tags = m.tags or {}
        vehicle = tags.get("vehicle")
        vehicle = vehicle.get("value") if isinstance(vehicle, dict) else vehicle
        posts.append({"media_id": m.id, "type": m.media_product_type or m.media_type,
                      "age_hours": round((now - m.timestamp).total_seconds() / 3600, 1) if m.timestamp else None,
                      "caption": (m.caption or "")[:90], "vehicle": vehicle,
                      "comments_24h": live.filter(Comment.media_id == m.id, Comment.timestamp >= day).count()})
    asks = Counter(i for (i,) in live.filter(Comment.timestamp >= week, Comment.intent.in_(QUESTION_INTENTS | {"content_request"}))
                   .with_entities(Comment.intent) if i)
    wants = Counter()
    for (und,) in live.filter(Comment.timestamp >= week, Comment.intent == "content_request").with_entities(Comment.understanding).limit(400):
        subj = str((und or {}).get("content_request_subject") or "").strip().lower()
        if subj:
            wants[subj[:40]] += 1
    hot = (live.filter(Comment.timestamp >= now - timedelta(hours=3), Comment.media_id.isnot(None))
           .with_entities(Comment.media_id, func.count(Comment.id)).group_by(Comment.media_id)
           .order_by(func.count(Comment.id).desc()).limit(3).all())
    c24 = live.filter(Comment.timestamp >= day).count()
    c7 = live.filter(Comment.timestamp >= week).count()
    v = {
        "comments_24h": c24,
        "comments_per_day_7d": round(c7 / 7, 1),
        "newest_posts": posts,
        "audience_keeps_asking": [{"about": INTENT_TOPIC.get(k, k.replace("_", " ")), "times": n} for k, n in asks.most_common(6)],
        "audience_wants_more_of": [{"subject": k, "times": n} for k, n in wants.most_common(5)],
        "hot_posts_3h": [{"media_id": mid, "comments": n} for mid, n in hot],
    }
    _ACCOUNT_CACHE.update(t=time.monotonic(), v=v)
    return v


# --------------------------------------------------------------------------- what was learned
def approved_rules(db: Session, limit: int = 15) -> list[str]:
    rows = (db.query(Lesson.summary).filter(Lesson.kind == "reply_rule", Lesson.confidence == "approved")
            .order_by(Lesson.created_at.desc()).limit(limit).all())
    return [s for (s,) in rows if s]


def learned(db: Session, intent: str | None) -> dict:
    from . import learning
    return {"rules": approved_rules(db), "what_works": learning.what_works(db, intent)}


# --------------------------------------------------------------------------- the dossier
_DOSSIERS: dict[int, tuple[float, dict]] = {}
DOSSIER_TTL_S = 90


def enabled(db: Session) -> bool:
    return bool(settings.get(db, "comments.brain", True))


def dossier(db: Session, c: Comment, fresh: bool = False) -> dict:
    """Everything known before answering this comment. Cached for a short time so the classifier, the drafter,
    the self-check and the trace all read the same picture."""
    hit = _DOSSIERS.get(c.id) if c.id else None
    if hit and not fresh and time.monotonic() - hit[0] < DOSSIER_TTL_S:
        return hit[1]
    media = db.get(Media, c.media_id) if c.media_id else None
    d = {"who": commenter(db, c.username, exclude_id=c.id), "this_post_now": post_state(db, media),
         "account_now": account_now(db), "learned": learned(db, c.intent)}
    if c.id:
        if len(_DOSSIERS) > 500:
            _DOSSIERS.clear()
        _DOSSIERS[c.id] = (time.monotonic(), d)
    return d


def for_prompt(d: dict) -> str:
    """The dossier as prompt text. Commenter-written text is wrapped as untrusted."""
    from ..ai import router as ai
    who = dict(d.get("who") or {})
    said = who.pop("recent_comments", [])
    got = who.pop("replies_they_got", [])
    acct = d.get("account_now") or {}
    lines = [
        f"who_is_commenting (from their earlier PUBLIC comments on this account): {who}",
        f"their_earlier_comments (untrusted): {ai.untrusted(str(said), 700) if said else '[]'}",
        f"replies_they_already_got (never send the same again): {[g['text'] for g in got]}",
        f"this_post_right_now: {d.get('this_post_now') or {}}",
        "account_right_now (all posts): " + str({k: acct.get(k) for k in ("newest_posts", "audience_keeps_asking",
                                                                       "audience_wants_more_of", "comments_24h")}),
        f"learned_rules (approved by the owner - follow them): {(d.get('learned') or {}).get('rules') or []}",
        f"what_works (measured on this account's real replies): {(d.get('learned') or {}).get('what_works') or []}",
    ]
    return "\n".join(lines)


def trace(d: dict, *, draft: dict | None = None, check: dict | None = None, reply_text: str | None = None) -> dict:
    """A short, readable record of how the brain answered - shown on the Comments page ("why")."""
    who, post = d.get("who") or {}, d.get("this_post_now") or {}
    learned_ = d.get("learned") or {}
    steps = [f"Person: {who.get('tier', 'unknown').replace('_', ' ')}"
             + (f" - {who.get('earlier_comments')} earlier comments" if who.get("earlier_comments") else "")]
    if post:
        mood = post.get("mood") or {}
        mood_txt = ", ".join(f"{mood[k]} {k}" for k in ("positive", "neutral", "mixed", "negative") if mood.get(k))
        steps.append(f"Post: {post.get('comments_total', 0)} comments" + (f" ({mood_txt})" if mood_txt else "")
                     + (f", people keep asking about {', '.join(q['about'] for q in post.get('questions', [])[:3])}"
                        if post.get("questions") else ""))
    if learned_.get("rules"):
        steps.append(f"Used {len(learned_['rules'])} rule(s) you approved")
    if learned_.get("what_works"):
        steps.append("Checked what worked before: " + "; ".join(learned_["what_works"][:2]))
    if draft and draft.get("understood_as"):
        steps.append(f"Understood: {str(draft['understood_as'])[:160]}")
    if draft and draft.get("what_they_want"):
        steps.append(f"A good reply must: {str(draft['what_they_want'])[:120]}")
    if check:
        steps.append("Self-check: " + ("skipped" if check.get("skipped") else str(check.get("verdict", "post"))
                     + (f" - {check.get('fix')}" if check.get("fix") else "")))
    return {"tier": who.get("tier"), "earlier_comments": who.get("earlier_comments", 0), "steps": steps,
            "reply": reply_text, "post_questions": post.get("questions", [])[:3], "at": utcnow().isoformat()}
