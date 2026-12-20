"""Account pulse: what is happening across all posts right now, and early warnings.

Every few minutes (job brain_pulse) the comments of the last days are read from the local database:
  * per post: comments in the last 1 h / 3 h / 24 h and their mood;
  * hot: a post suddenly gets many comments (at least 3x its own 24 h pace and 10+ in an hour) - good news;
  * negative spike: 5+ negative comments in 3 h making up 40 %+ of that post's comments - a pile-on.
A negative spike notifies the owner and (setting comments.pause_on_negative_spike) pauses automatic replies on that
post for 6 hours, so the app never argues into a pile-on. Likes on positive comments continue as usual.
Nothing here calls Instagram; it only reads what the normal sync stored.
"""
from __future__ import annotations

from collections import Counter
from datetime import timedelta

from sqlalchemy.orm import Session

from .. import activity, settings
from ..models import Comment, Media, utcnow

PAUSE_HOURS = 6
HOT_MIN_PER_HOUR = 10
NEG_MIN = 5
NEG_SHARE = 0.4


def compute(db: Session) -> dict:
    now = utcnow()
    h1, h3, d1, d2 = now - timedelta(hours=1), now - timedelta(hours=3), now - timedelta(hours=24), now - timedelta(hours=48)
    rows = (db.query(Comment.media_id, Comment.timestamp, Comment.sentiment, Comment.username)
            .filter(Comment.from_owner.is_(False), Comment.deleted.is_(False), Comment.timestamp >= d2).all())
    per: dict[int, dict] = {}
    mood24, prev24 = Counter(), 0
    for mid, ts, sent, _user in rows:
        if ts is None:
            continue
        if ts < d1:
            prev24 += 1
            continue
        mood24[sent or "unknown"] += 1
        if mid is None:
            continue
        p = per.setdefault(mid, {"media_id": mid, "c1h": 0, "c3h": 0, "c24h": 0, "neg3h": 0, "pos3h": 0})
        p["c24h"] += 1
        if ts >= h3:
            p["c3h"] += 1
            p["neg3h"] += sent == "negative"
            p["pos3h"] += sent == "positive"
        if ts >= h1:
            p["c1h"] += 1
    hot, spikes = [], []
    for p in per.values():
        pace = p["c24h"] / 24.0
        p["hot"] = p["c1h"] >= max(HOT_MIN_PER_HOUR, 3 * pace)
        p["negative_spike"] = p["neg3h"] >= NEG_MIN and p["neg3h"] / max(1, p["c3h"]) >= NEG_SHARE
        if p["hot"]:
            hot.append(p)
        if p["negative_spike"]:
            spikes.append(p)
    first_seen = {}
    for (user,) in db.query(Comment.username).filter(Comment.from_owner.is_(False), Comment.timestamp >= d1).distinct():
        if user:
            first_seen[user] = True
    new_people = 0
    if first_seen:
        older = {u for (u,) in db.query(Comment.username).filter(Comment.username.in_(list(first_seen)[:900]),
                                                                  Comment.timestamp < d1).distinct()}
        new_people = len([u for u in list(first_seen)[:900] if u not in older])
    media = {m.id: m for m in db.query(Media).filter(Media.id.in_(list(per) or [-1]))}

    def card(p: dict) -> dict:
        m = media.get(p["media_id"])
        return {**p, "caption": (m.caption or "")[:90] if m else "", "thumbnail_url": m.thumbnail_url if m else None,
                "permalink": m.permalink if m else None,
                "replies_paused_until": (m.features or {}).get("replies_paused_until") if m else None}
    c24 = sum(p["c24h"] for p in per.values()) + sum(1 for r in rows if r[0] is None and r[1] and r[1] >= d1)
    return {
        "at": now.isoformat(),
        "comments_24h": c24,
        "comments_prev_24h": prev24,
        "change_pct": round(100.0 * (c24 - prev24) / prev24, 1) if prev24 else None,
        "mood_24h": dict(mood24),
        "new_people_24h": new_people,
        "busiest_posts": [card(p) for p in sorted(per.values(), key=lambda x: -x["c24h"])[:6]],
        "hot": [card(p) for p in sorted(hot, key=lambda x: -x["c1h"])],
        "negative_spikes": [card(p) for p in spikes],
    }


def run(db: Session) -> dict:
    """Job brain_pulse: warn about pile-ons (and pause replies there), celebrate hot posts."""
    snap = compute(db)
    paused = 0
    for p in snap["negative_spikes"]:
        m = db.get(Media, p["media_id"])
        if not m:
            continue
        activity.notify(db, "negative_spike", "Many negative comments on one post",
                        f"{p['neg3h']} of the last {p['c3h']} comments are negative: {(m.caption or '')[:80]}"
                        + (" - automatic replies there are paused for 6 hours." if settings.get(db, "comments.pause_on_negative_spike", True) else ""),
                        level="warning", ref={"media_id": m.id}, dedupe_key=f"negspike:{m.id}", dedupe_hours=PAUSE_HOURS)
        if settings.get(db, "comments.pause_on_negative_spike", True):
            feats = dict(m.features or {})
            until = (utcnow() + timedelta(hours=PAUSE_HOURS)).isoformat()
            if not feats.get("replies_paused_until") or feats["replies_paused_until"] < utcnow().isoformat():
                feats["replies_paused_until"] = until
                m.features = feats
                paused += 1
                activity.log(db, "account_health", "Automatic replies paused on a post (negative spike)", "warn",
                             result=f"{p['neg3h']}/{p['c3h']} negative in 3 h", evidence={"media_id": m.id})
    for p in snap["hot"]:
        activity.notify(db, "hot_post", "A post is taking off", f"{p['c1h']} comments in the last hour: {p['caption'][:80]}",
                        level="info", ref={"media_id": p["media_id"]}, dedupe_key=f"hot:{p['media_id']}", dedupe_hours=12)
    return {"spikes": len(snap["negative_spikes"]), "paused": paused, "hot": len(snap["hot"]), "comments_24h": snap["comments_24h"]}
