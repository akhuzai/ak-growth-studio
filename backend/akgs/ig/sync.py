"""Instagram synchronisation: historical audit, incremental new-post detection, comments,
insights checkpoints and account snapshots. All reads use official Graph API endpoints.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from .. import activity, settings
from ..comments import engine as cengine
from ..models import Comment, IGAccount, Media, MetricSnapshot, ReplyRecord, utcnow
from . import metrics as M
from .account import active_account, client_for, mark_token_failure, set_cap
from .graph import GraphClient, GraphError, usage_state

HASHTAG_RE = re.compile(r"#([\w؀-ۿ]+)")


def parse_ts(v) -> datetime | None:
    if not v:
        return None
    try:
        dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        try:
            dt = datetime.strptime(str(v), "%Y-%m-%dT%H:%M:%S%z")
        except ValueError:
            return None
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def age_hours(m: Media) -> float:
    return ((utcnow() - m.timestamp).total_seconds() / 3600) if m.timestamp else 1e9


# --------------------------------------------------------------------------- adaptive polling
def schedule_media(m: Media, comments_only: bool = False) -> None:
    """Set next poll times by age tier + momentum, stretched under API quota pressure.

    comments_only: the comment sweep (every minute for new posts) must only move the comment timer. Until 2.0.19
    it also re-set the metrics timer to "now + 5 min" / "now + 6 h" on every pass, so it never came due: live
    2026-12-04 every metrics sweep measured 0 posts, and new Reels kept their first 7-hour numbers for days."""
    age = age_hours(m)
    hot = bool((m.momentum or {}).get("hot"))
    if age < 48:
        tier, c_int, m_int = "new", 1, None  # owner: check new posts' comments every minute
    elif age < 24 * 14:
        tier, c_int, m_int = "recent", 15, 6 * 60
    elif age < 24 * 90:
        tier, c_int, m_int = "mature", 60, 24 * 60
    else:
        tier, c_int, m_int = "archive", 6 * 60, 7 * 24 * 60
    if hot:
        c_int, m_int = max(1, c_int // 4), 60 if m_int is None else min(m_int, 3 * 60)
    stretch = 1 + 3 * usage_state().pressure()
    now = utcnow()
    m.poll_tier = tier + ("+hot" if hot else "")
    m.next_comments_at = now + timedelta(minutes=c_int * stretch)
    if comments_only:
        return  # never touch the metrics timer here (None = "measure now" must stay None)
    if m_int is None:
        # next checkpoint (1h,3h,6h,12h,24h,48h...)
        nxt = next((cp for cp in M.CHECKPOINTS_H if cp > age + 0.05), None)
        due = (m.timestamp + timedelta(hours=nxt)) if (nxt and m.timestamp) else now + timedelta(hours=1)
        m.next_metrics_at = max(due, now + timedelta(minutes=5))
    else:
        nxt = next((cp for cp in M.CHECKPOINTS_H if cp > age + 0.05), None)
        cp_due = (m.timestamp + timedelta(hours=nxt)) if (nxt and m.timestamp) else None
        regular = now + timedelta(minutes=m_int * stretch)
        m.next_metrics_at = min(cp_due, regular) if cp_due and cp_due > now else regular


# --------------------------------------------------------------------------- media upsert
def upsert_media(db: Session, acct: IGAccount, d: dict, *, origin: str) -> tuple[Media, bool]:
    mid = str(d["id"])
    m = db.query(Media).filter_by(ig_media_id=mid).first()
    is_new = m is None
    if is_new:
        m = Media(ig_media_id=mid, account_id=acct.id, origin=origin)
        db.add(m)
    m.media_type = d.get("media_type") or m.media_type
    m.media_product_type = d.get("media_product_type") or m.media_product_type
    m.caption = d.get("caption", m.caption)
    m.permalink = d.get("permalink") or m.permalink
    m.shortcode = d.get("shortcode") or m.shortcode
    m.timestamp = parse_ts(d.get("timestamp")) or m.timestamp
    if d.get("thumbnail_url") or d.get("media_url"):
        m.thumbnail_url = d.get("thumbnail_url") or (d.get("media_url") if d.get("media_type") == "IMAGE" else m.thumbnail_url)
        m.media_url = d.get("media_url")
        m.media_url_fetched_at = utcnow()
    m.like_count = d.get("like_count", m.like_count)
    m.comments_count = d.get("comments_count", m.comments_count)
    m.children = [c for c in (d.get("children") or {}).get("data", [])] or m.children
    m.is_story = m.media_product_type == "STORY"
    # Meta's API has no field that says whether a reel is a Trial Reel (trial_params exists only when
    # publishing). So a reel is a trial when this app published it as one, or when the owner marks it.
    feats = dict(m.features or {})
    feats.pop("deleted_on_instagram", None)
    if "is_shared_to_feed" in d:
        feats["is_shared_to_feed"] = d.get("is_shared_to_feed")
    if not feats.get("trial_source"):
        from ..models import PublishItem
        pi = db.query(PublishItem).filter_by(published_ig_media_id=mid).first()
        if pi is not None and pi.trial:
            m.is_trial = True
            feats["trial_source"] = "published_by_app"
    m.features = feats
    if d.get("media_audio_type"):
        m.audio_type = d["media_audio_type"]
    tags = dict(m.tags or {})
    tags["hashtags"] = {"value": HASHTAG_RE.findall(m.caption or ""), "source": "caption", "verified": True}
    m.tags = tags
    m.last_synced_at = utcnow()
    if is_new:
        schedule_media(m)
    db.flush()
    return m, is_new


def _after_new_media(db: Session, m: Media, *, live: bool) -> None:
    """Kick off the per-media pipeline (deduplicated)."""
    from ..jobs.core import enqueue
    kind = "analyze_published_media"
    enqueue(db, kind, {"media_id": m.id}, priority=6 if live else 2, dedupe_key=f"pubanalysis:{m.id}")
    enqueue(db, "ig_media_metrics", {"media_id": m.id}, priority=5, dedupe_key=f"metrics:{m.id}")
    if live:
        enqueue(db, "comment_sync", {"media_id": m.id}, priority=8, dedupe_key=f"csync:{m.id}")
        label = "Reel" if m.media_product_type == "REELS" else "post"
        activity.log(db, "account_auditor", f"New {label} discovered", "ok", source="instagram_graph_api",
                     evidence={"ig_media_id": m.ig_media_id, "permalink": m.permalink})
        activity.notify(db, "new_media", f"New {label} detected - monitoring started",
                        (m.caption or "")[:120], level="info", ref={"media_id": m.id}, dedupe_key=f"newmedia:{m.id}")


def historical_sync(db: Session, max_pages: int = 4, client: GraphClient | None = None) -> dict:
    acct = active_account(db)
    if not acct:
        return {"skipped": "not connected"}
    if acct.historical_done:
        return {"skipped": "historical audit complete"}
    client = client or client_for(db, acct)
    added = 0
    pages = 0
    try:
        for items, cursor in client.list_media(acct.ig_user_id, after=acct.historical_cursor):
            for d in items:
                m, new = upsert_media(db, acct, d, origin="historical")
                if new:
                    added += 1
                    _after_new_media(db, m, live=False)
            acct.historical_cursor = cursor
            pages += 1
            db.flush()
            if cursor is None:
                acct.historical_done = True
                break
            if pages >= max_pages:
                break
    except GraphError as e:
        mark_token_failure(db, acct, e)
        raise
    if acct.historical_done:
        activity.notify(db, "historical_done", "Historical account audit finished",
                        f"{db.query(Media).filter_by(account_id=acct.id).count()} posts indexed.", level="info",
                        dedupe_key="historical_done", dedupe_hours=24 * 365)
    return {"pages": pages, "added": added, "done": acct.historical_done}


def incremental_sync(db: Session, client: GraphClient | None = None) -> dict:
    """Check the newest media page for posts not yet known (new-post detection)."""
    acct = active_account(db)
    if not acct:
        return {"skipped": "not connected"}
    client = client or client_for(db, acct)
    new_live = 0
    try:
        prof = client.me(acct.ig_user_id)
        acct.username = prof.get("username") or acct.username
        acct.name = prof.get("name") or acct.name
        acct.profile_picture_url = prof.get("profile_picture_url") or acct.profile_picture_url
        acct.account_type = prof.get("account_type") or acct.account_type
        acct.media_count = prof.get("media_count", acct.media_count)
        for items, _cursor in client.list_media(acct.ig_user_id, page_size=25):
            known_streak = 0
            for d in items:
                exists = db.query(Media.id).filter_by(ig_media_id=str(d["id"])).first()
                ts = parse_ts(d.get("timestamp"))
                live = (not exists) and ts is not None and ts >= acct.connected_at - timedelta(hours=6)
                m, new = upsert_media(db, acct, d, origin="new" if live else "historical")
                if new:
                    _after_new_media(db, m, live=live)
                    new_live += 1 if live else 0
                else:
                    known_streak += 1
            break  # newest page is enough; the historical job covers the rest
    except GraphError as e:
        mark_token_failure(db, acct, e)
        raise
    acct.last_sync_at = utcnow()
    return {"new_live_media": new_live}


def stories_sync(db: Session, client: GraphClient | None = None) -> dict:
    acct = active_account(db)
    if not acct:
        return {"skipped": "not connected"}
    client = client or client_for(db, acct)
    n = 0
    try:
        for items, _ in client.list_stories(acct.ig_user_id):
            for d in items:
                d["media_product_type"] = "STORY"
                m, new = upsert_media(db, acct, d, origin="new")
                if new:
                    n += 1
                    from ..jobs.core import enqueue
                    enqueue(db, "ig_media_metrics", {"media_id": m.id}, priority=5, dedupe_key=f"metrics:{m.id}")
            break
        set_cap(db, "stories", "authorized", "stories endpoint returned data")
    except GraphError as e:
        if e.kind in ("permission", "unsupported"):
            set_cap(db, "stories", "requires_permission", f"probe: {e}")
            return {"stories": 0, "note": str(e)}
        raise
    return {"stories": n}


# --------------------------------------------------------------------------- comments
def media_refresh(db: Session, max_pages: int = 4, client: GraphClient | None = None) -> dict:
    """Re-read every known post's fields once a day (like/comment counts, feed sharing, fresh media URLs).
    Without it, older posts keep the counts from the day they were imported. Resumable: the page cursor is
    saved between runs; new posts are left to the historical/incremental syncs."""
    acct = active_account(db)
    if not acct:
        return {"skipped": "not connected"}
    st = dict(settings.get(db, "sync.media_refresh") or {})
    if st.get("done_at") and not st.get("cursor"):
        try:
            last = datetime.fromisoformat(st["done_at"])
        except ValueError:
            last = None
        if last and utcnow() - last < timedelta(hours=20):
            return {"skipped": "refreshed in the last 20 hours"}
    client = client or client_for(db, acct)
    pages = refreshed = 0
    cursor = st.get("cursor")
    try:
        for items, nxt in client.list_media(acct.ig_user_id, after=cursor):
            for d in items:
                if db.query(Media.id).filter_by(ig_media_id=str(d["id"])).first():
                    upsert_media(db, acct, d, origin="historical")
                    refreshed += 1
            pages += 1
            cursor = nxt
            if nxt is None or pages >= max_pages:
                break
    except GraphError as e:
        mark_token_failure(db, acct, e)
        raise
    if cursor is None:
        st = {"cursor": None, "done_at": utcnow().isoformat()}
    else:
        st["cursor"] = cursor
    settings.set_(db, "sync.media_refresh", st)
    return {"pages": pages, "refreshed": refreshed, "pass_complete": cursor is None}


def sync_comments_for(db: Session, m: Media, client: GraphClient, max_pages: int = 4) -> dict:
    baseline = not (m.features or {}).get("comments_baselined")
    historical = baseline and m.origin == "historical"
    # On the first scan of an old post, only comments written before Instagram was connected are history.
    # Anything written after connecting is a real new comment (ingest still applies the live window).
    acct = db.get(IGAccount, m.account_id) if historical else None
    cutoff = acct.connected_at if acct and acct.connected_at else None

    def _hist(d: dict) -> bool:
        if not historical:
            return False
        ts = cengine._parse_ts(d.get("timestamp"))
        return cutoff is None or ts is None or ts <= cutoff
    new_live, seen = 0, set()
    pages = 0
    for items, cursor in client.list_comments(m.ig_media_id):
        pages += 1
        for d in items:
            seen.add(str(d["id"]))
            c, is_new = cengine.ingest(db, {**d, "media": {"id": m.ig_media_id}}, media=m, via="poll", historical=_hist(d))
            if is_new and c.process_state == "new":
                new_live += 1
                _enqueue_process(db, c)
            for r in (d.get("replies") or {}).get("data", []):
                seen.add(str(r["id"]))
                rc, rnew = cengine.ingest(db, {**r, "parent_id": d["id"]}, media=m, via="poll", historical=_hist(r))
                if rnew and rc.process_state == "new":
                    new_live += 1
                    _enqueue_process(db, rc)
        if cursor is None or pages >= max_pages:
            break
    full_scan = pages < max_pages
    deleted = 0
    if full_scan:
        # comments we know about that vanished from a complete listing were deleted/removed
        for c in db.query(Comment).filter(Comment.media_id == m.id, Comment.deleted.is_(False)):
            if c.ig_comment_id not in seen and not c.ig_comment_id.startswith("pending:"):
                if c.from_owner:
                    rr = db.query(ReplyRecord).filter_by(ig_comment_id=c.ig_comment_id).first()
                    if rr and rr.provenance == "ai" and not rr.removed_at:
                        if c.parent_ig_id and c.parent_ig_id not in seen:
                            # the commenter deleted their comment and our reply went with it - not the owner's doing
                            rr.provenance, rr.removed_at = "ai_parent_deleted", utcnow()
                        else:
                            rr.provenance, rr.removed_at = "ai_removed", utcnow()
                            _lesson_ai_removed(db, rr)
                cengine.mark_deleted(db, c)
                deleted += 1
    feats = dict(m.features or {})
    feats["comments_baselined"] = True
    m.features = feats
    return {"new_live": new_live, "deleted": deleted, "pages": pages}


def _lesson_ai_removed(db: Session, rr) -> None:
    from ..models import Lesson
    db.add(Lesson(kind="reply_removed", summary="Owner removed an AI-written public reply (reason not assumed).",
                  evidence={"reply_text": rr.text, "parent_comment": rr.parent_ig_id}, needs_review=True,
                  epistemic="observed"))
    activity.notify(db, "reply_removed", "You removed an AI reply - want to tell me why?",
                    f"\"{rr.text[:120]}\" - use Brand Voice > Lessons to add a correction.", level="action",
                    dedupe_key=f"removed:{rr.ig_comment_id}")


def _enqueue_process(db: Session, c: Comment) -> None:
    from ..jobs.core import enqueue
    enqueue(db, "comment_process", {"comment_id": c.id}, priority=9, dedupe_key=f"cproc:{c.id}")
    activity.log(db, "comment_understanding", "New public comment received", "info", source=c.via,
                 evidence={"comment_id": c.ig_comment_id})


def media_gone(e: Exception) -> bool:
    s = str(e)
    return "does not exist" in s or "could not be loaded" in s or "Unsupported get request" in s


def mark_media_gone(m: Media, why: str) -> None:
    f = dict(m.features or {})
    f["deleted_on_instagram"] = True
    f["deleted_reason"] = why[:200]
    m.features = f
    m.next_comments_at = utcnow() + timedelta(days=3650)
    m.next_metrics_at = utcnow() + timedelta(days=3650)


def detect_comment_changes(db: Session, acct: IGAccount, client: GraphClient, pages: int = 1) -> dict[int, int]:
    """One cheap call: comments_count of the latest posts. A post whose count went up has a new comment or a new
    reply in a thread - check it now instead of waiting for its polling tier (owner: "likes and replies take
    very long"; live: replies inside threads on older posts were seen 3-5 hours late)."""
    changed: dict[int, int] = {}
    n = 0
    for items, cursor in client.paginate(f"{acct.ig_user_id}/media", fields="id,comments_count", limit=100):
        n += 1
        for d in items:
            cc = d.get("comments_count")
            if not isinstance(cc, int):
                continue
            m = db.query(Media).filter_by(ig_media_id=str(d.get("id"))).first()
            if m is None or (m.features or {}).get("deleted_on_instagram"):
                continue
            # own baseline (not comments_count, which the 10-minute post sync also updates)
            seen_cc = (m.features or {}).get("cc_seen")
            if seen_cc is None:
                m.features = {**(m.features or {}), "cc_seen": cc}
            elif cc > seen_cc:
                changed[m.id] = cc   # stored only after the post was synced, so a failure is retried next minute
            elif cc < seen_cc:
                m.features = {**(m.features or {}), "cc_seen": cc}  # comments deleted
        if cursor is None or n >= pages:
            break
    return changed


def comments_sweep(db: Session, media_id: int | None = None, limit: int = 15) -> dict:
    acct = active_account(db)
    if not acct:
        return {"skipped": "not connected"}
    client = client_for(db, acct)
    now = utcnow()
    q = db.query(Media).filter(Media.account_id == acct.id, Media.is_story.is_(False))
    changed: dict[int, int] = {}
    if media_id:
        targets = q.filter(Media.id == media_id).all()
    else:
        try:
            # every ~10 min look further back (300 posts), otherwise the latest 100
            deep = now.minute % 10 == 0
            changed = detect_comment_changes(db, acct, client, pages=3 if deep else 1)
        except GraphError as e:
            if e.kind == "token":
                raise
            changed = {}
        due = q.filter((Media.next_comments_at.is_(None)) | (Media.next_comments_at <= now)) \
            .order_by(Media.next_comments_at.asc().nullsfirst()).limit(limit).all()
        first = q.filter(Media.id.in_(list(changed))).all() if changed else []
        targets = first + [m for m in due if m.id not in changed]
    tot = {"media": 0, "new_live": 0, "deleted": 0, "posts_gone": 0, "changed_posts": len(changed)}
    targets = [m for m in targets if not (m.features or {}).get("deleted_on_instagram")]
    for m in targets:
        try:
            # a post flagged by its comment count is read deeper, so a new reply in an old thread is found
            r = sync_comments_for(db, m, client, max_pages=20 if m.id in changed else 4)
            if m.id in changed:
                m.features = {**(m.features or {}), "cc_seen": changed[m.id]}
        except GraphError as e:
            if media_gone(e):
                # the post was deleted (or archived) on Instagram: stop polling it instead of failing the whole
                # comment check every minute (live bug: one deleted reel blocked all comments)
                mark_media_gone(m, str(e))
                tot["posts_gone"] += 1
                db.commit()
                continue
            mark_token_failure(db, acct, e)
            if e.kind in ("permission",):
                set_cap(db, "comments_read", "requires_permission", f"probe: {e}")
                break
            raise
        if r["new_live"]:
            mom = dict(m.momentum or {})
            mom["last_comment_burst"] = utcnow().isoformat()
            m.momentum = mom
        schedule_media(m, comments_only=True)
        tot["media"] += 1
        db.commit()  # one post at a time: never hold the write lock across many API calls
        tot["new_live"] += r["new_live"]
        tot["deleted"] += r["deleted"]
    return tot


# --------------------------------------------------------------------------- insights
def _metrics_for(m: Media) -> list[str]:
    if m.is_story:
        return M.STORY_METRICS
    if m.media_product_type == "REELS":
        return M.REEL_METRICS
    return M.FEED_METRICS


def capture_media_metrics(db: Session, m: Media, client: GraphClient) -> dict:
    wanted = list(_metrics_for(m))
    key = f"metrics.unsupported.{m.media_product_type or 'FEED'}"
    unsupported = set(settings.get(db, key, []) or [])
    req = [x for x in wanted if x not in unsupported]
    got: dict[str, float | None] = {}
    errors: dict[str, str] = {}

    def _store(resp):
        for row in resp.get("data", []):
            name = row.get("name")
            vals = row.get("values") or []
            val = vals[0].get("value") if vals else (row.get("total_value") or {}).get("value")
            if isinstance(val, dict):
                val = sum(v for v in val.values() if isinstance(v, (int, float)))
            got[name] = float(val) if isinstance(val, (int, float)) else None

    try:
        _store(client.media_insights(m.ig_media_id, req))
    except GraphError as e:
        if e.kind == "token":
            raise
        if media_gone(e):
            mark_media_gone(m, str(e))
            return {"gone": True}
        # Probe one by one to learn which metrics this media type supports.
        for metric in req:
            try:
                _store(client.media_insights(m.ig_media_id, [metric]))
            except GraphError as e2:
                if e2.kind == "token":
                    raise
                if media_gone(e2):  # the post itself is gone/inaccessible - says nothing about the metric
                    mark_media_gone(m, str(e2))
                    return {"gone": True}
                errors[metric] = str(e2)[:200]
                if e2.kind == "unsupported" and m.media_product_type and metric not in M.CORE_METRICS:
                    unsupported.add(metric)
        settings.set_(db, key, sorted(unsupported))
    if m.media_product_type == "REELS":
        for metric in M.REEL_OPTIONAL:  # error if not crossposted -> recorded unavailable, never zero
            try:
                _store(client.media_insights(m.ig_media_id, [metric]))
            except GraphError as e:
                if e.kind == "token":
                    raise
                errors[metric] = str(e)[:200]
    age = age_hours(m)
    cp = M.checkpoint_for_age(age)
    for metric in wanted + (M.REEL_OPTIONAL if m.media_product_type == "REELS" else []):
        if metric in got:
            db.add(MetricSnapshot(account_id=m.account_id, media_id=m.id, metric=metric, value=got[metric],
                                  available=got[metric] is not None, age_hours=age, checkpoint=cp))
        else:
            prior_na = db.query(MetricSnapshot.id).filter_by(media_id=m.id, metric=metric, available=False).first()
            if not prior_na:
                db.add(MetricSnapshot(account_id=m.account_id, media_id=m.id, metric=metric, value=None,
                                      available=False, age_hours=age, checkpoint=cp,
                                      error=errors.get(metric, "not supported for this media type")))
    schedule_media(m)
    if got:
        set_cap(db, "insights", "authorized", "media insights returned data")
    return {"captured": len(got), "unavailable": len(errors), "checkpoint": cp}


def metrics_sweep(db: Session, limit: int = 30) -> dict:
    acct = active_account(db)
    if not acct:
        return {"skipped": "not connected"}
    client = client_for(db, acct)
    now = utcnow()
    # newest posts first: their early checkpoints matter most and must not wait behind a backlog of old posts
    targets = (db.query(Media).filter(Media.account_id == acct.id,
                                      (Media.next_metrics_at.is_(None)) | (Media.next_metrics_at <= now))
               .order_by(Media.timestamp.desc().nullslast()).limit(limit).all())
    n = 0
    for m in targets:
        if m.is_story and age_hours(m) > 48:
            m.next_metrics_at = now + timedelta(days=3650)  # stories expire; stop polling
            continue
        try:
            capture_media_metrics(db, m, client)
            n += 1
            db.commit()
        except GraphError as e:
            mark_token_failure(db, acct, e)
            if e.kind == "permission":
                set_cap(db, "insights", "requires_permission", f"probe: {e}")
                break
            raise
    return {"media_measured": n}


def account_snapshot(db: Session, client: GraphClient | None = None) -> dict:
    acct = active_account(db)
    if not acct:
        return {"skipped": "not connected"}
    client = client or client_for(db, acct)
    prof = client.me(acct.ig_user_id)
    acct.followers_count = prof.get("followers_count")
    acct.media_count = prof.get("media_count")
    db.add(MetricSnapshot(account_id=acct.id, metric="followers_count", value=prof.get("followers_count"),
                          available=prof.get("followers_count") is not None, period="snapshot"))
    out = {"followers": prof.get("followers_count")}
    db.commit()  # many insight calls follow; don't hold the write lock across them
    # Account insights. Without since/until Meta returns only a 2-day window, so:
    #  * day-by-day series (period=day values) are requested for the last 30 days, and
    #  * period totals (metric_type=total_value) are requested for exact windows (1, 7, 14, 30 days) and stored
    #    as period="range_<N>d". Those are Instagram's own totals (unique metrics are not double counted).
    import time as _time
    now_ts = int(_time.time())
    # legacy rows: total_value metrics used to be stored as period="day" holding a 2-day total
    total_metrics = [m for m, meta in M.ACCOUNT_METRICS.items() if meta.get("metric_type") == "total_value"]
    db.query(MetricSnapshot).filter(MetricSnapshot.account_id == acct.id, MetricSnapshot.media_id.is_(None),
                                    MetricSnapshot.metric.in_(total_metrics), MetricSnapshot.period == "day") \
        .delete(synchronize_session=False)
    for metric, meta in M.ACCOUNT_METRICS.items():
        if metric == "followers_count" or meta.get("metric_type") == "total_value":
            continue
        try:
            resp = client.user_insights(acct.ig_user_id, [metric], period="day", since=now_ts - 29 * 86400, until=now_ts)
            for row in resp.get("data", []):
                for v in row.get("values") or []:
                    end = parse_ts(v.get("end_time"))
                    if not end:
                        continue
                    old = db.query(MetricSnapshot).filter_by(account_id=acct.id, metric=metric, end_time=end,
                                                             media_id=None, period="day").first()
                    if old:
                        old.value, old.captured_at = v.get("value"), utcnow()  # recent days get revised by Meta
                    else:
                        db.add(MetricSnapshot(account_id=acct.id, metric=metric, value=v.get("value"),
                                              available=True, period="day", end_time=end))
            out[metric] = "ok"
        except GraphError as e:
            if e.kind == "token":
                mark_token_failure(db, acct, e)
                raise
            out[metric] = f"unavailable: {e.kind}"
    today = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    for days in M.RANGE_TOTAL_DAYS:
        db.commit()
        for metric in M.RANGE_TOTAL_METRICS:
            meta = M.ACCOUNT_METRICS[metric]
            extra = {"breakdown": "follow_type"} if metric == "follows_and_unfollows" else {}
            try:
                resp = client.user_insights(acct.ig_user_id, [metric], period="day", metric_type="total_value",
                                            since=now_ts - days * 86400 + 60, until=now_ts, **extra)
            except GraphError as e:
                if e.kind == "token":
                    mark_token_failure(db, acct, e)
                    raise
                out[f"{metric}_{days}d"] = f"unavailable: {e.kind}"
                continue
            for row in resp.get("data", []):
                tv = row.get("total_value")
                if tv is None:
                    continue
                period = f"range_{days}d"
                db.query(MetricSnapshot).filter_by(account_id=acct.id, metric=metric, media_id=None, period=period,
                                                   end_time=today).delete(synchronize_session=False)
                value = tv.get("value")
                if value is None and tv.get("breakdowns"):
                    # with breakdown=follow_type Meta can send only the parts; the total is their sum
                    parts = [r.get("value") for b in tv["breakdowns"] for r in (b.get("results") or [])]
                    value = sum(v for v in parts if isinstance(v, (int, float))) if parts else None
                db.add(MetricSnapshot(account_id=acct.id, metric=metric, value=value,
                                      breakdown=tv.get("breakdowns"), available=value is not None,
                                      period=period, end_time=today))
            out.setdefault(metric, "ok")
    # yesterday (Bahrain day, exact) and 90 days (sum of three exact 30-day windows, counts only)
    def total(metric: str, since: int, until: int):
        extra = {"breakdown": "follow_type"} if metric == "follows_and_unfollows" else {}
        resp = client.user_insights(acct.ig_user_id, [metric], period="day", metric_type="total_value",
                                    since=since, until=until, **extra)
        for row in resp.get("data", []):
            tv = row.get("total_value") or {}
            v = tv.get("value")
            if v is None and tv.get("breakdowns"):
                parts = [r.get("value") for b in tv["breakdowns"] for r in (b.get("results") or [])]
                v = sum(x for x in parts if isinstance(x, (int, float))) if parts else None
            return v
        return None

    def store(metric: str, period: str, value):
        db.query(MetricSnapshot).filter_by(account_id=acct.id, metric=metric, media_id=None, period=period,
                                           end_time=today).delete(synchronize_session=False)
        db.add(MetricSnapshot(account_id=acct.id, metric=metric, value=value, available=value is not None,
                              period=period, end_time=today))

    bh_midnight = int(((utcnow() + timedelta(hours=3)).replace(hour=0, minute=0, second=0, microsecond=0)
                       - timedelta(hours=3)).replace(tzinfo=timezone.utc).timestamp())
    db.commit()
    for metric in M.RANGE_TOTAL_METRICS:
        try:
            store(metric, "range_yesterday", total(metric, bh_midnight - 86400, bh_midnight))
        except GraphError as e:
            if e.kind == "token":
                raise
            out[f"{metric}_yesterday"] = f"unavailable: {e.kind}"
    for days in M.LONG_TOTAL_DAYS:
        db.commit()
        for metric in M.ADDITIVE_TOTALS:
            parts, ok = [], True
            for k in range(days // 30):
                until = now_ts - k * 30 * 86400
                try:
                    v = total(metric, until - 30 * 86400 + 60, until)
                except GraphError as e:
                    if e.kind == "token":
                        raise
                    ok = False
                    break
                if v is None:
                    ok = False
                    break
                parts.append(v)
            store(metric, f"range_{days}d", sum(parts) if ok and parts else None)
    return out
