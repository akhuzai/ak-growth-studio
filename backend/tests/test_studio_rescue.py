"""Rescue (akgs/studio/rescue.py): new, different edits of strong Reels whose YouTube Short got almost no views.
Tiny synthetic clips, real FFmpeg, network MOCKED."""
import json
import subprocess
from datetime import timedelta
from pathlib import Path

import httpx
import numpy as np
import pytest

from akgs import settings
from akgs.crosspost import core as xp
from akgs.crosspost import inventory
from akgs.models import IGAccount, Job, Media, MetricSnapshot, utcnow
from akgs.studio import moments, qc, recut, rescue

from .conftest import login

CAPTION = "Late night pulls 🔥\nWait for the second launch @someone\nCamera: @insta360\n#GTR35 #DragRace #Bahrain"


def _video(path, *, launches=(6, 14), seconds=22, size="160x284", audio_s=None):
    """Quiet and still, with loud moving bursts: 3 s from each launch."""
    on = "+".join(f"between(t,{x},{x + 3})" for x in launches) or "0"
    v = (f"color=c=gray:s={size}:r=15:d={seconds}[bg];testsrc2=s={size}:r=15:d={seconds}[fg];"
         f"[bg][fg]overlay=enable='{on}'")
    a = f"aevalsrc='(0.01+0.6*({on}))*sin(2*PI*90*t)':s=44100:d={audio_s or seconds}"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", v, "-f", "lavfi", "-i", a, "-c:v", "libx264",
                    "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)], check=True)
    return path


def _reel(db, i, ig_views, *, path=None, caption=CAPTION, yt=None, **kw):
    acct = db.query(IGAccount).first() or IGAccount(ig_user_id="u-r", username="akhuzai", login_type="facebook",
                                                    token_secret_name="t")
    db.add(acct)
    db.flush()
    m = Media(**{**dict(ig_media_id=f"RSC{i}", account_id=acct.id, media_type="VIDEO", media_product_type="REELS",
                        caption=caption, timestamp=utcnow() - timedelta(days=60 + i * 10), shortcode=f"RSC{i}",
                        permalink=f"https://www.instagram.com/reel/RSC{i}/", audio_type="ORIGINAL_SOUND",
                        local_cache_path=str(path) if path else None), **kw})
    db.add(m)
    db.flush()
    if ig_views is not None:
        db.add(MetricSnapshot(media_id=m.id, metric="views", value=ig_views, available=True, captured_at=utcnow()))
    xp.set_ps(db, m, "youtube", **(yt or {"status": "published", "remote_id": f"yt{i}"}))
    return m


def _short(i, views, *, age_h=60, **kw):
    return {"id": f"yt{i}", "title": "Late night pulls 🔥 | GTR35", "privacy": "public", "is_short": True, "views": views,
            "duration_s": 22.0, "published_at": inventory.iso_utc(utcnow() - timedelta(hours=age_h)),
            "url": f"https://youtube.com/shorts/yt{i}", **kw}


def _inv(videos, matches=None, full_h=1):
    at = inventory.iso_utc(utcnow() - timedelta(hours=full_h))
    inventory.save({"at": inventory.iso_utc(utcnow()), "full_at": at, "recent_at": at, "videos": videos,
                    "matches": matches or {}})


def test_candidates_are_known_low_public_day_old_shorts_ranked_by_instagram_views(db, cfg):
    assert rescue.candidates(db)["items"] == [] and rescue.candidates(db)["note"]      # channel never read
    vids = []

    def add(i, ig, views, vkw=None, **kw):
        vids.append(_short(i, views, **(vkw or {})))
        return _reel(db, i, ig, **kw)

    small, big = add(1, 5_000, 12), add(2, 1_200_000, 0)
    add(3, 9e6, 50)                                             # not < 50
    add(4, 9e6, None)                                           # hidden count: unknown, not low
    add(5, 9e6, 3, {"age_h": 20})                               # younger than 24 h
    add(6, 9e6, 3, {"privacy": "private"})
    add(7, 9e6, 3, {"is_short": False})
    add(8, 9e6, 3, is_trial=True)
    add(9, 9e6, 3, audio_type="MUSIC")
    gone = add(10, 9e6, 3)
    gone.features = {**gone.features, "deleted_on_instagram": True}
    add(11, None, 3)                                            # Instagram views unknown: cannot be ranked
    _reel(db, 12, 9e6)                                          # its video is not in the inventory
    found = add(13, 70_000, 4, yt={"status": "skipped", "existing_video_id": "yt13"})
    old = add(14, 60_000, 4, yt={"status": None})
    done = add(15, 9e6, 3)
    recut.save({"id": "a" * 16, "series": "rescue", "media_id": done.id, "status": "discarded",
                "created_at": "2026-12-01T10:00:00"})
    _inv(vids, {str(old.id): {"video_id": "yt14"}})
    got = rescue.candidates(db)["items"]
    assert [c["media_id"] for c in got] == [big.id, found.id, old.id, small.id]
    assert got[0]["instagram_views"] == 1_200_000 and got[0]["youtube"]["views"] == 0
    # 60 h old now, but only 10 h old when its views were last read
    _inv(vids, full_h=50)
    assert rescue.candidates(db)["items"] == []


def _probe_streams(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration", "-of", "json", str(p)],
                       capture_output=True, text=True, check=True)
    return {s["codec_type"]: float(s["duration"]) for s in json.loads(r.stdout)["streams"]}


def _loud(p):
    y = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-ac", "1", "-ar", "8000", "-f", "f32le", "-"],
                                     capture_output=True).stdout, np.float32)
    return y


def test_a_rescue_opens_strong_and_then_shows_the_whole_race(db, cfg, tmp_path):
    src = _video(tmp_path / "r.mp4")
    before = src.read_bytes()
    m = _reel(db, 1, 1_000_000, path=src)
    _inv([_short(1, 7)])
    db.commit()
    r = rescue.run(db, width=108, height=192)
    assert r["made"] == 1, r
    side = recut.load(r["drafts"][0]["id"])
    assert side["status"] == "ready", side["qc"]["reasons"]
    assert abs(side["duration"] - 25) < 0.6 and side["media_id"] == m.id and side["original"]["video_id"] == "yt1"
    d = side["difference"]
    assert d["start_in_original_s"] >= 1 and d["original_duration_s"] - d["longest_unchanged_s"] < 0.3
    segs = side["sources"]
    assert segs[0]["role"] == "opening" and min(abs(segs[0]["in"] - x) for x in (6, 14)) < 0.6
    assert [s["role"] for s in segs] == ["opening", "whole"] and segs[1]["in"] == 0 and abs(segs[0]["out"] - segs[0]["in"] - 3) < 0.5
    assert all(s["label"] is None for s in segs)                                    # nothing written on the picture
    st = _probe_streams(side["file"])
    assert abs(st["video"] - st["audio"]) < 0.04
    y = _loud(side["file"])
    assert np.sqrt((y[1600:8000] ** 2).mean()) > 5 * np.sqrt((y[-8000:-1600] ** 2).mean())    # loud hook, and the quiet end is still there
    first = "Late night pulls 🔥 | GTR35"
    assert side["title"] == "GTR35 | Wait for the second launch" and side["title"] != first
    assert "@" not in side["description"] and "instagram.com" not in side["description"]
    assert "Camera" not in side["description"] and side["description"].endswith("#Shorts")
    assert src.read_bytes() == before                                              # his file is only read
    assert rescue.candidates(db)["items"] == [] and rescue.run(db)["made"] == 0      # once per Reel


def _entry(dur, peaks, **kw):
    return {"duration": dur, "width": 1080, "height": 1920, "has_audio": True, "cuts": [], **kw,
            "moments": [{"kind": "rev", "peak": p, "strength": s, "estimate": {"score": s}} for p, s in peaks]}


def test_plan_refuses_what_cannot_be_different():
    for e, why in ((_entry(5, [(4.5, 80)]), "5.0 s long"), (_entry(120, [(50, 80)]), "120.0 s long"), (_entry(30, []), "no strong moment"),
                   (_entry(30, [(0.5, 90)]), "already in the first seconds"), (_entry(30, [(9, 90)], width=1920, height=1080), "landscape"),
                   (_entry(30, [(9, 90)], has_audio=False), "no sound")):
        with pytest.raises(rescue.Refused, match=why):
            rescue.plan(e)


def test_plan_is_three_strong_seconds_and_then_the_complete_clip():
    for dur, peaks in ((14.5, [(4.4, 90), (10, 50)]), (30, [(0.5, 95), (12, 90), (20, 70)]), (85, [(i * 7 + 3, 50 + i) for i in range(12)])):
        hook, whole = rescue.plan(_entry(dur, peaks))["segments"]
        assert (hook["role"], whole["role"]) == ("opening", "whole") and 2 <= hook["out"] - hook["in"] <= 3.05
        assert whole["in"] == 0 and whole["out"] >= dur - 0.1 and hook["in"] >= rescue.HOOK_S + 1 and hook["out"] <= dur
    # the Reel already opened with such a teaser: the race starts at the cut, never two openings in a row
    assert rescue.plan(_entry(30, [(12, 90)], cuts=[3.0]))["segments"][1]["in"] == 3.0
    assert rescue.plan(_entry(30, [(12, 90)], cuts=[3.0, 15.0]))["segments"][1]["in"] == 0
    two = [rescue.plan(_entry(30, [(12, 90), (20, 70)], ), skip=s)["segments"][0]["in"] for s in ([], [11.7])]
    assert two[1] - two[0] >= rescue.HOOK_S
    assert rescue._off_cuts(5.0, 9.0, [5.2, 8.9]) == (5.2, pytest.approx(8.9 - 1 / 6))


def test_a_rendered_edit_that_looks_like_the_original_is_refused(tmp_path):
    src = _video(tmp_path / "s.mp4")
    pl = {"segments": [{"in": 0.0, "out": 22.0}]}
    _d, checks = rescue.difference(src, src, pl)
    assert {n for n, ok, _ in checks if not ok} == {"different_start", "different_opening"}
    pieces = {"segments": [{"in": 6.0, "out": 9.0}, {"in": 0.0, "out": 8.0}]}
    assert "race_shown_whole" in {n for n, ok, _ in rescue.difference(src, src, pieces)[1] if not ok}


def test_texts_use_only_his_words_and_refuse_when_there_are_no_others(db, cfg):
    m = _reel(db, 1, 10, caption="@friend #reels")
    with pytest.raises(rescue.Refused, match="different title"):
        rescue.texts(db, m, "Late night pulls")
    m2 = _reel(db, 2, 10, caption="Porsche GT3 RS @x #PorscheGT3RS")
    t = rescue.texts(db, m2, xp.captions(db, m2)["title"])
    assert t["title"].endswith("Sound on 🔊") and "@" not in t["title"] + t["description"]


def test_a_daily_limit_of_drafts_and_refused_reels_do_not_block_the_next(db, cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(rescue, "MAX_PER_DAY", 2)
    good = _video(tmp_path / "g.mp4")
    flat = _video(tmp_path / "f.mp4", launches=())
    ms = [_reel(db, 1, 900, path=flat)] + [_reel(db, i, 900 - i, path=good) for i in (2, 3, 4)]
    _inv([_short(i, 3) for i in (1, 2, 3, 4)])
    db.commit()
    r = rescue.run(db, width=108, height=192)
    assert r["made"] == 2 and [x["media_id"] for x in r["drafts"]] == [ms[1].id, ms[2].id]
    assert r["refused"][0]["media_id"] == ms[0].id and "no strong moment" in r["refused"][0]["reason"]
    assert rescue.run(db, width=108, height=192)["skipped"]
    c = rescue.candidates(db)
    assert [x["media_id"] for x in c["items"]] == [ms[3].id] and [x["media_id"] for x in c["refused"]] == [ms[0].id]


def test_silence_inside_a_cut_fails_qc_and_cuts_do_not_click(tmp_path):
    a = _video(tmp_path / "a.mp4", launches=(2, 8), seconds=12)
    b = _video(tmp_path / "b.mp4", launches=(2,), seconds=12, audio_s=4)       # its sound stops at 4 s
    k = {"has_audio": True, "label": None}
    out = recut.render([{**k, "path": a, "in": 2.013, "out": 4.511}, {**k, "path": a, "in": 8.007, "out": 10.4},
                        {**k, "path": b, "in": 2.0, "out": 7.0}], tmp_path / "o.mp4", width=108, height=192)
    assert qc._silences(out)
    st = _probe_streams(out)
    assert abs(st["video"] - st["audio"]) < 0.04
    y = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-ac", "1", "-ar", "48000", "-f", "f32le", "-"],
                                     capture_output=True).stdout, np.float32)
    steps = np.abs(np.diff(y))
    seam = int(75 / 30 * 48000)
    assert steps[seam - 480: seam + 480].max() < 2.5 * steps[seam - 24000: seam - 4800].max()


def _yt(db):
    import time
    from akgs.crosspost import youtube
    from akgs.security.core import secret_store
    secret_store.put(db, youtube.S_ID, "123-abc.apps.googleusercontent.com")
    secret_store.put(db, youtube.S_SECRET, "GOCSPX-secretsecret")
    secret_store.put(db, youtube.S_REFRESH, "1//refresh")
    secret_store.put(db, youtube.S_ACCESS, json.dumps({"token": "ya29.t", "exp": time.time() + 3000}))
    settings.set_(db, xp.K_YT_CHANNEL, {"id": "UC1", "title": "AKHUZAI", "uploads": "UU1"})


RID = "0123456789abcdef"


def _ready(m, **kw):
    f = recut.recuts_dir() / f"{RID}.mp4"
    f.write_bytes(b"\x00" * 3000)
    return recut.save({"id": RID, "series": "rescue", "media_id": m.id, "file": str(f), "title": "GTR35 | Second launch",
                       "description": "A new edit\n\n#Shorts", "tags": [], "status": "ready", "estimate": 60,
                       "qc": {"passed": True, "reasons": []}, "created_at": utcnow().isoformat(),
                       "original": {"video_id": "yt1"}, **kw})


def _job(db, owner):
    from akgs.jobs import handlers  # noqa: F401
    from akgs.jobs.core import enqueue, run_job
    j = enqueue(db, "studio_publish", {"recut_id": RID, "owner": owner})
    db.commit()
    st = run_job(j.id)
    db.expire_all()
    return st, db.get(Job, j.id)


@pytest.fixture
def net():
    calls = []

    def handle(req):
        calls.append(req)
        if req.method == "GET":
            return httpx.Response(200, json={"items": handle.items})
        if req.method == "POST":
            return httpx.Response(200, headers={"location": "https://upload.example/s1"})
        return httpx.Response(200, json={"id": "NEW1"})
    handle.items = []
    handle.calls = calls
    recut.TRANSPORT = httpx.MockTransport(handle)
    yield handle
    recut.TRANSPORT = None


def test_auto_publish_is_off_and_the_upload_waits_for_room(db, cfg, net, monkeypatch):
    _yt(db)
    m = _reel(db, 1, 900)
    _ready(m)
    settings.set_(db, "autopilot.enabled", True)
    db.commit()
    assert recut.auto_due(db) == []
    st, j = _job(db, False)
    assert st == "done" and j.result == {"skipped": "automatic recut publishing is off"} and not net.calls
    monkeypatch.setattr(xp, "upload_room", lambda *a, **k: 0)
    st, j = _job(db, True)
    assert st == "blocked" and not net.calls and recut.load(RID)["status"] == "ready"
    monkeypatch.setattr(xp, "upload_room", lambda *a, **k: 3)
    st, j = _job(db, True)
    assert st == "done" and recut.load(RID)["video_id"] == "NEW1"
    # the new edit is never mistaken for "the YouTube copy" of a new Reel with the same length and date
    new = _reel(db, 5, 1, timestamp=utcnow(), caption="Something else entirely", yt={"status": None})
    _inv([_short("x", 5, age_h=0, id="NEW1", duration_s=12.0)])
    assert inventory.match_media(db, new, 12.0) is None


def test_auto_publish_respects_the_daily_number_and_a_short_that_took_off(db, cfg, net):
    _yt(db)
    m = _reel(db, 1, 900)
    _ready(m)
    settings.set_(db, "autopilot.enabled", True)
    settings.set_(db, recut.K_AUTO, True)
    _inv([_short(1, 800)])
    db.commit()
    assert recut.auto_due(db) == [] and "800 views" in _job(db, False)[1].result["skipped"]
    _inv([_short(1, 8)])
    assert [s["id"] for s in recut.auto_due(db)] == [RID]
    settings.set_(db, recut.K_PER_DAY, 0)
    assert "daily number" in _job(db, False)[1].result["skipped"] and not net.calls


def test_an_interrupted_upload_is_looked_up_before_any_retry(db, cfg, net):
    _yt(db)
    m = _reel(db, 1, 900)
    at = utcnow() - timedelta(minutes=5)
    _ready(m, status="uploading", upload_started_at=at.isoformat(timespec="seconds"))
    db.commit()
    with pytest.raises(xp.PublishError) as e:                # not on the channel yet: wait, never a second copy
        recut.publish(db, RID)
    assert e.value.retry and all(r.method == "GET" for r in net.calls)
    net.items = [{"snippet": {"title": "GTR35 | Second launch", "publishedAt": inventory.iso_utc(utcnow()),
                              "resourceId": {"videoId": "UP1"}}}]
    assert recut.publish(db, RID)["video_id"] == "UP1" and all(r.method == "GET" for r in net.calls)
    assert recut.load(RID)["status"] == "published"


def test_job_api_and_flames_wording(client, db, monkeypatch):
    from akgs.agents import agent_for_kind
    from akgs.jobs import handlers  # noqa: F401
    from akgs.jobs.core import DEFAULT_SCHEDULES, enqueue, run_job
    from .conftest import login
    assert agent_for_kind("studio_rescue").key == "editor"
    assert ("studio_rescue", "studio_rescue", 6 * 3600, 2) in DEFAULT_SCHEDULES
    assert client.get("/api/studio/rescue").status_code == 401
    login(client)
    m = _reel(db, 1, 900)
    _inv([_short(1, 7)])
    db.commit()
    g = client.get("/api/studio/rescue").json()
    assert g["candidates"][0]["media_id"] == m.id and g["drafts"] == [] and g["left_today"] == 4 and g["auto_publish"] is False
    assert client.post("/api/studio/rescue/make", json={"media_id": 99999}).status_code == 400
    assert client.post("/api/studio/rescue/make", json={"media_id": m.id}).json() == {"queued": True}
    monkeypatch.setattr(rescue, "run", lambda db, media_id=None: {"made": 0, "media_id": media_id})
    j = enqueue(db, "studio_rescue", {"media_id": m.id})
    db.commit()
    assert run_job(j.id) == "done"
    clip = {"caption": "Night run", "tags": [], "label": None}
    assert "Flames" not in recut.texts("flames", None, [clip])["title"]
    assert "Flames" in recut.texts("flames", None, [{**clip, "caption": "Spitting flames"}])["title"]
    assert moments.VERSION == 2


def test_always_loud_onboard_still_has_highlights_and_absolute_events_win():
    import numpy as np
    from akgs.studio import moments
    n = 240
    rng = np.random.default_rng(1)
    db = -13 + rng.normal(0, 0.8, n)
    db[100:104] -= 5                                          # lift, then back on throttle
    db[104:112] += 2
    base = {"n": n, "dur": n * 0.25, "audio": True, "db": db, "motion": 10 + rng.normal(0, 0.5, n),
            "sharp": np.full(n, 100.0), "bright": np.full(n, 110.0), "hi": np.zeros(n), "jitter": np.zeros(n), "flame": np.zeros(n)}
    got = [m for m in moments.detect(base) if m["kind"] == "highlight"]
    assert 1 <= len(got) <= 6 and any(25.5 <= m["peak"] <= 28.5 for m in got)
    assert all(m["strength"] <= 5.9 for m in got)
    assert not [m for m in moments.detect({**base, "audio": False}) if m["kind"] == "highlight"]


def test_draft_file_is_served_only_from_the_recuts_folder(client, tmp_path):
    from akgs.studio import recut
    login(client)
    f = recut.recuts_dir() / "0123456789abcdee.mp4"
    f.write_bytes(b"video")
    recut.save({"id": "0123456789abcdee", "file": str(f), "status": "ready"})
    assert client.get("/api/studio/recuts/0123456789abcdee/file").content == b"video"
    out = tmp_path / "secret.mp4"
    out.write_bytes(b"x")
    recut.save({"id": "0123456789abcdef", "file": str(out), "status": "ready"})
    assert client.get("/api/studio/recuts/0123456789abcdef/file").status_code == 403
    assert client.get("/api/studio/recuts/0000000000000000/file").status_code == 404


def test_owner_can_save_his_reel_to_movies_without_overwriting(client, db, tmp_path, monkeypatch):
    from pathlib import Path as P
    login(client)
    f = tmp_path / "ig.mp4"
    f.write_bytes(b"reel")
    m = _reel(db, 1, 900, path=f)
    db.commit()
    (tmp_path / "Movies").mkdir()
    monkeypatch.setattr(P, "home", lambda: tmp_path)
    r = client.post(f"/api/studio/reels/{m.id}/save")
    out = tmp_path / "Movies" / "AK Reels" / f"reel_{m.id}.mp4"
    assert r.status_code == 200 and out.read_bytes() == b"reel"
    out.write_bytes(b"mine")
    assert client.post(f"/api/studio/reels/{m.id}/save").status_code == 200 and out.read_bytes() == b"mine"
    assert client.post("/api/studio/reels/99999/save").status_code == 404


def test_one_line_caption_still_gets_a_different_title(db):
    m = _reel(db, 1, 900)
    m.caption = "too close"
    t = rescue.texts(db, m, "too close | Bahrain")
    assert t["title"].startswith("too close") and "New edit" in t["title"]


def test_the_insta360_word_is_added_once_and_an_empty_sky_is_not_taken_for_it(tmp_path):
    from akgs.studio import logo
    black = tmp_path / "night.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x05050a:s=540x960:r=30:d=6", "-f", "lavfi", "-i",
                    "anoisesrc=d=6:a=0.2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(black)], check=True)
    assert not logo.on(black)
    clip = [{"path": black, "in": 0, "out": 5, "has_audio": True, "label": None}]
    assert logo.on(recut.render(clip, tmp_path / "with.mp4", width=540, height=960, mark=True))
    assert not logo.on(recut.render(clip, tmp_path / "without.mp4", width=540, height=960))


def test_an_old_promo_line_never_becomes_the_title(db, cfg):
    m = _reel(db, 1, 900, caption="Will the driver save it? Watch till the end 🤓\nGrab your 360 Camera with this code: ABC123🔥\n#ferrari488 #pista")
    tx = rescue.texts(db, m, "Will the driver save it? Watch till the end 🤓 | Ferrari 488")
    assert "code" not in (tx["title"] + tx["description"]).lower()
    for ok in ("Full send 🚀", "Code Red 🔥", "Gone in seconds", "How is the GT3 Sound? 😍"):
        assert not recut.PROMO.search(ok), ok
