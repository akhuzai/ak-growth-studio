"""Long-video factory v2 (crosspost/compile.py): themes from his own data, landscape render through the real FFmpeg
(tiny sizes), labels, chapters, QC, thumbnail, schedule. All network MOCKED (YouTube upload + thumbnails.set)."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from akgs import settings
from akgs.crosspost import cars
from akgs.crosspost import compile as xc
from akgs.crosspost import core as xp
from akgs.crosspost import youtube
from akgs.jobs import handlers  # noqa: F401  (registers the job handlers)
from akgs.models import Job, MetricSnapshot, Notification, utcnow

from .conftest import login, make_video
from .test_crosspost import Net, _reel, _switch_on, _yt_connected


def _views(db, m, n):
    db.add(MetricSnapshot(media_id=m.id, metric="views", value=float(n), available=True))
    db.flush()


PORSCHE = [  # (caption, views, likes) - his real caption style (ig_top_reels.tsv)
    ("GT2 RS, A beast with a fiery soul🔥\n#PorscheGT2rs #GT2rs #Bahrain", 2942851, 290850),
    ("GT3 RS, Flat 6 Symphony 🔊🔥\nCamera: @insta360 #insta360x6\n#PorscheGT3rs #Bahrain", 1232991, 178683),
    ("How is the GT3 Sound? 😍\n#porsche #porschegt", 1127891, 113534),
    ("I could listen to this all day, GT3RS 😍\n#gt3rs #porsche911", 660678, 113042),
    ("DRS Ready for the track GT3RS 😍\n#PorscheGT3RS", 476280, 76211),
    ("911 GT day at the track 🔊", None, 50),            # no hashtags: in the theme, but no car name to show
]


def _porsche(db, tmp_path, files=False):
    out = []
    for i, (cap, views, likes) in enumerate(PORSCHE):
        m = _reel(db, tmp_path, ig=f"m-p{i}", hours=24 * (i + 2), caption=cap, duration=20.0)
        m.like_count = likes
        if views is not None:
            _views(db, m, views)
        if files:
            m.local_cache_path = str(make_video(tmp_path / f"p{i}.mp4", seconds=6, size="180x320", tone=i != 5))
            m.features = {}
        out.append(m)
    return out


# --------------------------------------------------------------------------- themes from his data
def test_themes_labels_ranking_order_and_exclusions(db, tmp_path):
    p = _porsche(db, tmp_path)
    fer = _reel(db, tmp_path, ig="m-f1", hours=30, caption="Will the driver save it?\n#FerrariPista #488Pista")
    fer2 = _reel(db, tmp_path, ig="m-f2", hours=31, caption="Ferrari 488 Challenge in its natural🔥\n#488Challenge #Bahrain")
    gone = _reel(db, tmp_path, ig="m-gone", hours=30, caption="GT3 RS 🔥 #GT3RS")
    gone.features = {**gone.features, "deleted_on_instagram": True}
    music = _reel(db, tmp_path, ig="m-mus", hours=30, caption="GT3 RS 🔥 #GT3RS", music=True)
    trial = _reel(db, tmp_path, ig="m-tri", hours=30, caption="GT3 RS 🔥 #GT3RS", trial=True)
    story = _reel(db, tmp_path, ig="m-sto", hours=30, caption="GT3 RS 🔥 #GT3RS", story=True)
    kid = _reel(db, tmp_path, ig="m-kid", hours=30, caption="Kids love the GT3 RS 🔥 #GT3RS")
    for m in (gone, music, trial, story, kid):
        _views(db, m, 9_000_000)
    db.commit()
    cat = {c.m.id: c for c in xc.catalog(db)}
    assert cat[p[0].id].label == "Porsche GT2 RS" and cat[p[3].id].label == "Porsche 911 GT3 RS"
    assert cat[p[2].id].label == "Porsche GT" and cat[p[5].id].label is None      # never guessed
    assert cat[fer.id].label == "Ferrari 488 Pista" and cat[fer2.id].label == "Ferrari 488 Challenge"
    assert not {gone.id, music.id, trial.id, story.id} & set(cat)                   # never in a long video
    assert kid.id in cat                                         # child hold off (owner's rule): not excluded
    settings.set_(db, xp.K_CHILD_HOLD, True)
    assert kid.id not in {c.m.id for c in xc.catalog(db)}
    pl = xc.plan(db, "porsche_gt", min_seconds=60, target=300)
    ids = [c.m.id for c in pl.clips]
    assert set(ids) == {m.id for m in p}                                            # Ferrari is not Porsche
    # views first (no views = after those with views), then: hook = 2nd best, build up, best last
    assert ids == [p[1].id, p[5].id, p[4].id, p[3].id, p[2].id, p[0].id]
    assert pl.enough and pl.estimate == 120.0 and pl.unknown == 0
    assert {c.m.id for c in xc.plan(db, "ferrari", min_seconds=10).clips} == {fer.id, fer2.id}
    flames = {c.m.id for c in xc.plan(db, "flames", min_seconds=10).clips}
    assert p[0].id in flames                                       # "fiery" in his caption
    title, words = xc.make_title(pl)
    assert title == "Porsche GT2 RS & GT3 RS Sound Compilation | Bahrain" and words == "GT2 RS SOUNDS"
    # a clip in another long video in the last 60 days is not used again - except in best-of-year
    settings.set_(db, xc.K_COMPILES, [{"run": "x", "status": "published", "at": utcnow().isoformat(),
                                       "clip_media_ids": [p[0].id, p[1].id]}])
    again = {c.m.id for c in xc.plan(db, "porsche_gt", min_seconds=10).clips}
    assert p[0].id not in again and p[1].id not in again
    best = xc.plan(db, f"year:{(p[0].timestamp + xc.BH).year}", min_seconds=10)
    assert p[0].id in {c.m.id for c in best.clips}


def test_resolve_and_rotation_starts_with_his_proven_content(db):
    now = datetime(2026, 12, 22, 15, 0)
    assert xc.resolve("best_of_last_year", now) == "year:2025"
    assert xc.resolve("best_of_month", now) == "month:2026-11"
    assert xc.resolve(None, now, 30) == "recent:30"
    assert xc.ROTATION[:5] == ["porsche_gt", "ferrari", "lamborghini", "gtr", "flames"]
    assert xc.valid_key("month:2026-11") and not xc.valid_key("month:2026-13") and not xc.valid_key("dm")
    assert cars.car_from_tags(["Corvette", "C7"]) == (None, "Corvette C7")
    assert cars.car_from_tags(["LamborghiniLife", "RevueltoPower"]) == ("Lamborghini", "Revuelto")
    assert cars.car_from_tags(["Lamborghini", "GT3RS"]) == ("Lamborghini", "")       # never mixes brands
    assert cars.car_from_tags(["DragRacing", "Bahrain"]) is None


# --------------------------------------------------------------------------- the real render
def test_long_video_landscape_labels_chapters_upload_thumbnail_refused(db, tmp_path, monkeypatch):
    monkeypatch.setattr(xc, "THREADS", 1)
    _switch_on(db, tiktok_on=False)
    _yt_connected(db)
    p = _porsche(db, tmp_path, files=True)
    other = _reel(db, tmp_path, ig="m-f9", hours=40, caption="Ferrari F80 🔥 #FerrariF80")
    _views(db, other, 5_000_000)
    db.commit()
    seen = {"thumb": []}

    def init(req):
        seen["meta"] = json.loads(req.content)
        seen["q"] = parse_qs(urlparse(str(req.url)).query)
        return httpx.Response(200, headers={"location": "https://upload.example/long"})

    def thumb(req):
        seen["thumb"].append(req)
        return httpx.Response(403, json={"error": {"message": "The authenticated user doesn't have permissions to upload "
                                                              "and set custom video thumbnails.",
                                                   "errors": [{"reason": "forbidden"}]}})

    net = Net({("POST", r"upload/youtube/v3/videos"): init,
               ("PUT", r"upload\.example/long"): lambda r: httpx.Response(200, json={"id": "LONG1"}),
               ("POST", r"upload/youtube/v3/thumbnails/set"): thumb})
    rec = xc.make(db, "porsche_gt", width=320, height=180, target=60, min_seconds=20, transport=net.transport())
    assert rec["status"] == "published" and rec["url"] == "https://youtu.be/LONG1", rec
    assert rec["clip_media_ids"] == [p[1].id, p[5].id, p[4].id, p[3].id, p[2].id, p[0].id]
    assert rec["theme"] == "porsche_gt" and rec["qc"]["ok"] and rec["seconds"] == 36.0
    # thumbnail refused (channel not verified): the video stays, the reason is kept
    assert rec["thumbnail"]["status"] == "refused" and "custom video thumbnails" in rec["thumbnail"]["reason"]
    t = seen["thumb"][0]
    assert t.headers["content-type"] == "image/jpeg" and parse_qs(urlparse(str(t.url)).query)["videoId"] == ["LONG1"]
    from PIL import Image
    import io
    img = Image.open(io.BytesIO(t.content))
    assert img.size == (1280, 720) and img.format == "JPEG" and len(t.content) < 2_000_000
    # landscape, exact length, audio stereo 48 kHz
    from akgs.media import probe as P
    pr = P.summarize_probe(P.ffprobe(Path(rec["file"])))
    assert (pr["width"], pr["height"]) == (320, 180) and abs(pr["duration"] - 36.0) < 0.1
    assert pr["has_audio"] and pr["audio_channels"] == 2 and int(pr["sample_rate"]) == 48000 and pr["fps"] == 30
    assert len(rec["render"]["labels"]) == 5                       # the clip with no car name gets no label
    # text: specific title from his words, chapters from his captions, Insta360 only because he says it
    sn = seen["meta"]["snippet"]
    assert sn["title"] == "Porsche GT2 RS & GT3 RS Sound Compilation | Bahrain" and sn["categoryId"] == "2"
    desc = sn["description"]
    assert desc.startswith("My top 6 Porsche GT2 RS & GT3 RS clips from Instagram in one video.")
    assert "00:00 GT3 RS, Flat 6 Symphony 🔊🔥\n00:12 DRS Ready for the track GT3RS 😍\n00:24 How is the GT3 Sound? 😍" in desc
    assert "Filmed on Insta360" in desc and "@" not in desc.split("Instagram Reels")[0]
    assert all(m.permalink in desc for m in p) and other.permalink not in desc
    assert desc.rstrip().endswith("#Bahrain #PorscheGT3rs #PorscheGT2rs")
    assert seen["q"]["notifySubscribers"] == ["true"]
    assert settings.get(db, xc.K_COMPILES)[0]["video_id"] == "LONG1"
    assert db.query(Notification).filter(Notification.kind == "crosspost_compilation").count() == 1
    # the same run again never uploads twice
    n = len(net.calls)
    assert xc.make(db, "porsche_gt", run=rec["run"], transport=net.transport())["already"] == "published"
    assert len(net.calls) == n


def test_label_png_is_small_transparent_and_text_is_his(tmp_path):
    from PIL import Image
    f = xc.label_png("Porsche GT3 RS", tmp_path / "l.png", 1080)
    im = Image.open(f)
    assert im.mode == "RGBA" and im.getpixel((0, 0))[3] == 0 and im.height < 1080 * 0.08 and im.width < 1920 * 0.3


# --------------------------------------------------------------------------- QC
def test_qc_refuses_and_nothing_is_uploaded(db, tmp_path, monkeypatch):
    _switch_on(db, tiktok_on=False)
    _yt_connected(db)
    p = _porsche(db, tmp_path)
    db.commit()
    monkeypatch.setattr(xc, "_probe", lambda path: {"duration": 20.0, "width": 1080, "height": 1920, "has_audio": True}
                        if "long_" not in Path(path).name else {"duration": 50.0, "width": 1280, "height": 720, "has_audio": False})
    monkeypatch.setattr(xc, "render", lambda clips, out, work, w, h: (Path(out).write_bytes(b"x"), {"file": str(out)})[1])
    monkeypatch.setattr(xc, "thumbnail", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no frame")))
    net = Net({})
    res = xc.make(db, "porsche_gt", target=200, min_seconds=60, transport=net.transport())
    assert "qc_failed" in res and not net.calls                    # nothing went to YouTube
    probs = " | ".join(res["qc_failed"])
    assert "not the planned" in probs and "frame size 1280x720" in probs and "no audio" in probs
    rec = settings.get(db, xc.K_COMPILES)[0]
    assert rec["status"] == "qc_failed" and rec["thumbnail"]["status"] == "not_made"
    assert db.query(Notification).filter(Notification.kind == "crosspost_compilation_qc").count() == 1
    # the checks themselves: '@', a car name his clips never mention, bad chapters, a clip under 3 s
    pl = xc.plan(db, "porsche_gt", min_seconds=10)
    bad = xc.qc(pl, {"title": "@akhuzai Ferrari Sound Compilation", "chapters": [{"start": 0, "seconds": 5, "name": "x"}]},
                None, width=320, height=180)
    text = " | ".join(bad["problems"])
    assert "'@' in the title" in text and "car name not from his captions/hashtags/facts: Ferrari" in text
    assert "fewer than 3 chapters" in text and "missing" in text
    assert p and not bad["ok"]


def test_interrupted_upload_is_found_not_reuploaded_and_skips_are_recorded(db, tmp_path, monkeypatch):
    _switch_on(db, tiktok_on=False)
    _yt_connected(db)
    # nothing to use yet: the rotation is tried (4 themes), recorded as skipped and moved on
    res = xc.make(db, None, transport=Net({}).transport())
    assert "skipped" in res and [t["theme"] for t in res["tried"]] == ["porsche_gt", "ferrari", "lamborghini", "gtr"]
    assert settings.get(db, xc.K_STATE)["next"] == 4 and settings.get(db, xc.K_COMPILES)[0]["status"] == "skipped"
    # a scheduled run that waited more than a day (app off) is dropped, not posted at a random hour
    late = xc.make(db, "ferrari", auto=True, run="slot:2026-12-01T15:00", slot="2026-12-01T15:00",
                   now=datetime(2026, 12, 3, 9, 0))
    assert "skipped" in late and "passed" in late["skipped"]
    p = _porsche(db, tmp_path)
    db.commit()
    renders = []
    monkeypatch.setattr(xc, "render", lambda clips, out, work, w, h: (renders.append(1), Path(out).write_bytes(b"v"),
                                                                       {"file": str(out)})[2])
    monkeypatch.setattr(xc, "thumbnail", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no frame")))
    monkeypatch.setattr(xc, "_probe", lambda path: {"duration": 120.0 if "long_" in Path(path).name else 20.0,
                                                    "width": 320 if "long_" in Path(path).name else 1080,
                                                    "height": 180 if "long_" in Path(path).name else 1920, "has_audio": True})
    net = Net({("POST", r"upload/youtube/v3/videos"): lambda r: httpx.Response(503)})
    with pytest.raises(xp.PublishError):
        xc.make(db, "porsche_gt", run="owner:1", width=320, height=180, target=300, min_seconds=60, transport=net.transport())
    rec = settings.get(db, xc.K_COMPILES)[0]
    assert rec["status"] == "retrying" and rec["qc"]["ok"] and len(renders) == 1
    title = rec["title"]
    found = Net({("GET", r"youtube/v3/playlistItems"): lambda r: httpx.Response(200, json={"items": [
        {"snippet": {"title": title, "resourceId": {"videoId": "VFOUND"}}}]})})
    done = xc.make(db, "porsche_gt", run="owner:1", width=320, height=180, target=300, min_seconds=60,
                   transport=found.transport())
    assert done["status"] == "published" and done["video_id"] == "VFOUND" and len(renders) == 1   # file reused
    assert not any("upload/youtube/v3/videos" in str(c.url) for c in found.calls)                # never uploaded twice
    assert p


def test_youtube_thumbnail_set_ok(db, tmp_path):
    _yt_connected(db)
    f = tmp_path / "t.jpg"
    f.write_bytes(b"\xff\xd8jpeg")
    net = Net({("POST", r"thumbnails/set\?videoId=V1"): lambda r: httpx.Response(200, json={"items": []})})
    assert youtube.set_thumbnail(db, "V1", f, transport=net.transport()) == {"status": "set"}


# --------------------------------------------------------------------------- schedule
def test_schedule_tick_bahrain_days_once_per_slot(db, tmp_path):
    _switch_on(db, tiktok_on=False)
    _yt_connected(db)
    db.commit()
    tue = datetime(2026, 12, 22, 15, 5)                # Tuesday 18:05 Bahrain
    assert xc.schedule_tick(db, tue - timedelta(minutes=10))["next_slot"] == "2026-12-22T15:00"   # 17:55: not yet
    assert xc.schedule_tick(db, datetime(2026, 12, 21, 15, 5)).get("queued") is None             # Monday
    out = xc.schedule_tick(db, tue)
    assert out["queued"] == "2026-12-22T15:00" and out["theme"] == "porsche_gt"
    j = db.query(Job).filter(Job.kind == "crosspost_compile").one()
    assert j.payload == {"theme": "porsche_gt", "run": "slot:2026-12-22T15:00", "auto": True, "slot": "2026-12-22T15:00"}
    assert j.dedupe_key == "xpost_long:2026-12-22T15:00" and j.agent == "crossposter"
    assert xc.schedule_tick(db, tue + timedelta(minutes=10)) == {"done": "2026-12-22T15:00"}     # once per slot
    assert db.query(Job).filter(Job.kind == "crosspost_compile").count() == 1
    # the Bahrain day decides, not the UTC day: Wednesday 01:00 Bahrain = Tuesday 22:00 UTC
    xc.save_schedule(db, {"days": ["wed"], "hour_bh": 1})
    assert xc.schedule_tick(db, datetime(2026, 12, 22, 22, 5))["queued"] == "2026-12-22T22:00"
    # switched off (Autopilot off): nothing queued and the slot is not used up; on again inside the slot: queued
    xc.save_schedule(db, {"days": ["fri"], "hour_bh": 18})
    fri = datetime(2026, 12, 25, 15, 30)
    settings.set_(db, "autopilot.enabled", False)
    assert "waiting" in xc.schedule_tick(db, fri)
    settings.set_(db, "autopilot.enabled", True)
    assert xc.schedule_tick(db, fri)["queued"] == "2026-12-25T15:00"
    assert xc.schedule_tick(db, fri + timedelta(hours=7)).get("queued") is None                  # slot passed
    # the scan calls it (one line in core.scan)
    assert "long_video" in xp.scan(db)


def test_scheduled_job_needs_autopilot_owner_press_does_not(db, monkeypatch):
    from akgs.jobs.core import enqueue, run_job
    _switch_on(db, tiktok_on=False)
    _yt_connected(db)
    settings.set_(db, "autopilot.enabled", False)
    calls = []
    monkeypatch.setattr(xc, "make", lambda db_, theme=None, **kw: calls.append((theme, kw)) or {"ok": True})
    a = enqueue(db, "crosspost_compile", {"theme": "ferrari", "run": "slot:x", "auto": True, "slot": "2026-12-22T15:00"},
                dedupe_key="t1")
    o = enqueue(db, "crosspost_compile", {"theme": "lamborghini", "days": 400, "run": "owner:y"}, dedupe_key="t2")
    db.commit()
    assert run_job(a.id) == "blocked" and not calls                # emergency stop holds the schedule
    assert run_job(o.id) == "done" and calls[0][0] == "lamborghini" and calls[0][1]["days"] == 400


# --------------------------------------------------------------------------- API
def test_api_long_overview_settings_and_compilation(client):
    from akgs.db import SessionLocal
    login(client)
    r = client.get("/api/crosspost/youtube/long")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["schedule"] == {"days": ["tue", "fri"], "hour_bh": 18, "enabled": True}
    assert d["rotation"][0]["key"] == "porsche_gt" and d["history"] == [] and d["next_slot"]["at_bh"].endswith("T18:00")
    assert {"theme", "clips", "estimated_seconds", "enough", "title_preview"} <= set(d["next"])
    assert d["active"] is False and d["why_not"]
    assert client.post("/api/crosspost/youtube/long/settings", json={"days": ["tue", "sat"], "hour_bh": 20}).json()[
        "schedule"] == {"days": ["tue", "sat"], "hour_bh": 20, "enabled": True}
    assert client.post("/api/crosspost/youtube/long/settings", json={"hour_bh": 25}).status_code == 400
    assert client.post("/api/crosspost/youtube/long/settings", json={"days": ["someday"]}).status_code == 400
    assert client.post("/api/crosspost/youtube/long/settings", json={"dm": True}).status_code == 400
    assert client.post("/api/crosspost/youtube/compilation", json={"theme": "ferrari"}).status_code == 400  # not connected
    s = SessionLocal()
    _yt_connected(s)
    s.commit()
    s.close()
    assert client.post("/api/crosspost/youtube/compilation", json={"theme": "nope"}).status_code == 400
    r = client.post("/api/crosspost/youtube/compilation", json={"theme": "ferrari", "days": 365})
    assert r.status_code == 200 and r.json()["queued"] and r.json()["theme"] == "ferrari"
    assert client.post("/api/crosspost/youtube/compilation", json={}).json() == {"queued": False, "already_queued": True}
    assert client.get("/api/crosspost/youtube/long", params={"theme": "best_of_month"}).json()["next"]["theme"].startswith("month:")


def test_theme_with_no_known_length_is_judged_by_other_reels(db, tmp_path):
    _porsche(db, tmp_path)
    now = utcnow()
    cat = xc.catalog(db)
    for c in cat:
        c.seconds = None
    p = xc.plan(db, "porsche_gt", now=now, cat=cat)
    assert p.clips and p.estimate is None and not p.enough            # nothing known anywhere: no guess
    other = xc.Clip(**{**cat[0].__dict__, "blob": "nothing", "seconds": 30.0})
    p = xc.plan(db, "porsche_gt", now=now, cat=cat + [other])
    assert p.estimate == round(30.0 * len(p.clips), 1)
