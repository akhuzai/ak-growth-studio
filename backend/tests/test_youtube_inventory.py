"""2.0.47 YouTube channel inventory, duplicate protection and analytics. All network MOCKED (httpx.MockTransport)."""
from __future__ import annotations

import json
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx

from akgs import settings
from akgs.crosspost import analytics, inventory
from akgs.crosspost import core as xp
from akgs.crosspost import youtube
from akgs.jobs import handlers  # noqa: F401  (registers the job handlers)
from akgs.models import Job, MetricSnapshot, utcnow

from .conftest import login
from .test_crosspost import Net, _reel, _switch_on, _yt_connected


def _q(req) -> dict:
    return {k: v[0] for k, v in parse_qs(urlparse(str(req.url)).query).items()}


def _item(vid, title, dur, *, desc="", views=10, likes=1, pub="2026-12-20T10:00:00Z", w=None, h=None, privacy="public"):
    it = {"id": vid, "snippet": {"title": title, "description": desc, "publishedAt": pub,
                                 "thumbnails": {"high": {"url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"}}},
          "contentDetails": {"duration": dur}, "statistics": {"viewCount": str(views), "commentCount": "0"},
          "status": {"privacyStatus": privacy}}
    if likes is not None:
        it["statistics"]["likeCount"] = str(likes)
    if w:
        it["fileDetails"] = {"videoStreams": [{"widthPixels": w, "heightPixels": h}]}
    return it


def _api(items: list[dict], page_size: int = 2, file_details_ok: bool = True) -> Net:
    def channels(req):
        return httpx.Response(200, json={"items": [{"id": "UC1", "snippet": {"title": "AKHUZAI"},
                                                    "contentDetails": {"relatedPlaylists": {"uploads": "UU1"}}}]})

    def pl_items(req):
        q = _q(req)
        start = int(q.get("pageToken") or 0)
        chunk = items[start:start + page_size]
        body = {"items": [{"contentDetails": {"videoId": it["id"]}} for it in chunk]}
        if start + page_size < len(items):
            body["nextPageToken"] = str(start + page_size)
        return httpx.Response(200, json=body)

    def videos(req):
        q = _q(req)
        if "fileDetails" in q["part"] and not file_details_ok:
            return httpx.Response(403, json={"error": {"message": "forbidden", "errors": [{"reason": "forbidden"}]}})
        want = q["id"].split(",")
        out = []
        for it in items:
            if it["id"] in want:
                it = dict(it)
                if "fileDetails" not in q["part"]:
                    it.pop("fileDetails", None)
                out.append(it)
        return httpx.Response(200, json={"items": out})

    return Net({("GET", r"youtube/v3/channels"): channels, ("GET", r"youtube/v3/playlistItems"): pl_items,
                ("GET", r"youtube/v3/videos\?"): videos})


ITEMS = [
    _item("v1", "16 July 2025", "PT15S", views=46059, w=1080, h=1920, pub="2025-07-16T15:00:00Z"),
    _item("v2", "VID 20261218 171529 00 038", "PT21M33S", views=110, likes=None, w=1920, h=1080, pub="2026-12-18T20:00:00Z"),
    _item("v3", "Too close | GT3 RS", "PT30S", desc="Too close\n\nInstagram: https://www.instagram.com/reel/DfMZmI8M3Rw/",
          views=0),
]


# --------------------------------------------------------------------------- reading the channel
def test_refresh_pages_parses_and_stores(db):
    _yt_connected(db)
    net = _api(ITEMS)
    r = inventory.refresh(db, net.transport())
    assert r["videos"] == 3 and r["pages"] == 2 and r["file_details"] is True
    data = inventory.load(db)
    v = {x["id"]: x for x in data["videos"]}
    assert v["v1"]["is_short"] is True and v["v1"]["title_kind"] == "date" and v["v1"]["no_description"]
    assert v["v1"]["title_date"] == "2025-07-16" and v["v1"]["views"] == 46059 and v["v1"]["width"] == 1080
    assert v["v2"]["is_short"] is False and v["v2"]["duration_s"] == 1293 and v["v2"]["title_kind"] == "file"
    assert v["v2"]["title_date"] == "2026-12-18" and v["v2"]["title_date_source"] == "file_name"
    assert v["v2"]["likes"] is None                       # hidden likes stay unknown, never 0
    assert v["v3"]["is_short"] is True and v["v3"]["raw_title"] is False and v["v3"]["ig_shortcode"] == "DfMZmI8M3Rw"
    assert v["v3"]["width"] is None and v["v3"]["thumbs"]["high"].endswith("/v3/hqdefault.jpg")
    assert data["channel_id"] == "UC1" and data["full_at"] and data["videos"][0]["id"] == "v3"   # newest first
    assert (Path(inventory.ydir()) / "inventory.json").is_file()
    n = len(net.calls)
    assert inventory.refresh(db, net.transport())["skipped"] == "fresh" and len(net.calls) == n   # once per 20 h
    assert inventory.refresh(db, net.transport(), recent_only=True)["skipped"] == "fresh"           # 15 min
    r2 = inventory.refresh(db, net.transport(), recent_only=True, force=True)
    assert r2["pages"] == 1 and r2["read"] == 2 and r2["videos"] == 3                               # merged
    s = inventory.summary(db)
    assert s["totals"] == {"all": 3, "public": 3, "shorts": 2, "long": 1, "raw_title": 2, "no_description": 2,
                           "public_long_raw": 1}
    assert s["total_views"] == 46169 and s["top"][0]["id"] == "v1" and s["oldest"].startswith("2025-07-16")
    # fileDetails refused: the rest is still read, width/height unknown
    net2 = _api(ITEMS, file_details_ok=False)
    r3 = inventory.refresh(db, net2.transport(), force=True)
    assert r3["file_details"] is False and r3["videos"] == 3
    assert {x["id"]: x for x in inventory.load(db)["videos"]}["v1"]["width"] is None


def test_title_parsing_helpers():
    assert inventory.parse_duration("PT1H2M3S") == 3723 and inventory.parse_duration("P0D") == 0
    assert inventory.parse_duration("bad") is None
    for t, k in [("20261218 160021 036 037", "file"), ("VID_20261218_171529_00_038", "file"), ("13 May 2023", "date"),
                 ("2026-07-05", "date"), ("", "empty"), ("GTR 35 400m 297km/h", None), ("gtr35 rolling race 12-11-2026", None),
                 ("@insta360 #insta360", "tags"), ("@insta360 #insta360x5 i", "tags"),
                 ("911.2 GT3 @insta360 #insta360x5", None), ("F430 Scuderia 🔥🔥 @insta360", None)]:
        assert inventory.title_kind(t) == k, t
    assert inventory.title_date("gtr35 rolling race 12-11-2026") == (date(2026, 11, 12), "title")


# --------------------------------------------------------------------------- is this Reel already on YouTube?
def _save(videos, minutes_old=0):
    at = inventory.iso_utc(utcnow() - timedelta(minutes=minutes_old))
    inventory.save({"at": at, "full_at": at, "recent_at": at, "channel_id": "UC1", "videos": videos})


def _v(vid, title, dur, pub, *, code=None, short=True):
    kind = inventory.title_kind(title)
    d, src = inventory.title_date(title)
    return {"id": vid, "title": title, "description": "", "duration_s": dur, "published_at": pub, "is_short": short,
            "privacy": "public", "views": 5, "ig_shortcode": code, "raw_title": kind is not None, "title_kind": kind,
            "title_date": d.isoformat() if d else None, "title_date_source": src, "no_description": True,
            "url": f"https://youtube.com/shorts/{vid}", "tags": []}


def test_match_rules(db, tmp_path):
    r_link = _reel(db, tmp_path, ig="m-link", cached=False)
    r_dur = _reel(db, tmp_path, ig="m-dur", cached=False)
    r_dur.timestamp, r_dur.features = datetime(2026, 3, 1, 10), {"probe": {"duration": 12.0}}
    r_date = _reel(db, tmp_path, ig="m-date", cached=False)
    r_date.timestamp, r_date.features = datetime(2025, 7, 16, 22, 30), {"probe": {"duration": 20.0}}  # 17 Jul in Bahrain
    r_nodur = _reel(db, tmp_path, ig="m-nodur", cached=False)
    r_nodur.timestamp = datetime(2024, 4, 6, 9)
    r_text = _reel(db, tmp_path, ig="m-text", cached=False, caption="Leaving a trail of fire behind\n#GTR #Bahrain")
    r_text.timestamp = datetime(2026, 5, 1, 9)
    r_none = _reel(db, tmp_path, ig="m-none", cached=False, caption="Nothing like it\n#x")
    r_none.timestamp, r_none.features = datetime(2026, 6, 1, 9), {"probe": {"duration": 9.0}}
    db.flush()
    _save([_v("a1", "Night pull", 30, "2026-12-21T08:00:00Z", code="M-LINK"),
           _v("b1", "x", 12.6, "2026-03-02T09:00:00Z"),
           _v("b2", "y", 9.5, "2026-06-09T09:00:00Z"),                       # right length but 8 days later
           _v("c1", "17 July 2025", 20.4, "2025-09-01T09:00:00Z"),
           _v("c2", "6 April 2024", 33.0, "2024-05-01T09:00:00Z"),
           _v("d1", "Leaving a trail of fire behind 🔥🔥", 41.0, "2026-05-01T12:00:00Z"),
           _v("L1", "16 July 2025", 900.0, "2025-07-20T09:00:00Z", short=False)])
    assert inventory.match_media(db, r_link)["match_reason"] == "instagram_link"
    assert inventory.match_media(db, r_dur)["id"] == "b1" and inventory.match_media(db, r_dur)["match_reason"] == "duration_and_date"
    m = inventory.match_media(db, r_date)
    assert m["id"] == "c1" and m["match_reason"] == "date_title"
    assert inventory.match_media(db, r_nodur)["id"] == "c2"                  # length unknown, the only one that day
    assert inventory.match_media(db, r_text)["match_reason"] == "same_title"
    assert inventory.match_media(db, r_none) is None
    assert inventory.match_media(db, r_none, duration_s=9.4) is None         # b2 is outside the date window
    assert len(inventory.compute_matches(db)) == 5


def test_upload_skips_reel_already_on_youtube_even_when_owner_presses_post(db, tmp_path):
    _switch_on(db, tiktok_on=False)
    _yt_connected(db)
    m = _reel(db, tmp_path, ig="m-dup")
    other = _reel(db, tmp_path, ig="m-new2", caption="Fresh one\n#GTR")
    db.commit()
    _save([_v("old1", "Night pull", 50.0, "2026-01-01T09:00:00Z")], minutes_old=60)   # stale: re-read first
    items = [_item("yt9", "Night pull GT3 RS", "PT40S", desc="x\nInstagram: https://www.instagram.com/reel/M-DUP/")]
    net = _api(items)
    up = []
    net.routes[("POST", r"upload/youtube/v3/videos")] = lambda r: (up.append(1), httpx.Response(
        200, headers={"location": "https://upload.example/d"}))[1]
    net.routes[("PUT", r"upload\.example/d")] = lambda r: httpx.Response(200, json={"id": "vnew"})
    res = xp.upload(db, m.id, "youtube", transport=net.transport())
    assert res["existing_video_id"] == "yt9" and not up
    ps = xp.get_ps(m, "youtube")
    assert ps["status"] == "skipped" and ps["note"] == "Already on YouTube: https://youtube.com/shorts/yt9"
    assert any("playlistItems" in str(c.url) for c in net.calls)
    xp.set_ps(db, m, "youtube", status="queued")
    assert "skipped" in xp.upload(db, m.id, "youtube", force=True, transport=net.transport()) and not up
    n = sum(1 for c in net.calls if "playlistItems" in str(c.url))
    assert xp.upload(db, other.id, "youtube", transport=net.transport())["status"] == "published" and len(up) == 1
    assert sum(1 for c in net.calls if "playlistItems" in str(c.url)) == n     # list was fresh: not read again


def test_backfill_needs_channel_read_orders_by_views_and_marks_matches(db, tmp_path, monkeypatch):
    monkeypatch.setattr(xp, "upload_room", lambda *a, **k: True)
    _switch_on(db, tiktok_on=False)
    _yt_connected(db)
    settings.set_(db, xp.K_BACKFILL, 2)
    a = _reel(db, tmp_path, ig="m-a", hours=400); a.like_count = 900
    b = _reel(db, tmp_path, ig="m-b", hours=500); b.like_count = 5000
    c = _reel(db, tmp_path, ig="m-c", hours=600); c.like_count = 100
    d = _reel(db, tmp_path, ig="m-d", hours=700); d.like_count = 7000
    for mm, views in ((a, 100_000), (b, 900_000), (c, 200_000)):
        db.add(MetricSnapshot(media_id=mm.id, metric="views", value=views, available=True, age_hours=300))
    db.commit()
    assert xp.scan(db)["backfill"] == 0                          # the channel was never read: nothing goes out
    assert db.query(Job).filter(Job.kind == "youtube_inventory").count() == 1
    _save([_v("yb", "x", 99, "2026-01-01T00:00:00Z", code="M-B")])
    assert xp.scan(db)["backfill"] == 1 and xp.scan(db)["backfill"] == 1
    assert xp.get_ps(c, "youtube")["status"] == "queued" and xp.get_ps(a, "youtube")["status"] == "queued"
    assert xp.get_ps(b, "youtube")["status"] == "skipped" and xp.get_ps(b, "youtube")["existing_video_id"] == "yb"
    assert xp.get_ps(d, "youtube") == {}                         # 7,000 likes but no views: after 100k/200k views


# --------------------------------------------------------------------------- analytics
def _reports(seen):
    def rep(req):
        q = _q(req)
        seen.append(q)
        if q["dimensions"] == "day":
            return httpx.Response(200, json={"columnHeaders": [{"name": n} for n in (
                "day", "views", "estimatedMinutesWatched", "subscribersGained", "subscribersLost")],
                "rows": [["2026-12-19", 40, 60, 1, 2], ["2026-12-20", 30, 30, 0, 1]]})
        if q["metrics"] == "views":
            return httpx.Response(200, json={"columnHeaders": [{"name": "creatorContentType"}, {"name": "views"}],
                                             "rows": [["SHORTS", 2100], ["VIDEO_ON_DEMAND", 900]]})
        return httpx.Response(200, json={"columnHeaders": [{"name": "creatorContentType"}, {"name": "estimatedMinutesWatched"}],
                                         "rows": [["videoOnDemand", 6540.0], ["LIVE_STREAM", 60.0], ["SHORTS", 3000.0]]})
    return rep


def test_analytics_missing_scope_is_na(db):
    _yt_connected(db)
    r = analytics.fetch(db, Net({}).transport())
    assert r == {"available": False, "reason": "Reconnect YouTube to allow analytics", "at": None}
    y = analytics.ypp(db)
    assert y["values"]["long_form_watch_hours_365d"]["available"] is False
    assert y["values"]["long_form_watch_hours_365d"]["value"] is None and y["ads"]["eligible"] is None
    assert y["note"] == "approximate - YouTube Studio Earn page is the official number"
    assert analytics.SCOPE in youtube.SCOPES


def test_analytics_reports_cache_and_ypp_thresholds(db):
    _yt_connected(db)
    ch = dict(settings.get(db, xp.K_YT_CHANNEL))
    ch["scopes"] = list(youtube.SCOPES)
    ch["stats"] = {"subscribers": 1530, "views": 963782, "videos": 1042, "hidden_subs": False, "at": time.time()}
    settings.set_(db, xp.K_YT_CHANNEL, ch)
    recent = inventory.iso_utc(utcnow() - timedelta(days=5))
    _save([_v(f"p{i}", "x", 10, recent) for i in range(3)] + [_v("old", "x", 10, "2025-01-01T00:00:00Z")])
    seen = []
    net = Net({("GET", r"youtubeanalytics\.googleapis\.com/v2/reports"): _reports(seen)})
    r = analytics.fetch(db, net.transport(), today=date(2026, 12, 21))
    assert r["available"] and r["totals_28d"] == {"views": 70, "watch_hours": 1.5, "subscribers_net": -2, "days": 2}
    assert seen[0]["ids"] == "channel==MINE" and seen[0]["startDate"] == "2026-11-24" and seen[0]["endDate"] == "2026-12-21"
    assert seen[1]["dimensions"] == "creatorContentType" and seen[1]["startDate"] == "2026-09-23"
    assert seen[2]["startDate"] == "2025-12-22"
    n = len(net.calls)
    analytics.fetch(db, net.transport())
    assert len(net.calls) == n                                    # cached for an hour
    y = analytics.ypp(db, today=date(2027, 1, 31))
    v = y["values"]
    assert v["long_form_watch_hours_365d"]["value"] == 110.0 and v["shorts_views_90d"]["value"] == 2100
    assert v["subscribers"]["value"] == 1530 and v["public_uploads_90d"]["value"] == 3
    assert y["ads"]["rule"] == "before 2027-02-01" and y["ads"]["thresholds"]["long_form_watch_hours_365d"] == 4000
    assert y["ads"]["thresholds"]["shorts_views_90d"] == 10_000_000 and y["ads"]["eligible"] is False
    assert y["fan_funding"]["progress"]["long_form_watch_hours_365d"]["percent"] == 3.7
    assert y["fan_funding"]["eligible"] is False
    y2 = analytics.ypp(db, today=date(2027, 2, 1))
    assert y2["ads"]["rule"] == "from 2027-02-01" and y2["ads"]["thresholds"] == {
        "subscribers": 1000, "long_form_watch_hours_365d": 8000, "shorts_views_90d": 20_000_000}
    # the permission was taken away in Google: marked, numbers N/A again
    net403 = Net({("GET", r"youtubeanalytics"): lambda r: httpx.Response(403, text="Request had insufficient authentication scopes")})
    assert analytics.fetch(db, net403.transport(), force=True)["available"] is False and not analytics.can_read(db)


def test_snapshots_first_refresh_after_each_age():
    now = datetime(2026, 12, 21, 12)
    vids = [{"id": "n1", "published_at": "2026-12-20T10:00:00Z", "views": 10, "likes": 2},
            {"id": "o1", "published_at": "2025-01-01T10:00:00Z", "views": 999, "likes": None},
            {"id": "y1", "published_at": "2026-12-21T10:00:00Z", "views": 1, "likes": 0}]
    assert analytics.record_snapshots(vids, now) == 5
    s = analytics.snapshots()["videos"]
    assert s["n1"]["24h"]["available"] is True and s["n1"]["24h"]["views"] == 10 and "72h" not in s["n1"]
    assert all(s["o1"][k]["available"] is False for k in ("24h", "72h", "7d", "30d"))   # first seen late: N/A
    assert "y1" not in s
    assert analytics.record_snapshots(vids, now + timedelta(hours=1)) == 0


def test_inventory_and_analytics_routes(client):
    login(client)
    r = client.get("/api/crosspost/youtube/inventory")
    assert r.status_code == 200 and r.json()["summary"]["available"] is False and r.json()["items"] == []
    assert client.get("/api/crosspost/youtube/inventory", params={"kind": "dm"}).status_code == 400
    a = client.get("/api/crosspost/youtube/analytics").json()
    assert a["analytics"]["available"] is False and a["ypp"]["values"]["shorts_views_90d"]["value"] is None
    assert client.post("/api/crosspost/youtube/inventory/refresh", json={}).status_code == 400   # not connected
    o = client.get("/api/crosspost").json()
    assert "inventory" in o and "ypp" in o


def test_new_code_has_no_dm_paths():
    from akgs.hotpatch import DM_RE
    root = Path(xp.__file__).parent
    for name in ("inventory.py", "analytics.py", "revive.py"):
        assert not DM_RE.search((root / name).read_text()), name
    assert json.dumps(youtube.SCOPES).count("messag") == 0
