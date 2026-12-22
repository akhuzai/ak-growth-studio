"""Comment pipeline: ingest -> screen -> understand -> decide -> queue -> (grace) -> verify -> execute.

Guarantees
* Historical comments (imported or older than the live window) are used for learning only.
* Every like/reply is an idempotent CommentAction (unique key per comment+action).
* A manual owner reply, comment deletion, emergency stop, policy switch, thread limit,
  hourly budget or tripped circuit breaker cancels/blocks queued AI actions.
* No action ever involves Direct Messages (see akgs.policy).
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import random

from sqlalchemy import case, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import activity, policy, settings
from ..ig import account as igacct
from ..ig.graph import GraphError
from ..models import Comment, CommentAction, Media, ReplyRecord, utcnow
from . import brain, critic, quality, reply, understand, voice
from .lang import is_emoji_only
from .safety import screen

ESCALATE_INTENTS = {"sponsorship_inquiry", "legal", "complaint", "accusation", "sensitive", "safety_question"}
FACT_INTENTS = {"camera_question", "mount_question", "location_question", "automotive_question",
                "editing_question", "race_question"}
SOCIAL_INTENTS = {"compliment", "congratulations", "greeting", "friendly_joke", "emoji_reaction", "tag_friend"}


# --------------------------------------------------------------------------- decision
def decide(db: Session, c: Comment, u: dict, scr) -> dict:
    """Pure decision function -> {decision, like, reply, escalate, reason}."""
    intent, risk = u.get("intent", "unknown"), u.get("risk", "low")
    conf = float(u.get("confidence") or 0)
    sentiment = u.get("sentiment", "neutral")
    out = {"like": False, "reply": False, "escalate": False, "decision": "no_action", "reason": ""}

    if scr.injection:
        out.update(decision="no_action", escalate=False, reason="prompt-injection attempt ignored")
        return out
    all_mode = settings.get(db, "comments.reply_mode") == "all"
    if intent in ("spam", "scam") or scr.spam or scr.scam:
        out.update(decision="flag_spam", reason="spam/scam - never liked or replied")
        scam = intent == "scam" or scr.scam
        if all_mode and not scam and settings.get(db, "comments.reply_to_spam"):
            out.update(decision="reply_only", reply=True,
                       reason="spam - a short neutral reply because 'reply to spam' is on (never liked; scams never answered)")
        if settings.get(db, "comments.moderation"):
            out["decision"] = "recommend_moderation"
            out["reply"] = False
        return out
    if risk in ("high", "elevated") or scr.hard_block_like:
        out.update(decision="escalate", escalate=True, reason="unsafe content: " + ", ".join(scr.reasons or [risk]))
        return out
    if all_mode:
        return decide_all(db, c, u, scr)
    if intent in ESCALATE_INTENTS or u.get("reply_could_cause_harm"):
        out.update(decision="escalate", escalate=True, like=sentiment != "negative" and intent == "sponsorship_inquiry",
                   reason=f"{intent} needs the owner")
        return out
    if intent == "bot_or_ai_question":
        out.update(decision="ask_owner", escalate=True, like=False, reason="asked about automation - owner answers")
        return out
    if intent == "negative":
        out.update(decision="monitor", reason="negative but not abusive - no automatic engagement")
        return out
    if intent == "constructive_criticism":
        out.update(decision="like_only", like=True, reason="constructive criticism - acknowledged with a like; owner sees it")
        out["escalate"] = conf < 0.7
        return out

    like_ok = sentiment in ("positive", "neutral", "mixed") and not scr.hard_block_like
    out["like"] = like_ok
    if intent in ("emoji_reaction", "tag_friend") or is_emoji_only(c.text):
        out.update(decision="like_only" if like_ok else "no_action", reason="a like is the natural response")
        return out
    if intent in ("pricing_inquiry", "booking_inquiry"):
        out.update(decision="like_and_reply", reply=True, escalate=True,
                   reason="business lead - invite to DM publicly, owner notified (no prices quoted)")
        return out
    if intent in FACT_INTENTS:
        out.update(decision="like_and_reply", reply=True, reason="question - answer only from verified facts")
        return out
    if intent in SOCIAL_INTENTS or intent == "content_request":
        if conf >= float(settings.get(db, "comments.min_confidence_to_reply")):
            out.update(decision="like_and_reply", reply=True, reason=f"{intent} - short reply in owner's voice")
        else:
            out.update(decision="like_only", reason=f"{intent} with low confidence - like only")
        return out
    # unknown / ambiguous
    out.update(decision="monitor" if not like_ok else "like_only", like=like_ok and conf >= 0.5,
               escalate=conf < 0.4, reason="ambiguous intent - no written reply")
    return out


NO_AUTO_REPLY_INTENTS = {"legal", "accusation", "sensitive"}
BUSINESS_INTENTS = {"pricing_inquiry", "booking_inquiry", "sponsorship_inquiry"}


def decide_all(db: Session, c: Comment, u: dict, scr) -> dict:
    """'Reply to every comment' mode (owner request): like every safe comment, reply to every comment that is not
    spam/abuse; the AI may still choose a like alone when a reply would be odd (a GIF, a friend tag).
    Legal/accusation/sensitive topics, questions about automation and business leads always reach the owner."""
    intent, sentiment = u.get("intent", "unknown"), u.get("sentiment", "neutral")
    conf = float(u.get("confidence") or 0)
    text = (c.text or "").strip()
    hostile = sentiment == "negative" or intent in ("negative", "accusation", "complaint")
    out = {"like": not hostile and not scr.hard_block_like, "reply": True, "escalate": False,
           "decision": "like_and_reply", "reason": f"{intent} - reply in the owner's voice (reply-to-all mode)"}
    if not text:
        if settings.get(db, "comments.reply_to_gif"):
            out["reason"] = "GIF/sticker comment - like and a short emoji reply"
        else:
            out.update(reply=False, decision="like_only", reason="no text (GIF/sticker) - like only ('reply to GIFs' is off)")
    elif intent in NO_AUTO_REPLY_INTENTS or u.get("reply_could_cause_harm") and intent not in ("complaint", "safety_question"):
        out.update(like=False, reply=False, escalate=True, decision="escalate", reason=f"{intent} needs the owner")
    elif intent == "bot_or_ai_question":
        out.update(reply=False, escalate=True, decision="ask_owner", reason="asked about automation - owner answers")
    elif intent in BUSINESS_INTENTS:
        out.update(escalate=True, reason="business lead - short public reply inviting details, owner notified (no prices)")
    elif intent == "tag_friend" or re.fullmatch(r"(\s*@[\w.]+\s*)+", text):
        out.update(reply=False, decision="like_only", reason="tags a friend - a like is the natural response")
    elif is_emoji_only(text) or intent == "emoji_reaction":
        if not settings.get(db, "comments.reply_to_emoji"):
            out.update(reply=False, decision="like_only", reason="emoji reaction - like only ('reply to emoji' is off)")
        else:
            out["reason"] = "emoji reaction - short matching emoji reply"
    elif hostile:
        out.update(decision="reply_only", escalate=conf < 0.5,
                   reason=f"{intent} - calm short reply, no like (the AI may choose not to reply)")
    return out


# --------------------------------------------------------------------------- ingest
def owner_username(db: Session) -> str:
    acct = igacct.active_account(db)
    return ((acct.username if acct else None) or settings.get(db, "owner.username") or "").lower()


def ingest(db: Session, data: dict, *, media: Media | None, via: str, historical: bool) -> tuple[Comment, bool]:
    """Upsert a comment from API/webhook payload. Returns (comment, is_new)."""
    cid = str(data["id"])
    existing = db.query(Comment).filter_by(ig_comment_id=cid).first()
    text = data.get("text") or ""
    user = data.get("username") or (data.get("from") or {}).get("username")
    if existing:
        if text and existing.text != text:
            existing.text = text
        if "hidden" in data:
            existing.hidden = bool(data.get("hidden"))
        _keep_like_count(existing, data)
        return existing, False
    ts = _parse_ts(data.get("timestamp"))
    live_window = timedelta(hours=int(settings.get(db, "comments.live_window_hours")))
    if not historical and ts and utcnow() - ts > live_window:
        historical = True
    from_owner = bool(user and user.lower() == owner_username(db))
    c = Comment(ig_comment_id=cid, media_id=media.id if media else None,
                ig_media_id=(media.ig_media_id if media else (data.get("media") or {}).get("id")),
                parent_ig_id=str(data["parent_id"]) if data.get("parent_id") else None, text=text[:4000],
                username=user, from_owner=from_owner, timestamp=ts, origin="historical" if historical else "live",
                via=via, hidden=bool(data.get("hidden")),
                process_state="learning_only" if (historical or from_owner) else "new")
    if c.process_state == "learning_only" and not from_owner:
        label_cheaply(c)
    _keep_like_count(c, data)
    # comment_sync, comment_reconcile and webhooks can see the same new comment at the same moment:
    # if another one saved it first, use that row instead of failing the whole sync (UNIQUE constraint)
    try:
        with db.begin_nested():
            db.add(c)
            db.flush()
    except IntegrityError:
        other = db.query(Comment).filter_by(ig_comment_id=cid).first()
        if other is not None:
            return other, False
        raise
    if from_owner and c.parent_ig_id:
        on_owner_reply(db, c)
    return c, True


def _keep_like_count(c: Comment, data: dict) -> None:
    """Likes on the account's own replies are the learning signal "liked back" (comments/learning.py). Stored only
    for the owner's replies and only when the number changed, so a sync does not rewrite every comment row."""
    if not c.from_owner or not isinstance(data.get("like_count"), int):
        return
    u = dict(c.understanding or {})
    if u.get("like_count") != data["like_count"]:
        u["like_count"] = data["like_count"]
        c.understanding = u


def label_cheaply(c: Comment) -> None:
    """Language/sentiment/intent for comments the app will not act on (history), with the local rule-based
    classifier only - no AI call. Marked classifier='heuristic' so it is never mistaken for a full analysis."""
    h = understand.heuristic(c, screen(c.text or ""))
    c.language, c.dialect, c.sentiment, c.intent = h["language"], h["dialect"] or None, h["sentiment"], h["intent"]
    c.confidence, c.classifier = h["confidence"], "heuristic"


def retry_skipped_likes(db: Session, hours: int = 48, limit: int = 200) -> int:
    """Likes skipped because liking was paused or not yet verified at the time are queued again once allowed."""
    if not (settings.get(db, "comments.auto_like") and policy.evaluate(db, "like_comment").allowed
            and igacct.cap_ok(db, "comment_likes")):
        return 0
    since = utcnow() - timedelta(hours=hours)
    n = 0
    for c in (db.query(Comment).filter(Comment.like_status == "skipped", Comment.deleted.is_(False),
                                       Comment.from_owner.is_(False), Comment.origin == "live",
                                       Comment.received_at >= since).limit(limit)):
        if c.decision in ("flag_spam", "recommend_moderation", "escalate", "monitor"):
            continue
        if queue_action(db, c, "like", {}, delay_s=0):
            c.like_status = "queued"
            n += 1
    if n:
        from ..jobs.core import enqueue
        enqueue(db, "comment_action_execute", {}, priority=9, dedupe_key="sched:action_executor")
    return n


NO_LIKE_DECISIONS = ("flag_spam", "recommend_moderation", "escalate", "monitor", "ask_owner")


def _like_allowed(db: Session) -> bool:
    return bool(settings.get(db, "comments.auto_like") and policy.evaluate(db, "like_comment").allowed
                and igacct.cap_ok(db, "comment_likes"))


def like_after_reply(db: Session, c: Comment) -> bool:
    """Owner 19 Dec 2026: every comment we answer is liked too, unless it was spam/unsafe/hostile on purpose."""
    if c.like_status in ("liked", "queued") or c.deleted or c.hidden or c.decision in NO_LIKE_DECISIONS:
        return False
    if c.sentiment == "negative" or c.risk in ("high", "elevated") or not _like_allowed(db):
        return False
    if queue_action(db, c, "like", {}, delay_s=5):
        c.like_status = "queued"
        return True
    return False


def like_scan(db: Session, hours: int = 48, dry_run: bool = False) -> dict:
    """Owner button 'scan and like': every comment, on every post, written in the last `hours` (0 = all posts) that
    has no like yet gets one, the owner's own comments included. No count limit here; the hourly/daily pacing of the
    action executor still applies, so a big scan simply takes longer."""
    if not dry_run and not _like_allowed(db):
        return {"would_queue": 0, "queued": 0, "blocked": "likes are switched off or paused (Automatic likes / AUTOPILOT)"}
    q = db.query(Comment).filter(Comment.like_status.in_(("none", "skipped", "failed")), Comment.deleted.is_(False),
                                 Comment.hidden.is_(False))
    if hours:
        q = q.filter(Comment.timestamp >= utcnow() - timedelta(hours=hours))
    todo = [c for c in q.order_by(Comment.timestamp.desc()).yield_per(500)
            if not (c.decision in NO_LIKE_DECISIONS or c.sentiment == "negative" or c.risk in ("high", "elevated")
                    or c.intent in ("spam", "scam"))]
    posts = len({c.media_id for c in todo})
    if dry_run:
        return {"would_queue": len(todo), "posts": posts, "explain": f"{len(todo)} comments without a like on {posts} post(s)"}
    n = 0
    for c in todo:
        if queue_action(db, c, "like", {}, delay_s=0, initiated_by="owner"):
            c.like_status = "queued"
            n += 1
    if n:
        from ..jobs.core import enqueue
        enqueue(db, "comment_action_execute", {}, priority=9, dedupe_key="sched:action_executor")
    activity.log(db, "community_engagement", "Like scan (owner request)", "ok", result=f"{n} comment(s) queued for a like")
    db.commit()
    return {"queued": n, "posts": posts}


_LAST_SWEEP = {"t": None}


def like_sweep(db: Session, force: bool = False, limit: int = 60) -> int:
    """Like every comment on every post (newest first; the owner's own comments too) that still has no like.
    Skips spam, unsafe, negative and deleted ones. Runs at most every 10 minutes; each like is an idempotent action."""
    if not settings.get(db, "comments.like_sweep") or not _like_allowed(db):
        return 0
    now = utcnow()
    if not force and _LAST_SWEEP["t"] and (now - _LAST_SWEEP["t"]).total_seconds() < 600:
        return 0
    _LAST_SWEEP["t"] = now
    days = max(1, int(settings.get(db, "comments.like_sweep_days") or 4))
    since = now - timedelta(days=days)
    n = 0
    rows = (db.query(Comment).filter(Comment.like_status.in_(("none", "skipped", "failed")), Comment.deleted.is_(False),
                                     Comment.hidden.is_(False), Comment.timestamp >= since)
            .order_by(Comment.timestamp.desc()).limit(limit * 3).all())
    for c in rows:
        if n >= limit:
            break
        if c.decision in NO_LIKE_DECISIONS or c.sentiment == "negative" or c.risk in ("high", "elevated"):
            continue
        if c.intent in ("spam", "scam"):
            continue
        if queue_action(db, c, "like", {}, delay_s=0):
            c.like_status = "queued"
            n += 1
    if n:
        from ..jobs.core import enqueue
        enqueue(db, "comment_action_execute", {}, priority=9, dedupe_key="sched:action_executor")
    db.commit()
    return n


CATCH_UP_MAX_HOURS = 24 * 365 * 10


def catch_up(db: Session, hours: int = 48, limit: int = 3000, dry_run: bool = False, redo_cancelled: bool = False) -> dict:
    """Owner-requested: comments from the last `hours` that were stored as history (written before Instagram
    was connected) go through normal processing, so they get liked and, where appropriate, replied to. All the
    usual gates still apply: policy, safety screen, QC, hourly/daily limits, thread and loop guards, and the
    live check that the owner has not already replied."""
    # hours <= 0: every old post (owner request: "go back over all old posts and reply to what got no reply")
    hours = int(hours)
    hours = 0 if hours <= 0 else min(hours, CATCH_UP_MAX_HOURS)
    since = utcnow() - timedelta(hours=hours) if hours else datetime(2000, 1, 1)
    hist_q = db.query(Comment).filter(Comment.origin == "historical", Comment.process_state == "learning_only",
                                      Comment.from_owner.is_(False), Comment.deleted.is_(False),
                                      Comment.timestamp.isnot(None), Comment.timestamp >= since)
    hist_total = hist_q.count()
    rows = hist_q.order_by(Comment.timestamp.desc()).limit(limit).all()
    # Owner 2026-12-05: "what we finished must stay finished, not come back every time". A comment the app
    # already decided on (like only, no reply on purpose, dismissed) is NOT pending work. Only these are:
    #  - live comments decided before 'reply to every comment' was on that got no reply, and
    #  - replies skipped because AI was unavailable / over budget,
    # and each comment is re-checked by catch-up at most once (understanding["catchup_at"]).
    left = (db.query(Comment).filter(Comment.origin == "live", Comment.process_state == "done",
                                     Comment.from_owner.is_(False), Comment.deleted.is_(False),
                                     Comment.received_at >= since,
                                     Comment.reply_status.in_(("none", "cancelled")) | Comment.reply_status.is_(None),
                                     Comment.decision.in_(("no_action", "like_only", "ask_owner")))
            .limit(limit * 3).all())
    left = [c for c in left if not (c.understanding or {}).get("catchup_at")
            and not re.search(r"spam|unsafe|hostile|harass|accusation|legal|self-sufficient", c.decision_reason or "", re.I)]
    # Owner 2026-12-05: "reply to the earlier ones that never got a reply" - comments that were meant to get a
    # reply (like_and_reply / reply_only) whose reply never went out: blocked by QC, cancelled in a backlog
    # clean-up, or a draft that failed. A fresh draft is made with today's knowledge base. Replies the owner
    # cancelled himself stay cancelled unless he asks for them again (redo_cancelled).
    meant = (db.query(Comment).filter(Comment.origin == "live", Comment.process_state == "done",
                                      Comment.from_owner.is_(False), Comment.deleted.is_(False),
                                      Comment.received_at >= since,
                                      Comment.reply_status.in_(("none", "cancelled", "failed", "skipped")) |
                                      Comment.reply_status.is_(None),
                                      Comment.decision.in_(("like_and_reply", "reply_only")))
             .limit(limit * 3).all())
    owner_cancelled = set() if redo_cancelled else {a.comment_id for a in db.query(CommentAction.comment_id).filter(
        CommentAction.action == "reply", CommentAction.status == "cancelled",
        CommentAction.cancel_reason.in_(("cancelled by owner", "owner replaced the AI reply")))}
    left += [c for c in meant if c.id not in owner_cancelled and not (c.understanding or {}).get("catchup_at")
             and not re.search(r"spam|unsafe|hostile|harass|accusation|legal", c.decision_reason or "", re.I)
             and not db.query(ReplyRecord).filter_by(parent_ig_id=c.ig_comment_id).first()
             and not db.query(Comment).filter_by(parent_ig_id=c.ig_comment_id, from_owner=True).first()]
    retry = (db.query(Comment).filter(Comment.origin == "live", Comment.process_state == "done",
                                      Comment.from_owner.is_(False), Comment.deleted.is_(False),
                                      Comment.received_at >= since,
                                      Comment.decision_reason.like("%AI unavailable%"),
                                      Comment.reply_status.in_(("none", "cancelled")) | Comment.reply_status.is_(None))
             .limit(limit).all())
    retry = [c for c in retry if re.search(r"AI unavailable|over budget", c.decision_reason or "")
             and not (c.understanding or {}).get("catchup_at")]
    left = (left + [c for c in retry if c not in left])[:limit]
    emo = [c for c in emoji_retry_rows(db, since, limit) if c not in left]  # answerable with an emoji, no AI needed
    left = (left + emo)[:limit]
    if dry_run:
        n = len(rows) + len(left)
        return {"would_queue": n, "hours": hours, "historical": len(rows), "historical_total": hist_total,
                "left_without_reply": len(left),
                "explain": (f"{hist_total} old comments were never checked (imported from older posts)"
                            + (f", {len(rows)} in this run" if hist_total > len(rows) else "")
                            + f"; {len(left)} newer comments got no reply yet. Comments already replied to, "
                            "or already re-checked once, are not counted again."),
                # rough: classification + reply, knowledge base cached, Sonnet only for real questions
                "estimated_cost_usd": round(n * 0.003, 2)}
    from ..jobs.core import enqueue
    stamp = utcnow().isoformat()
    for c in rows + left:
        c.origin, c.process_state = "live", "new"
        c.understanding = {**(c.understanding or {}), "catchup_at": stamp, "emoji_retry_at": stamp}
        enqueue(db, "comment_process", {"comment_id": c.id}, priority=8, dedupe_key=f"cproc:{c.id}")
    rows = rows + left
    activity.log(db, "community_engagement", "Owner asked to engage with comments " +
                 (f"from the last {hours} h" if hours else "on all old posts"), "ok",
                 result=f"{len(rows)} comments queued for like/reply decisions")
    return {"queued": len(rows), "hours": hours}


def emoji_retry_rows(db: Session, since, limit: int = 300) -> list:
    """Owner 19 Dec 2026: comments that only got a like because the AI was unavailable, but that the emoji-first mode can
    answer without any AI. Each comment is tried once (understanding["emoji_retry_at"]), so nothing can loop."""
    if not settings.get(db, "comments.emoji_first"):
        return []
    rows = (db.query(Comment).filter(Comment.origin == "live", Comment.process_state == "done",
                                     Comment.from_owner.is_(False), Comment.deleted.is_(False),
                                     Comment.received_at >= since, Comment.decision_reason.like("%AI unavailable%"),
                                     Comment.reply_status.in_(("none", "cancelled")) | Comment.reply_status.is_(None))
            .order_by(Comment.received_at.desc()).limit(limit * 3).all())
    out = []
    for c in rows:
        u = c.understanding or {}
        if u.get("emoji_retry_at") or db.query(ReplyRecord).filter_by(parent_ig_id=c.ig_comment_id).first():
            continue
        if reply.emoji_first_reply(db, c, {"intent": c.intent, "sentiment": c.sentiment, "risk": c.risk or "low", **u}):
            out.append(c)
        if len(out) >= limit:
            break
    return out


def requeue_for_emoji(db: Session, rows: list, priority: int = 7) -> int:
    from ..jobs.core import enqueue
    stamp = utcnow().isoformat()
    for c in rows:
        c.process_state = "new"
        c.understanding = {**(c.understanding or {}), "emoji_retry_at": stamp}
        enqueue(db, "comment_process", {"comment_id": c.id}, priority=priority, dedupe_key=f"cproc:{c.id}")
    return len(rows)


def retry_ai_skips(db: Session, hours: int = 24 * 365, limit: int = 120) -> int:
    """Comments left without a reply because the AI budget was reached / AI was down get their reply later by
    themselves once AI is available again (owner: "sometimes it just won't reply")."""
    from ..ai import router as ai_router
    b = ai_router.budget_status(db)
    if b.get("daily_exhausted") or b.get("monthly_exhausted") or b.get("daily_budget", 0) <= 0:
        return requeue_for_emoji(db, emoji_retry_rows(db, utcnow() - timedelta(hours=hours), limit))
    # Anthropic credit is empty: every retry would fail again and flood the activity log. Wait an hour.
    from ..models import ActivityLog
    from sqlalchemy import or_
    recent = (db.query(ActivityLog.id)
              .filter(ActivityLog.ts >= utcnow() - timedelta(hours=1), ActivityLog.task.like("AI call failed%"),
                      or_(ActivityLog.error.like("%credit balance%"), ActivityLog.result.like("%credit balance%")))
              .first())
    if recent:  # no AI words now, but emoji-first replies need no AI
        return requeue_for_emoji(db, emoji_retry_rows(db, utcnow() - timedelta(hours=hours), limit))
    since = utcnow() - timedelta(hours=hours)
    rows = (db.query(Comment).filter(Comment.origin == "live", Comment.process_state == "done",
                                     Comment.from_owner.is_(False), Comment.deleted.is_(False),
                                     Comment.received_at >= since,
                                     Comment.decision_reason.like("%AI unavailable%"),
                                     Comment.reply_status.in_(("none", "cancelled")) | Comment.reply_status.is_(None))
            .order_by(Comment.received_at.desc()).limit(limit * 3).all())
    rows = [c for c in rows if re.search(r"AI unavailable|over budget", c.decision_reason or "")][:limit]
    from ..jobs.core import enqueue
    for c in rows:
        c.process_state = "new"
        enqueue(db, "comment_process", {"comment_id": c.id}, priority=7, dedupe_key=f"cproc:{c.id}")
    return len(rows)


def label_unlabelled_history(db: Session, limit: int = 2000) -> int:
    rows = db.query(Comment).filter(Comment.process_state == "learning_only", Comment.from_owner.is_(False),
                                    Comment.language.is_(None)).limit(limit).all()
    for c in rows:
        label_cheaply(c)
    return len(rows)


def _parse_ts(v) -> datetime | None:
    if not v:
        return None
    if isinstance(v, (int, float)):
        return datetime.utcfromtimestamp(v)
    try:
        dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def on_owner_reply(db: Session, c: Comment) -> None:
    """A public reply authored by the owner account appeared. Determine provenance and learn."""
    rec = db.query(ReplyRecord).filter_by(ig_comment_id=c.ig_comment_id).first()
    if rec:
        return  # we already know it (our own AI reply)
    ai_match = db.query(CommentAction).filter(CommentAction.action == "reply", CommentAction.status == "done",
                                              CommentAction.ig_object_id == c.ig_comment_id).first()
    provenance = "ai" if ai_match else "human"
    db.add(ReplyRecord(ig_comment_id=c.ig_comment_id, parent_ig_id=c.parent_ig_id, text=c.text,
                       provenance=provenance, ai_action_id=ai_match.id if ai_match else None))
    parent = db.query(Comment).filter_by(ig_comment_id=c.parent_ig_id).first()
    if provenance == "human":
        # Cancel any pending AI reply for that comment - the owner answered personally.
        n = cancel_pending(db, parent, "owner replied manually", actions=("reply",)) if parent else 0
        if parent:
            parent.reply_status = "cancelled" if n else parent.reply_status
            voice.learn_human_reply(db, parent.text, c.text, parent.intent)
        activity.log(db, "brand_voice", "Learned from owner's manual public reply", "ok",
                     source="instagram_graph_api", result=f"cancelled {n} pending AI reply(ies)" if n else "style example stored",
                     evidence={"comment_id": c.parent_ig_id})


def cancel_pending(db: Session, c: Comment | None, reason: str, actions=("like", "reply", "hide")) -> int:
    if not c:
        return 0
    n = 0
    for a in db.query(CommentAction).filter(CommentAction.comment_id == c.id, CommentAction.status == "queued",
                                            CommentAction.action.in_(actions)):
        a.status, a.cancel_reason = "cancelled", reason
        n += 1
    return n


def mark_deleted(db: Session, c: Comment) -> None:
    c.deleted = True
    n = cancel_pending(db, c, "comment deleted by commenter")
    activity.log(db, "community_engagement", "Comment deleted - pending actions cancelled", "ok",
                 result=f"{n} cancelled", evidence={"comment_id": c.ig_comment_id})


# --------------------------------------------------------------------------- process
def process(db: Session, c: Comment, agent: str = "comment_understanding") -> dict:
    """Understand + decide + queue actions. Returns summary (and cost)."""
    if c.process_state not in ("new", "processing"):
        return {"skipped": c.process_state}
    c.process_state = "processing"
    db.commit()  # AI calls follow (seconds each): don't hold the database write lock while waiting for them
    scr = screen(c.text)
    u, cost = understand.understand(db, c, scr, agent)
    c.language, c.dialect = u.get("language"), u.get("dialect")
    c.sentiment, c.intent, c.risk = u.get("sentiment"), u.get("intent"), u.get("risk")
    c.confidence, c.classifier = u.get("confidence"), u.get("classifier")
    keep = {k: v for k, v in (c.understanding or {}).items() if k == "catchup_at"}  # catch-up marker survives
    c.understanding = {**u, **keep, "screen": scr.reasons}
    d = decide(db, c, u, scr)
    # the brain: who is talking, this post right now, the whole account, what was learned (read once, cached)
    dz = brain.dossier(db, c, fresh=True) if brain.enabled(db) else {}
    if d["reply"] and brain.post_paused_until(db.get(Media, c.media_id) if c.media_id else None):
        d["reply"], d["reason"] = False, d["reason"] + "; replies paused on this post (many negative comments right now)"

    # thread & loop guards
    if c.parent_ig_id and d["reply"]:
        parent_is_owner = db.query(Comment).filter_by(ig_comment_id=c.parent_ig_id, from_owner=True).first()
        if (parent_is_owner or _is_reply_to_our_reply(db, c)) and not settings.get(db, "comments.follow_up_replies"):
            d["reply"], d["reason"] = False, d["reason"] + "; follow-up replies disabled"
        if _ai_replies_in_thread(db, c.parent_ig_id) >= int(settings.get(db, "comments.max_replies_per_thread")):
            d["reply"], d["reason"] = False, d["reason"] + "; thread reply limit reached"
    if _commenter_reply_count(db, c.username, hours=24) >= 3:
        d["reply"], d["reason"] = False, d["reason"] + "; commenter already received 3 AI replies today (loop guard)"

    reply_text = None
    if d["reply"]:
        db.commit()
        dr, rc = reply.draft(db, c, u)
        cost += rc
        if dr.get("understood_as"):  # show the owner how the AI read the comment (Comments page "why")
            d["reason"] += f"; understood as: {str(dr['understood_as'])[:160]}"
        reply_text = reply.strip_noise(dr.get("reply", ""))
        if not dr.get("should_reply") or not reply_text:
            d["reply"] = False
            d["reason"] += "; drafting chose like-only"
            if dr.get("needs_owner"):
                d["escalate"], d["decision"] = True, "ask_owner"
                d["reason"] += " (needs an unverified fact)"
            elif settings.get(db, "comments.reply_mode") == "all" and str(dr.get("generator", "")).startswith("deterministic") \
                    and dr.get("reason") == "no safe deterministic reply available":
                # reply-to-all mode, but no AI answer was possible (budget used up / AI down). Not the owner's job:
                # owner 2026-12-04 "1,133 need me - why doesn't the AI answer them?" - 874 were only waiting for
                # budget. They are retried by themselves (retry_ai_skips) and no longer counted as "needs you".
                from ..ai import router as _ai
                if settings.get(db, "ai.free_only") and not _ai.available(db, "comment_reply"):
                    d["reason"] += " (like only: free mode)"
                elif _ai.available(db, "comment_reply") and float(settings.get(db, "ai.daily_budget_usd") or 0) > 0:
                    d["reason"] += " (AI unavailable or over budget - will retry by itself)"
                else:  # AI is switched off / not set up: then it really is the owner's reply
                    d["escalate"] = True
                    d["reason"] += " (AI is off - needs your reply)"
        else:
            qc = quality.check(db, c, reply_text, u)
            fixable = [b for b in qc.blocking if b.startswith(("repetitive", "too many emojis", "excessive punctuation", "reply language"))]
            wrong_lang = any(w.startswith("reply language") for w in qc.warnings)
            if (fixable and len(fixable) == len(qc.blocking)) or (qc.ok and wrong_lang):
                # one more draft instead of leaving the comment for the owner (repeated phrase, emoji count, language)
                why = "; ".join(fixable + [w for w in qc.warnings if w.startswith("reply language")])
                if any(x.startswith("reply language") for x in fixable + qc.warnings):
                    why += f" - write the reply in the SAME language as the comment ({u.get('language') or 'its language'})"
                db.commit()
                dr2, rc2 = reply.draft(db, c, {**u, "_retry": f"{why}; rejected draft: {reply_text}"})
                cost += rc2
                t2 = reply.strip_noise(dr2.get("reply", ""))
                if dr2.get("should_reply") and t2:
                    qc2 = quality.check(db, c, t2, u)
                    if qc2.ok:
                        dr, reply_text, qc = dr2, t2, qc2
            check = None
            if qc.ok and reply_text and not is_emoji_only(reply_text) and not str(dr.get("generator", "")).startswith("deterministic"):
                # self-check: one careful second read before posting (comments/critic.py)
                got = [g.get("text") for g in (dz.get("who") or {}).get("replies_they_got", [])]
                db.commit()
                check, kc = critic.review(db, c, u, reply_text, understood_as=dr.get("understood_as"), already_got=got)
                cost += kc
                if check.get("verdict") == "rewrite":
                    db.commit()
                    dr3, rc3 = reply.draft(db, c, {**u, "_retry": f"self-check: {check.get('fix') or 'not good enough'}; rejected draft: {reply_text}"})
                    cost += rc3
                    t3 = reply.strip_noise(dr3.get("reply", ""))
                    qc3 = quality.check(db, c, t3, u) if (dr3.get("should_reply") and t3) else None
                    check2 = None
                    if qc3 and qc3.ok:
                        db.commit()
                        check2, kc2 = critic.review(db, c, u, t3, understood_as=dr3.get("understood_as"), already_got=got)
                        cost += kc2
                    if qc3 and qc3.ok and check2 and check2.get("verdict") == "post":
                        dr, reply_text, qc, check = dr3, t3, qc3, {**check2, "rewritten": True}
                    else:
                        check = {**check, "verdict": "like_only", "fix": (check.get("fix") or "") + " (second draft not better)"}
                if check.get("verdict") == "like_only":
                    d["reply"] = False
                    d["reason"] += "; self-check: a like fits better" + (f" ({check.get('fix')})" if check.get("fix") else "")
            c.understanding = {**c.understanding, "qc": {"blocking": qc.blocking, "warnings": qc.warnings},
                               "reply_generator": dr.get("generator"),
                               **({"self_check": {k: check.get(k) for k in ("verdict", "fix", "skipped", "rewritten", "answers_the_comment", "generic", "invents_facts")}} if check else {})}
            if dz:
                c.understanding = {**c.understanding, "brain": brain.trace(dz, draft=dr, check=check, reply_text=reply_text if d["reply"] else None)}
            if not qc.ok:
                d["reply"] = False
                d["escalate"] = d["escalate"] or any("unverified" in b for b in qc.blocking) \
                    or settings.get(db, "comments.reply_mode") == "all"
                d["reason"] += "; QC blocked reply: " + "; ".join(qc.blocking)
            elif dr.get("needs_owner"):
                d["escalate"] = True
        c.ai_reply_text = reply_text

    if dz and "brain" not in (c.understanding or {}):
        c.understanding = {**(c.understanding or {}), "brain": brain.trace(dz)}
    if d["escalate"] and settings.get(db, "comments.self_sufficient"):
        # owner 2026-12-04: "don't leave anything that needs me". Nothing waits for him: an unverified fact or a
        # sensitive comment ends as a like (or no action for hostile/unsafe ones) instead of a "needs you" item.
        # Business leads are still listed on the Leads page by their intent; no fact is ever invented.
        d["escalate"] = False
        if not d["reply"] and d["decision"] in ("escalate", "ask_owner"):
            d["decision"] = "like_only" if d["like"] else "no_action"
        d["reason"] += " - handled without the owner (self-sufficient mode)"
    if d["like"] and not d["reply"] and d["decision"] in ("like_and_reply", "reply_only"):
        d["decision"] = "like_only"
    if not d["like"] and not d["reply"] and d["decision"] in ("like_and_reply", "like_only"):
        d["decision"] = "no_action"
    c.decision, c.decision_reason = d["decision"], d["reason"]
    c.needs_owner = bool(d["escalate"])
    c.escalation_reason = d["reason"] if d["escalate"] else None

    queued = []
    if d["like"] and policy.evaluate(db, "like_comment").allowed and igacct.cap_ok(db, "comment_likes"):
        if queue_action(db, c, "like", {}, delay_s=0):
            queued.append("like")
            c.like_status = "queued"
    elif d["like"]:
        c.like_status = "skipped"
    if d["reply"] and reply_text:
        grace = int(settings.get(db, "comments.reply_grace_seconds"))
        if policy.evaluate(db, "reply_comment").allowed and igacct.cap_ok(db, "comments_reply"):
            if queue_action(db, c, "reply", {"text": reply_text}, delay_s=grace):
                queued.append("reply")
                c.reply_status = "queued"
        else:
            c.reply_status = "drafted"  # visible in Comment Center, owner can post with one click
    if d["decision"] == "recommend_moderation" and policy.evaluate(db, "hide_spam").allowed:
        queue_action(db, c, "hide", {}, delay_s=0)
        queued.append("hide")
    if c.needs_owner:
        activity.notify(db, "comment_escalation", f"Comment needs you: {c.intent or 'unknown'}",
                        (c.text or "")[:200], level="action", ref={"comment_id": c.id},
                        dedupe_key=f"esc:{c.ig_comment_id}")
    c.process_state = "done"
    c.handled_at = utcnow()
    activity.log(db, agent, f"Public comment understood: {c.intent} -> {c.decision}", "ok",
                 source=c.classifier, cost_usd=cost,
                 result=", ".join(queued) + " queued" if queued else d["reason"][:300],
                 evidence={"comment_id": c.ig_comment_id, "decision": d, "understanding": {
                     k: u.get(k) for k in ("language", "dialect", "sentiment", "intent", "risk", "confidence", "meaning")}})
    return {"decision": d, "queued": queued, "cost": cost}


def _ai_replies_in_thread(db: Session, root_id: str) -> int:
    return db.query(ReplyRecord).filter(ReplyRecord.parent_ig_id == root_id, ReplyRecord.provenance == "ai").count()


def _is_reply_to_our_reply(db: Session, c: Comment) -> bool:
    return db.query(ReplyRecord).filter(ReplyRecord.parent_ig_id == c.parent_ig_id,
                                        ReplyRecord.provenance == "ai").count() > 0


def _commenter_reply_count(db: Session, username: str | None, hours: int) -> int:
    if not username:
        return 0
    since = utcnow() - timedelta(hours=hours)
    return (db.query(CommentAction).join(Comment, Comment.id == CommentAction.comment_id)
            .filter(Comment.username == username, CommentAction.action == "reply",
                    CommentAction.status.in_(("queued", "done")), CommentAction.created_at >= since).count())


def queue_action(db: Session, c: Comment, action: str, payload: dict, delay_s: int = 0,
                 initiated_by: str = "autopilot") -> CommentAction | None:
    key = f"{action}:{c.ig_comment_id}"
    if action == "unlike":
        key = f"unlike:{c.ig_comment_id}:{int(utcnow().timestamp())}"
    old = db.query(CommentAction).filter_by(idempotency_key=key).first()
    if old:
        if old.status in ("cancelled", "failed") and action in ("like", "reply"):
            # a new decision after a cancel/failure (e.g. catch-up): reuse the row, never a second live action
            old.status, old.payload, old.error, old.cancel_reason = "queued", payload, None, None
            old.attempts, old.not_before, old.initiated_by = 0, utcnow() + timedelta(seconds=delay_s), initiated_by
            db.flush()
            return old
        return None  # duplicate prevention (queued or done)
    a = CommentAction(comment_id=c.id, action=action, idempotency_key=key, payload=payload,
                      not_before=utcnow() + timedelta(seconds=delay_s), reversible=action in ("like", "unlike", "hide"),
                      initiated_by=initiated_by)
    db.add(a)
    db.flush()
    return a


# --------------------------------------------------------------------------- execution
POLICY_FOR = {"like": "like_comment", "unlike": "unlike_comment", "reply": "reply_comment", "hide": "hide_spam"}
HOURLY_SETTING = {"like": "comments.max_likes_per_hour", "reply": "comments.max_ai_replies_per_hour"}


BLOCK_PAUSE_HOURS = 6


def like_day_cap(db: Session) -> int:
    try:
        return int(settings.get(db, "comments.max_likes_per_day") or 1000)
    except (TypeError, ValueError):
        return 1000


PACE_FLOOR = 20          # the learned like speed never drops below this many per hour
MAX_LIKES_PER_TICK = 3   # even when the executor was idle for a while, never more than 3 likes back to back


def hourly_limit(db: Session, action: str) -> int:
    """The hourly limit in force. For likes this is the owner's limit, or the slower safe speed the app learned
    after Instagram blocked likes (comments.like_pace; raised again by 20 % per clean day, learning.recover_like_pace)."""
    limit = int(settings.get(db, HOURLY_SETTING[action]))
    if action == "like" and settings.get(db, "comments.smart_like_pacing", True):
        pace = settings.get(db, "comments.like_pace")
        if pace:
            return max(1, min(limit, int(pace)))
    return limit


def like_spacing_seconds(db: Session) -> float:
    return 3600.0 / max(1, hourly_limit(db, "like"))


def like_room_now(db: Session, now) -> int:
    """Smart pacing: likes are spread over the hour like a person would (one every 3600/limit seconds, with a
    little randomness) instead of 25 at once every 30 seconds until the hour's limit is used up. Bursts like that
    are what Instagram flags as abusive (2026-12-19)."""
    if not settings.get(db, "comments.smart_like_pacing", True):
        return 10 ** 6
    last = db.query(func.max(CommentAction.executed_at)).filter(CommentAction.action == "like",
                                                                CommentAction.status.in_(("done", "failed"))).scalar()
    if last is None:
        return 1
    gap = (now - last).total_seconds()
    spacing = like_spacing_seconds(db) * random.uniform(0.8, 1.25)
    return max(0, min(MAX_LIKES_PER_TICK, int(gap // spacing)))


def _slow_down_likes(db: Session) -> int:
    """Instagram refused likes as abusive: halve the like speed (never below PACE_FLOOR)."""
    now_pace = hourly_limit(db, "like")
    new = max(PACE_FLOOR, int(now_pace * 0.5))
    settings.set_(db, "comments.like_pace", new)
    settings.set_(db, "comments.like_pace_changed_at", utcnow().isoformat())
    activity.log(db, "account_health", "Like speed lowered after an Instagram block", "warn", result=f"{now_pace}/h -> {new}/h")
    return new


# --------------------------------------------------------------------------- like guard
# Owner 2026-12-20/21: "every few likes, check it is working and whether a block happened; if a block happens,
# stop at once". Before, likes stopped only after 5 failures in a row, and nothing checked that likes landed.
BLOCK_PATTERNS = ("abusive", "disallowed", "action block", "action was blocked", "temporarily blocked", "try again later",
                  "we restrict certain activity", "limit how often", "spam")
BLOCK_CODES = {368}
GUARD_STOP_DAYS = 30      # a block stops likes until the owner presses Resume (the queue is kept)
GUARD_FIRST_CHECK = 3     # after a start or a resume, check sooner


def is_block_error(text: str, code: int | None = None) -> bool:
    t = (text or "").lower()
    return (code in BLOCK_CODES) or any(w in t for w in BLOCK_PATTERNS)


def likes_stopped(db: Session) -> dict | None:
    return settings.get(db, "comments.like_guard_stopped")


def stop_likes(db: Session, reason: str, evidence: dict | None = None) -> None:
    """Stop automatic likes at once and keep them stopped until the owner resumes. Queued likes stay queued."""
    if likes_stopped(db):
        return
    now = utcnow()
    settings.set_(db, "breaker.like", (now + timedelta(days=GUARD_STOP_DAYS)).isoformat())
    settings.set_(db, "comments.like_guard_stopped", {"at": now.isoformat(), "reason": reason, "evidence": evidence or {}})
    if settings.get(db, "comments.smart_like_pacing", True):
        _slow_down_likes(db)
    activity.notify(db, "likes_stopped", "Likes stopped - Instagram may be blocking them",
                    f"{reason}. Nothing else is liked until you press Resume (Live or Inbox). Queued likes are kept.",
                    level="action", dedupe_key="likes_stopped", dedupe_hours=6)
    activity.log(db, "account_health", "Like guard stopped automatic likes", "warn", result=reason, evidence=evidence or {})


def resume_likes(db: Session) -> None:
    settings.set_(db, "breaker.like", None)
    settings.set_(db, "comments.like_guard_stopped", None)
    settings.set_(db, "comments.like_guard_checked_at", None)  # check again after the first few likes
    activity.log(db, "account_health", "Owner resumed automatic likes", "ok")


GUARD_WINDOW_MIN = 30     # before the first check, count the likes of the last 30 minutes
GUARD_FRESH_HOURS = 2     # only likes younger than this are read back (older ones prove nothing about now)


def _check_since(db: Session, fresh_only: bool = False):
    now = utcnow()
    checked = settings.get(db, "comments.like_guard_checked_at")
    since = now - timedelta(minutes=GUARD_WINDOW_MIN)
    if checked:
        try:
            since = datetime.fromisoformat(checked)
        except ValueError:
            pass
    return max(since, now - timedelta(hours=GUARD_FRESH_HOURS)) if fresh_only else since


def _likes_since_check(db: Session) -> int:
    return db.query(CommentAction).filter(CommentAction.action == "like", CommentAction.status == "done",
                                          CommentAction.executed_at > _check_since(db)).count()


def _like_count(client, ig_comment_id: str):
    data = client.get(ig_comment_id, fields="like_count") or {}
    v = data.get("like_count")
    return int(v) if isinstance(v, (int, float)) else None


def verify_likes(db: Session, client, force: bool = False) -> dict:
    """Do the likes really land? Read like_count of the likes sent since the last check (not the very last one -
    counters can lag a few seconds). 1+ = working. 0 on two of them = look at a comment liked a day ago: if Instagram
    shows likes there, new likes are not landing -> stop. If it shows 0 there too, like counts cannot prove anything
    and the guard relies on Instagram's error messages only (no false stop). Fewer than two new likes = wait."""
    now = utcnow()
    recent = (db.query(CommentAction, Comment).join(Comment, Comment.id == CommentAction.comment_id)
              .filter(CommentAction.action == "like", CommentAction.status == "done", Comment.deleted.is_(False),
                      CommentAction.executed_at > (now - timedelta(hours=GUARD_FRESH_HOURS) if force else _check_since(db, fresh_only=True)))
              .order_by(CommentAction.executed_at.desc()).limit(4).all())
    candidates = recent[1:4]
    if len(candidates) < 2:
        return {"at": now.isoformat(), "ok": None, "note": "waiting for more new likes to check", "checked": 0}
    zeros, checked = [], 0
    result: dict = {"at": now.isoformat()}
    for a, c in candidates:
        try:
            lc = _like_count(client, c.ig_comment_id)
        except GraphError as e:
            if is_block_error(str(e), e.code):
                stop_likes(db, f"Instagram refused a check: {str(e)[:160]}", {"comment_id": c.ig_comment_id})
                return {**result, "ok": False, "stopped": True, "checked": checked}
            continue  # deleted comment or a passing error: try the next one
        checked += 1
        if lc is None:
            result.update(ok=None, note="Instagram did not return like counts")
            break
        if lc >= 1:
            result.update(ok=True, note=f"like landed (comment shows {lc} like{'s' if lc != 1 else ''})")
            break
        zeros.append(c.ig_comment_id)
        if len(zeros) >= 2:
            break
    if "ok" not in result and len(zeros) >= 2:
        old = (db.query(CommentAction, Comment).join(Comment, Comment.id == CommentAction.comment_id)
               .filter(CommentAction.action == "like", CommentAction.status == "done", Comment.deleted.is_(False),
                       CommentAction.executed_at <= now - timedelta(days=1))
               .order_by(CommentAction.executed_at.desc()).first())
        control = None
        if old:
            try:
                control = _like_count(client, old[1].ig_comment_id)
            except GraphError:
                control = None
        if control and control >= 1:
            stop_likes(db, "The last likes are not landing on Instagram (0 likes on comments just liked, while older "
                           "liked comments show their likes)", {"zero": zeros, "control": old[1].ig_comment_id})
            result.update(ok=False, stopped=True)
        else:
            result.update(ok=None, note="Instagram shows 0 likes even on comments liked earlier - like counts cannot "
                                        "confirm likes; stopping on Instagram's error messages only")
    if "ok" not in result:
        result.update(ok=None, note="the comments checked were deleted - will check the next likes")
    result["checked"] = checked
    settings.set_(db, "comments.like_guard_checked_at", now.isoformat())
    settings.set_(db, "comments.like_guard_last", result)
    return result


def _guard_after_like(db: Session, client) -> None:
    if not settings.get(db, "comments.like_guard", True) or likes_stopped(db):
        return
    every = max(1, int(settings.get(db, "comments.like_guard_every") or 10))
    first = settings.get(db, "comments.like_guard_checked_at") is None
    if _likes_since_check(db) >= (min(every, GUARD_FIRST_CHECK) if first else every):
        try:
            verify_likes(db, client)
        except Exception as e:  # noqa: BLE001 - a failed check never stops likes by itself
            activity.log(db, "account_health", "Like check could not run", "warn", error=str(e)[:200])


def guard_status(db: Session) -> dict:
    every = max(1, int(settings.get(db, "comments.like_guard_every") or 10))
    return {"enabled": bool(settings.get(db, "comments.like_guard", True)), "every": every,
            "stopped": likes_stopped(db), "checked_at": settings.get(db, "comments.like_guard_checked_at"),
            "last": settings.get(db, "comments.like_guard_last"), "since_check": _likes_since_check(db)}


def breaker_open(db: Session, action: str) -> bool:
    until = settings.get(db, f"breaker.{action}")
    return bool(until and datetime.fromisoformat(until) > utcnow())


def _trip_breaker_if_needed(db: Session, action: str) -> None:
    since = utcnow() - timedelta(minutes=30)
    recent = (db.query(CommentAction).filter(CommentAction.action == action, CommentAction.executed_at >= since)
              .order_by(CommentAction.executed_at.desc()).limit(5).all())
    if len(recent) == 5 and all(a.status == "failed" for a in recent):
        # Instagram said the action itself is "abusive / not allowed" (an action block): pausing for an hour and
        # trying again only makes it worse, so wait much longer (2026-12-19: 3,167 likes were refused this way).
        blocked = any(w in str(a.error or "").lower() for a in recent for w in ("abusive", "disallowed", "action block", "temporarily blocked"))
        hours = BLOCK_PAUSE_HOURS if blocked else 1
        until = utcnow() + timedelta(hours=hours)
        settings.set_(db, f"breaker.{action}", until.isoformat())
        if blocked and action == "like" and settings.get(db, "comments.smart_like_pacing", True):
            _slow_down_likes(db)
        activity.notify(db, "circuit_breaker", f"Automatic {action}s paused for {hours} hour{'s' if hours != 1 else ''}",
                        ("Instagram refused the action as abusive / not allowed - paused automatically to protect the account."
                         if blocked else "5 consecutive failures - paused automatically.") + " See Account Health.", level="warning",
                        dedupe_key=f"breaker:{action}", dedupe_hours=hours)
        activity.log(db, "account_health", f"Circuit breaker opened for {action}", "warn")


FRESH_HOURS = 6        # a comment younger than this is "new" and always goes first
OLD_SHARE = 0.7        # default share of the hourly reply limit old comments may use (setting comments.old_share)


def _old_share(db: Session) -> float:
    try:
        return min(1.0, max(0.0, float(settings.get(db, "comments.old_share"))))
    except (TypeError, ValueError):
        return OLD_SHARE


def _left(db: Session, action: str, now) -> int:
    """How many more of this action may run in the rolling hour (and, for replies, the rolling day)."""
    done_hour = db.query(CommentAction).filter(CommentAction.action == action, CommentAction.status == "done",
                                               CommentAction.executed_at >= now - timedelta(hours=1)).count()
    left = hourly_limit(db, action) - done_hour
    if action == "reply":
        done_day = db.query(CommentAction).filter(CommentAction.action == "reply", CommentAction.status == "done",
                                                  CommentAction.executed_at >= now - timedelta(days=1)).count()
        left = min(left, int(settings.get(db, "comments.max_ai_replies_per_day")) - done_day)
    if action == "like":
        done_day = db.query(CommentAction).filter(CommentAction.action == "like", CommentAction.status == "done",
                                                  CommentAction.executed_at >= now - timedelta(days=1)).count()
        left = min(left, like_day_cap(db) - done_day)
    return max(0, left)


def waiting_reasons(db: Session) -> list[str]:
    """Why queued likes/replies are not going out right now, in plain words (owner 2026-12-05: "it says
    'waiting to send 13 - updating now' and nothing happens; if there is a problem, show what it is")."""
    now = utcnow()
    out = []
    queued = db.query(CommentAction).filter(CommentAction.status == "queued")
    for action, word in (("reply", "replies"), ("like", "likes")):
        n = queued.filter(CommentAction.action == action).count()
        if not n:
            continue
        if breaker_open(db, action):
            out.append(f"{n} {word}: paused after 5 failures in a row - resumes at {settings.get(db, f'breaker.{action}')[:16]} UTC")
            continue
        done_hour = db.query(CommentAction).filter(CommentAction.action == action, CommentAction.status == "done",
                                                   CommentAction.executed_at >= now - timedelta(hours=1)).count()
        hourly = hourly_limit(db, action)
        if action == "reply":
            done_day = db.query(CommentAction).filter(CommentAction.action == "reply", CommentAction.status == "done",
                                                      CommentAction.executed_at >= now - timedelta(days=1)).count()
            daily = int(settings.get(db, "comments.max_ai_replies_per_day"))
            if done_day >= daily:
                out.append(f"{n} replies: daily limit reached ({done_day} sent in the last 24 h, limit {daily}) - "
                           "raise 'Max AI replies / day' on Automation or wait")
                continue
        if action == "like" and likes_stopped(db):
            out.append(f"{n} likes: STOPPED by the like guard - {likes_stopped(db).get('reason', '')[:120]} - press Resume")
            continue
        if action == "like":
            done_day_l = db.query(CommentAction).filter(CommentAction.action == "like", CommentAction.status == "done",
                                                        CommentAction.executed_at >= now - timedelta(days=1)).count()
            if done_day_l >= like_day_cap(db):
                out.append(f"{n} likes: daily limit reached ({done_day_l}/{like_day_cap(db)} in 24 h) - continues as the day rolls")
                continue
        if done_hour >= hourly:
            out.append(f"{n} {word}: hourly limit reached ({done_hour}/{hourly}) - continues within the hour")
            continue
        if action == "like" and settings.get(db, "comments.smart_like_pacing", True):
            pace = settings.get(db, "comments.like_pace")
            out.append(f"{n} likes: sending one about every {int(like_spacing_seconds(db))} s (smart pacing"
                       + (f", slowed to {hourly}/h after a block" if pace else f", {hourly}/h") + ")")
            continue
        later = queued.filter(CommentAction.action == action, CommentAction.not_before > now).count()
        if later == n:
            first = queued.filter(CommentAction.action == action).order_by(CommentAction.not_before).first()
            mins = max(1, int((first.not_before - now).total_seconds() // 60) + 1)
            out.append(f"{n} {word}: short wait so you can reply yourself first / spacing - next in ~{mins} min")
        else:
            out.append(f"{n} {word}: sending now")
    return out


def pick_due(db: Session, now, limit: int = 25) -> list[CommentAction]:
    """Which queued actions run now. Owner (2026-12-03): 759 replies were waiting and new comments sat behind
    them, because replies were taken oldest-first and a run filled up with replies that could only be deferred.
    Now: hides first; new comments (< 6 h) before old ones, newest first; and only as many likes/replies as the
    hourly/daily limits still allow, with part of every hour kept free for new comments."""
    fresh_since = now - timedelta(hours=FRESH_HOURS)
    base = (db.query(CommentAction).join(Comment, Comment.id == CommentAction.comment_id)
            .filter(CommentAction.status == "queued", CommentAction.not_before <= now))
    newest = case((Comment.timestamp >= fresh_since, 0), else_=1)
    out = base.filter(CommentAction.action.in_(("hide", "unhide", "unlike"))).order_by(CommentAction.id).limit(limit).all()
    owner = base.filter(CommentAction.initiated_by == "owner", CommentAction.action == "reply") \
        .order_by(CommentAction.id).limit(limit).all()
    out += [a for a in owner if a not in out]
    fresh_part, old_part = [], []
    for action in ("reply", "like"):
        room = min(_left(db, action, now), limit)
        if action == "like":
            room = min(room, like_room_now(db, now))
        if room <= 0:
            continue
        q = base.filter(CommentAction.action == action)
        if action == "reply":
            q = q.filter(CommentAction.initiated_by != "owner")
        fresh = q.filter(Comment.timestamp >= fresh_since).order_by(Comment.timestamp.desc()).limit(room).all()
        fresh_part += fresh
        room -= len(fresh)
        if action == "reply":  # keep part of the hour (default 30%) for comments that are still to come
            hourly = int(settings.get(db, HOURLY_SETTING["reply"]))
            room = min(room, max(0, _left(db, "reply", now) - len(fresh) - int(hourly * (1 - _old_share(db)))))
        if room > 0:
            old_part += q.filter((Comment.timestamp < fresh_since) | Comment.timestamp.is_(None)) \
                .order_by(newest, Comment.timestamp.desc()).limit(room).all()
    # new comments' replies and likes before anything old
    return (out + fresh_part + old_part)[: limit * 3]


def queue_summary(db: Session) -> dict:
    """Waiting likes/replies split into new and old, with a rough time to clear the old ones."""
    now = utcnow()
    fresh_since = now - timedelta(hours=FRESH_HOURS)
    base = db.query(CommentAction).join(Comment, Comment.id == CommentAction.comment_id).filter(CommentAction.status == "queued")
    out = {}
    for action in ("reply", "like"):
        q = base.filter(CommentAction.action == action)
        new = q.filter(Comment.timestamp >= fresh_since).count()
        out[action] = {"new": new, "old": q.count() - new}
    hourly = int(settings.get(db, HOURLY_SETTING["reply"])) * _old_share(db)
    out["old_replies_clear_hours"] = round(out["reply"]["old"] / hourly, 1) if hourly else None
    return out


def cancel_old(db: Session, older_than_hours: int = 24, keep_likes: bool = True) -> dict:
    """Owner button: drop the waiting backlog older than N hours so the app works on new comments only.
    Likes are kept by default (cheap and harmless); 'Catch up' can queue the old ones again later."""
    cut = utcnow() - timedelta(hours=max(1, int(older_than_hours)))
    acts = ("reply",) if keep_likes else ("reply", "like")
    rows = (db.query(CommentAction).join(Comment, Comment.id == CommentAction.comment_id)
            .filter(CommentAction.status == "queued", CommentAction.action.in_(acts),
                    (Comment.timestamp < cut) | Comment.timestamp.is_(None)).all())
    for a in rows:
        a.status, a.cancel_reason = "cancelled", f"owner cleared the backlog older than {older_than_hours} h"
        c = db.get(Comment, a.comment_id)
        if c is not None:
            _sync_status(c, a)
    activity.log(db, "community_engagement", "Owner cleared the old backlog", "ok",
                 result=f"{len(rows)} waiting action(s) older than {older_than_hours} h cancelled")
    return {"cancelled": len(rows)}


def execute_due(db: Session, agent_actions: set[str], limit: int = 25, client_factory=None) -> dict:
    """Execute queued actions whose grace period elapsed. Safe to call repeatedly."""
    now = utcnow()
    due = pick_due(db, now, limit)
    stats = {"done": 0, "failed": 0, "cancelled": 0, "deferred": 0}
    if not due:
        return stats
    acct = igacct.active_account(db)
    client = None
    for a in due:
        db.commit()  # commit the previous action before the next API call (short write locks, no lost results)
        c = db.get(Comment, a.comment_id)
        pol = POLICY_FOR[a.action]
        owner_initiated = a.initiated_by == "owner"
        if pol not in agent_actions:
            a.status, a.error = "failed", "agent not permitted"
            stats["failed"] += 1
            continue
        d = policy.evaluate(db, pol, owner_approved=owner_initiated)
        if not d.allowed:
            a.status, a.cancel_reason = "cancelled", d.reason
            stats["cancelled"] += 1
            _sync_status(c, a)
            continue
        if c.deleted:
            a.status, a.cancel_reason = "cancelled", "comment deleted"
            stats["cancelled"] += 1
            continue
        limited = (not owner_initiated) or a.action == "like"   # likes queued by Like scan / Catch up obey the limits too
        if breaker_open(db, a.action) and limited:
            stats["deferred"] += 1
            continue
        if a.action in HOURLY_SETTING and limited:
            hour_ago = now - timedelta(hours=1)
            done_hour = db.query(CommentAction).filter(CommentAction.action == a.action, CommentAction.status == "done",
                                                       CommentAction.executed_at >= hour_ago).count()
            if done_hour >= hourly_limit(db, a.action):
                a.not_before = now + timedelta(minutes=10)
                stats["deferred"] += 1
                continue
            if a.action == "like":
                done_day = db.query(CommentAction).filter(CommentAction.action == "like", CommentAction.status == "done",
                                                          CommentAction.executed_at >= now - timedelta(days=1)).count()
                if done_day >= like_day_cap(db):
                    a.not_before = now + timedelta(hours=1)
                    stats["deferred"] += 1
                    continue
            if a.action == "reply":
                day_ago = now - timedelta(days=1)
                done_day = db.query(CommentAction).filter(CommentAction.action == "reply", CommentAction.status == "done",
                                                          CommentAction.executed_at >= day_ago).count()
                if done_day >= int(settings.get(db, "comments.max_ai_replies_per_day")):
                    a.not_before = now + timedelta(hours=1)
                    stats["deferred"] += 1
                    continue
        if a.action == "reply":
            # Owner replied manually meanwhile? (local knowledge)
            human = db.query(ReplyRecord).filter_by(parent_ig_id=c.ig_comment_id, provenance="human").first()
            if human:
                a.status, a.cancel_reason = "cancelled", "owner replied manually"
                c.reply_status = "cancelled"
                stats["cancelled"] += 1
                continue
            if c.reply_status == "posted":
                a.status, a.cancel_reason = "cancelled", "already replied"
                stats["cancelled"] += 1
                continue
        try:
            client = client or (client_factory(db) if client_factory else igacct.client_for(db, acct))
            if a.action == "reply":
                # Fresh check against Instagram: comment still exists + no owner reply yet.
                try:
                    live = client.get_comment(c.ig_comment_id)
                except GraphError as e:
                    if e.kind == "unsupported" or e.status == 404:
                        mark_deleted(db, c)
                        a.status, a.cancel_reason = "cancelled", "comment no longer exists"
                        stats["cancelled"] += 1
                        continue
                    raise
                if live.get("hidden"):
                    a.status, a.cancel_reason = "cancelled", "comment is hidden"
                    stats["cancelled"] += 1
                    continue
                owner = owner_username(db)
                # Instagram threads are one level deep: a reply inside a thread has no /replies of its own.
                # The owner's answer then sits in the parent thread, addressed to this person.
                thread = c.parent_ig_id or c.ig_comment_id
                for page, _ in client.paginate(f"{thread}/replies", fields="id,text,username,timestamp"):
                    for r in page:
                        if (r.get("username") or "").lower() == owner:
                            if c.parent_ig_id and not (c.username and f"@{c.username.lower()}" in (r.get("text") or "").lower()
                                                       and str(r.get("timestamp") or "") >= (c.timestamp.isoformat() if c.timestamp else "")):
                                continue  # an owner reply in the thread, but to someone else
                            rc, _new = ingest(db, {**r, "parent_id": thread}, media=db.get(Media, c.media_id) if c.media_id else None,
                                              via="poll", historical=False)
                            if not db.query(ReplyRecord).filter_by(ig_comment_id=rc.ig_comment_id, provenance="ai").first():
                                a.status, a.cancel_reason = "cancelled", "owner replied manually"
                    break
                if a.status == "cancelled":
                    c.reply_status = "cancelled"
                    stats["cancelled"] += 1
                    continue
                text = a.payload["text"]
                if c.parent_ig_id:
                    # "(#100) Field is only available for top-level comments": answer in the parent thread and
                    # address the person, the way Instagram's own app does it
                    if c.username and not text.lower().startswith(f"@{c.username.lower()}"):
                        text = f"@{c.username} {text}"
                    res = client.reply_to_comment(c.parent_ig_id, text)
                else:
                    res = client.reply_to_comment(c.ig_comment_id, text)
                a.ig_object_id = str(res.get("id")) if res.get("id") else None
                rid = a.ig_object_id or f"pending:{a.id}"
                seen = db.query(ReplyRecord).filter_by(ig_comment_id=rid).first()
                if seen:
                    # the comment sync saw our reply first and took it for the owner's own words: correct that
                    seen.provenance, seen.ai_action_id = "ai", a.id
                    from ..models import VoiceExample
                    db.query(VoiceExample).filter(VoiceExample.source == "human_reply",
                                                  VoiceExample.reply_text.in_([a.payload["text"], text])) \
                        .update({"active": False}, synchronize_session=False)
                else:
                    db.add(ReplyRecord(ig_comment_id=rid, parent_ig_id=c.ig_comment_id,
                                       text=text, provenance="ai", ai_action_id=a.id))
                c.reply_status = "posted"
                try:
                    like_after_reply(db, c)
                except Exception:  # noqa: BLE001 - the like is a bonus, never fail the reply
                    pass
            elif a.action == "like":
                style = settings.get(db, "ig.like_endpoint_style")
                client.like_comment(acct.ig_user_id, c.ig_comment_id, style)
                c.like_status = "liked"
                igacct.set_cap(db, "comment_likes", "authorized", "verified by a successful live like")
            elif a.action == "unlike":
                client.unlike_comment(acct.ig_user_id, c.ig_comment_id, settings.get(db, "ig.like_endpoint_style"))
                c.like_status = "unliked"
            elif a.action == "hide":
                client.hide_comment(c.ig_comment_id, True)
                c.hidden = True
            a.status, a.executed_at, a.result = "done", utcnow(), {"ok": True}
            stats["done"] += 1
            db.commit()  # record the external write at once: a failure later must never cause it to be sent again
            activity.log(db, "community_engagement",
                         {"like": "Comment successfully liked", "reply": "Context-aware public reply published",
                          "unlike": "Comment unliked (owner request)", "hide": "Spam comment hidden"}[a.action],
                         "ok", source="instagram_graph_api", external_write=True,
                         evidence={"comment_id": c.ig_comment_id, "action_id": a.id, "text": a.payload.get("text")})
            if a.action == "like":
                _guard_after_like(db, client)  # every few likes: do they really land?
        except GraphError as e:
            a.attempts += 1
            a.executed_at = utcnow()
            a.error = f"{e.kind}: {e}"
            if e.kind == "token" and acct:
                igacct.mark_token_failure(db, acct, e)
            gone = bool(re.search(r"could not be loaded|does not exist|no longer|unsupported get request|deleted", str(e), re.I))
            if gone:
                # the comment was deleted on Instagram - nothing to do, and liking still works for everything else
                a.status, a.cancel_reason = "cancelled", "comment no longer exists"
                c.deleted = True
                _sync_status(c, a)
                stats["cancelled"] += 1
                continue
            if a.action == "reply" and re.search(r"does not support the requested response format|only available for top-level", str(e), re.I):
                # Instagram will not take a reply on this thread (parent removed/restricted): nothing the owner can fix
                a.status, a.cancel_reason = "cancelled", "Instagram does not allow a reply on this thread"
                _sync_status(c, a)
                stats["cancelled"] += 1
                continue
            if a.action == "like" and e.kind == "permission":
                igacct.set_cap(db, "comment_likes", "requires_app_review", f"probe: {e}")
            if a.action == "like" and is_block_error(str(e), e.code):
                # the first sign of a block stops likes at once (was: only after 5 failures in a row)
                a.status = "failed"
                stats["failed"] += 1
                _sync_status(c, a)
                activity.log(db, "community_engagement", "like refused by Instagram", "failed", source="instagram_graph_api",
                             error=str(e), external_write=True, evidence={"comment_id": c.ig_comment_id})
                stop_likes(db, f"Instagram refused a like: {str(e)[:160]}", {"comment_id": c.ig_comment_id, "code": e.code})
                continue
            if e.kind in ("throttled", "network", "transient") and a.attempts < 5:
                a.not_before = utcnow() + timedelta(minutes=2 * a.attempts)
                stats["deferred"] += 1
            else:
                a.status = "failed"
                stats["failed"] += 1
                _sync_status(c, a)
                activity.notify(db, "comment_action_failed", f"Could not {a.action} a comment - needs you",
                                f"@{c.username or '?'}: {(c.text or '')[:120]} | Instagram said: {str(e)[:160]}",
                                level="action", ref={"comment_id": c.id}, dedupe_key=f"actfail:{a.id}")
                activity.log(db, "community_engagement", f"{a.action} failed", "failed", source="instagram_graph_api",
                             error=str(e), external_write=True, evidence={"comment_id": c.ig_comment_id})
                _trip_breaker_if_needed(db, a.action)
    return stats


def _sync_status(c: Comment, a: CommentAction) -> None:
    if a.action == "like":
        c.like_status = "failed" if a.status == "failed" else ("skipped" if a.status == "cancelled" else c.like_status)
    elif a.action == "reply":
        c.reply_status = "failed" if a.status == "failed" else ("cancelled" if a.status == "cancelled" else c.reply_status)


def emergency_stop(db: Session) -> int:
    """AUTOPILOT OFF: cancel every pending external write."""
    settings.set_(db, "autopilot.enabled", False)
    n = 0
    for a in db.query(CommentAction).filter(CommentAction.status == "queued", CommentAction.initiated_by != "owner"):
        a.status, a.cancel_reason = "cancelled", "emergency stop"
        n += 1
    from ..models import PublishItem
    for p in db.query(PublishItem).filter(PublishItem.status == "pending"):
        p.status, p.error = "cancelled", "emergency stop"
        n += 1
    activity.log(db, "security_policy", "AUTOPILOT OFF - emergency stop", "ok", result=f"{n} pending external writes cancelled")
    return n
