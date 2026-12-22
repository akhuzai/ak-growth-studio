"""Same footage is recognised by its sound, approved edits go up one by one, nothing moves without his approval."""
from datetime import timedelta

import numpy as np

from akgs import settings
from akgs.crosspost import core as xp
from akgs.crosspost import youtube
from akgs.models import Job, utcnow
from akgs.studio import dupes, factory, recut

from .conftest import login
from .test_studio_rescue import _reel, _video


def _curve(seed, n):
    r = np.random.default_rng(seed)
    return np.convolve(r.normal(0, 4, n + 8), np.ones(5) / 5, "same")[4:n + 4] - 14


def test_shared_take_is_found_with_a_shift_and_another_level_and_other_reels_are_not():
    take = _curve(1, 200)
    a = np.r_[_curve(2, 20), take]
    b = np.r_[take[10:150] - 3.0, _curve(3, 30)]
    assert 33 <= dupes.shared_seconds(a.tolist(), b.tolist()) <= 36
    assert abs(dupes.shared_seconds(b, a) - dupes.shared_seconds(a, b)) <= 1
    assert all(dupes.shared_seconds(_curve(i, 200), _curve(i + 50, 180)) == 0 for i in range(10, 40))
    assert dupes.shared_seconds(np.full(200, -12.0), np.full(200, -12.0)) == 0       # flat: proves nothing
    assert dupes.shared_seconds(take[:40], take[:40]) == 0                           # under 12 s


def _with_curve(m, c):
    m.features = {**(m.features or {}), "sound_curve": {"db": [round(float(x), 1) for x in c]}}


def test_groups_and_the_youtube_guard(db, cfg, tmp_path):
    take = _curve(1, 160)
    up = _reel(db, 1, 900)
    same = _reel(db, 2, 500, yt={"status": None})
    other = _reel(db, 3, 400, yt={"status": None})
    for m, c in ((up, take), (same, take[8:] - 2), (other, _curve(9, 160))):
        _with_curve(m, c)
    db.commit()
    assert dupes.index_missing(db) == 3 and dupes.index_missing(db) == 0
    g = dupes.clusters([up, same, other])
    assert g[same.id] == g[up.id] != g[other.id]
    hit = dupes.on_youtube(db, same, tmp_path / "x.mp4")
    assert hit["media_id"] == up.id and hit["url"].endswith("yt1")
    assert dupes.on_youtube(db, other, tmp_path / "x.mp4") is None


def _ready(rid, **kw):
    f = recut.recuts_dir() / f"{rid}.mp4"
    f.write_bytes(b"x")
    return recut.save({"id": rid, "series": "rescue", "file": str(f), "title": f"T {rid[:2]}", "description": "x #Shorts",
                       "status": "ready", "qc": {"passed": True, "reasons": []}, "created_at": utcnow().isoformat(), **kw})


def test_only_approved_edits_go_up_one_at_a_time_with_room(client, db, monkeypatch):
    login(client)
    monkeypatch.setattr(youtube, "connected", lambda *_: True)
    settings.set_(db, "autopilot.enabled", True)
    free = [True]
    monkeypatch.setattr(xp, "upload_room", lambda *a, **k: free[0])
    a, b, c = ("a" * 16, "b" * 16, "c" * 16)
    for r in (a, b, c):
        _ready(r)
    db.commit()
    assert factory.tick(db) == {"line": 0}                                      # nothing approved: nothing moves
    assert client.post(f"/api/studio/recuts/{b}/approve").json()["approved_at"]
    client.post(f"/api/studio/recuts/{a}/approve")
    db.expire_all()
    free[0] = False
    assert "waiting" in factory.tick(db)
    free[0] = True
    assert factory.tick(db)["sent"] == b                                        # first approved, first out
    assert factory.tick(db)["waiting"] == "one is going up now"
    assert [j.payload for j in db.query(Job).filter(Job.kind == "studio_publish")] == [{"recut_id": b, "owner": True}]
    db.commit()
    d = client.get("/api/studio/desk").json()
    assert [x["id"] for x in d["waiting"]] == [c] and [x["id"] for x in d["line"]] == [b, a] and d["line"][0]["goes_up_at"]
    assert client.post(f"/api/studio/recuts/{a}/unapprove").json()["approved_at"] is None
    settings.set_(db, "autopilot.enabled", False)
    assert "OFF" in factory.tick(db)["waiting"]


def test_three_failures_give_it_back(db, cfg, monkeypatch):
    monkeypatch.setattr(youtube, "connected", lambda *_: True)
    settings.set_(db, "autopilot.enabled", True)
    monkeypatch.setattr(xp, "upload_room", lambda *a, **k: True)
    _ready("d" * 16, approved_at="2026-12-22T09:00:00", tries=3, error="quota")
    assert factory.tick(db) == {"line": 0}
    assert factory.waiting()[0]["error"] == "quota"


def test_forecast_keeps_the_gap_and_the_hours(db, cfg):
    now = utcnow().replace(hour=15, minute=0)                                    # 18:00 in Bahrain
    t = [__import__("datetime").datetime.fromisoformat(x) for x in factory.times(db, 3, now)]
    assert t[0] == now.replace(second=t[0].second, microsecond=0) or t[0] - now < timedelta(minutes=1)
    assert t[1].date() > t[0].date() and (t[1].hour + 3) % 24 == 7
    assert t[2] - t[1] >= timedelta(minutes=xp.YT_GAP_MIN)


def test_a_used_moment_never_comes_back(db, cfg, tmp_path):
    from akgs.studio import service
    v = _video(tmp_path / "g.mp4")
    ms = [_reel(db, i, 100 * i, path=v) for i in (1, 2, 3)]
    db.commit()
    service.analyze_batch(db, 5)
    before = factory.fresh(db)
    assert before
    recut.save({"id": "e" * 16, "series": "launches", "status": "discarded", "created_at": "2026-12-01T10:00:00", "title": "x",
                "sources": [{"key": f"media:{m.id}", "media_id": m.id, "in": 5.7, "out": 9.0} for m in ms]})
    assert not [c for c in factory.fresh(db) if abs(c["peak"] - 6) < 3]
