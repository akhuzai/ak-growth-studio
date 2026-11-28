"""Data-accuracy regressions found while checking the live @akhuzai account against Instagram (MOCKED Meta API)."""
from akgs.ig import sync
from akgs.ig.account import client_for
from akgs.intel import perf
from akgs.models import Comment, Media, MetricSnapshot

from .conftest import login


def _commit(db):
    db.commit()
    db.expire_all()


def _import_history(db, meta, n=3, **kw):
    meta.add_media(n, **kw)
    for _ in range(5):
        if sync.historical_sync(db, max_pages=4).get("done"):
            break
    _commit(db)
    return db.query(Media).order_by(Media.timestamp.desc()).all()


def test_comments_written_after_connecting_are_live_on_the_first_scan(db, connected, meta):
    """Owner: likes/replies never happened. On the first scan of an imported post every comment was treated as
    history, including ones written after Instagram was connected (connected 1 day ago in the fixture)."""
    m = _import_history(db, meta, n=1, age_h=24 * 5)[0]
    meta.add_comment(m.ig_media_id, "ما شاء الله تصوير جميل", age_min=60 * 24 * 3)  # before connecting
    meta.add_comment(m.ig_media_id, "Amazing shot bro", age_min=10)               # after connecting
    sync.sync_comments_for(db, m, client_for(db))
    _commit(db)
    old = db.query(Comment).filter_by(text="ما شاء الله تصوير جميل").one()
    new = db.query(Comment).filter_by(text="Amazing shot bro").one()
    assert (old.origin, old.process_state) == ("historical", "learning_only")
    assert (new.origin, new.process_state) == ("live", "new")
    # history still gets a cheap local label (no AI call) so Audience is not all "unknown"
    assert old.language == "ar" and old.classifier == "heuristic"


def test_history_without_labels_is_labelled_locally(db, connected, meta):
    m = _import_history(db, meta, n=1)[0]
    db.add(Comment(ig_comment_id="legacy1", media_id=m.id, text="Nice car 🔥", origin="historical",
                   process_state="learning_only"))
    _commit(db)
    from akgs.comments.engine import label_unlabelled_history
    assert label_unlabelled_history(db) == 1
    _commit(db)
    c = db.query(Comment).filter_by(ig_comment_id="legacy1").one()
    assert c.language == "en" and c.classifier == "heuristic"


def test_trial_reels_are_told_apart_from_regular_reels(db, connected, meta, client):
    """Meta's API has no 'is trial' field. Possible trials = reels not shared to the profile feed; the owner confirms."""
    meta.add_media(3, age_h=24 * 3)
    meta.media[0]["is_shared_to_feed"] = False   # newest: Reels tab only (how a Trial Reel looks)
    meta.media[1]["is_shared_to_feed"] = True
    meta.media[2]["is_shared_to_feed"] = True
    for _ in range(5):
        if sync.historical_sync(db, max_pages=4).get("done"):
            break
    _commit(db)
    login(client)
    kinds = {x["ig_media_id"]: x["reel_kind"] for x in client.get("/api/media?limit=10").json()["items"]}
    trial_id = meta.media[0]["id"]
    assert kinds[trial_id] == "possible_trial" and list(kinds.values()).count("reel") == 2
    tr = client.get("/api/trial-reels").json()
    assert [c["ig_media_id"] for c in tr["candidates"]] == [trial_id] and tr["items"] == []
    assert "does not say" in tr["how_detected"]

    mid = db.query(Media).filter_by(ig_media_id=trial_id).one().id
    assert client.post(f"/api/media/{mid}/trial", json={"is_trial": True}).json()["is_trial"] is True
    _commit(db)
    assert [x["ig_media_id"] for x in client.get("/api/trial-reels").json()["items"]] == [trial_id]
    assert trial_id not in [x["ig_media_id"] for x in client.get("/api/media?kind=reels").json()["items"]]
    assert [x["ig_media_id"] for x in client.get("/api/media?kind=trials").json()["items"]] == [trial_id]
    # trials reach non-followers first, so they stay out of the regular-post baselines
    assert trial_id not in [m.ig_media_id for m in perf.reels(db)]
    assert trial_id in [m.ig_media_id for m in perf.reels(db, include_trials=True)]
    # a later sync does not undo the owner's choice; marking "not a trial" removes the hint too
    sync.incremental_sync(db)
    _commit(db)
    assert db.get(Media, mid).is_trial is True
    client.post(f"/api/media/{mid}/trial", json={"is_trial": False})
    _commit(db)
    assert client.get("/api/trial-reels").json()["candidates"] == []


def test_views_at_equal_age_never_uses_a_younger_snapshot(db, connected, meta):
    """Analytics showed a 33-hour-old reel's views as its '48h' value."""
    m = _import_history(db, meta, n=1, age_h=33)[0]
    db.add(MetricSnapshot(account_id=connected.id, media_id=m.id, metric="views", value=2422, age_hours=33.0))
    _commit(db)
    assert perf.performance_index(db, m) == (None, None)
    db.add(MetricSnapshot(account_id=connected.id, media_id=m.id, metric="views", value=3000, age_hours=47.0))
    _commit(db)
    v, age = perf.performance_index(db, m)
    assert age == 48 and 2422 < v <= 3000


def test_media_metrics_carry_units_for_display(db, connected, meta, client):
    m = _import_history(db, meta, n=1)[0]
    for name, val in (("ig_reels_avg_watch_time", 10749), ("reels_skip_rate", 38.6)):
        db.add(MetricSnapshot(account_id=connected.id, media_id=m.id, metric=name, value=val, age_hours=40.0))
    _commit(db)
    login(client)
    mx = client.get(f"/api/media/{m.id}").json()["metrics"]
    assert mx["ig_reels_avg_watch_time"]["unit"] == "ms" and mx["reels_skip_rate"]["unit"] == "pct"


def test_imported_history_is_analysed_from_30_day_old_posts(db, connected, meta):
    """Owner: 'the rest did not show'. Posting times and Content DNA said 'insufficient data' because an imported
    history has no equal-age snapshots. Posts at least 30 days old are compared on lifetime views instead
    (never mixed with equal-age values)."""
    from akgs.intel import growth
    posts = _import_history(db, meta, n=12, age_h=24 * 45)
    for i, m in enumerate(posts):
        for name, val in (("views", 10_000 + 1000 * i), ("shares", 50 + i), ("saved", 20 + i), ("reach", 8000 + 900 * i)):
            db.add(MetricSnapshot(account_id=connected.id, media_id=m.id, metric=name, value=val, age_hours=24 * 45.0))
    _commit(db)
    cmp, basis = perf.comparable(db, perf.reels(db))
    assert basis == "mature_30d" and len(cmp) == 12
    pt = growth.posting_times(db)
    assert pt["posts_used"] == 12 and "30 days" in pt["basis"]
    dna = growth.content_dna(db)
    assert dna["posts_with_metrics"] == 12 and dna["basis"] == "mature_30d"
    # a 10-day-old post is not "mature": it is not compared on lifetime views
    young = _import_history(db, meta, n=1, age_h=24 * 10)[0]
    db.add(MetricSnapshot(account_id=connected.id, media_id=young.id, metric="views", value=99, age_hours=240.0))
    _commit(db)
    assert young.id not in perf.comparable(db, perf.reels(db))[0]


def test_reels_not_in_the_profile_feed_stay_out_of_baselines(db, connected, meta):
    meta.add_media(2, age_h=24 * 40)
    meta.media[0]["is_shared_to_feed"] = False
    for _ in range(5):
        if sync.historical_sync(db, max_pages=4).get("done"):
            break
    _commit(db)
    ids = {m.ig_media_id for m in perf.reels(db)}
    assert meta.media[0]["id"] not in ids and meta.media[1]["id"] in ids


def test_daily_media_refresh_updates_old_posts_counts(db, connected, meta):
    """Likes/comments of older posts were frozen at import time."""
    posts = _import_history(db, meta, n=3, age_h=24 * 60)
    for d in meta.media:
        d["like_count"], d["comments_count"] = 999, 7
    r = sync.media_refresh(db)
    _commit(db)
    assert r["refreshed"] == 3 and r["pass_complete"] is True
    assert {(m.like_count, m.comments_count) for m in db.query(Media)} == {(999, 7)}
    assert sync.media_refresh(db)["skipped"].startswith("refreshed")
    assert len(posts) == 3


def test_newest_uncounted_days_are_not_shown_as_zero(db, connected, meta, client):
    from datetime import timedelta as td

    from akgs.models import utcnow
    now = utcnow()
    for hours_ago, v in ((50, 500), (26, 400), (2, 0)):  # Meta returns 0 for the day it has not counted yet
        db.add(MetricSnapshot(account_id=connected.id, metric="follower_count", value=v, period="day",
                              end_time=now - td(hours=hours_ago)))
    _commit(db)
    login(client)
    fc = client.get("/api/analytics?range=7d").json()["daily"]["follower_count"]
    assert [p["v"] for p in fc["series"]] == [500, 400] and fc["total_in_range"] == 900
    assert fc["pending_days"] == 1 and "48 hours" in fc["note"]
