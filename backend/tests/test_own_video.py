"""His own long videos: only a whole file goes up, once, as it is. YouTube is MOCKED."""
import json
import os
import time

import httpx
import pytest

from akgs.crosspost import own
from akgs.models import Job

from .conftest import make_video
from .test_crosspost import Net, _yt_connected


@pytest.fixture()
def box(db, tmp_path, monkeypatch):
    d = tmp_path / "YouTube"
    d.mkdir()
    monkeypatch.setattr(own, "folder", lambda: d)
    f = make_video(d / "VID_1.mp4", seconds=4)
    os.utime(f, (time.time() - 300,) * 2)
    _yt_connected(db)
    db.commit()
    return f


def _net(fail=None):
    sent = {}

    def start(r):
        sent["meta"] = json.loads(r.content)
        return httpx.Response(200, headers={"location": "https://upload.example/s1"})

    def put(r):
        sent["body"] = r.read()
        return fail or httpx.Response(200, json={"id": "abc123"})
    n = Net({("POST", r"upload/youtube/v3/videos"): start, ("PUT", r"upload\.example"): put, ("POST", r"thumbnails"): lambda r: httpx.Response(200, json={})})
    return n, sent


def test_the_whole_file_once(db, box):
    data, size = box.read_bytes(), box.stat().st_size
    box.with_suffix(".jpg").write_bytes(b"jpg")
    own.ask(db, "VID_1.mp4", size, "GT3 RS at night", "Filmed at BIC", ["porsche"])
    assert db.query(Job).filter(Job.kind == "crosspost_own").count() == 1
    with pytest.raises(ValueError, match="already queued"):
        own.ask(db, "VID_1.mp4", size, "x", "", [])
    n, sent = _net()
    r = own.upload(db, "VID_1.mp4", transport=n.transport())
    assert r["url"].endswith("watch?v=abc123") and sent["body"] == data and sent["meta"]["snippet"]["title"] == "GT3 RS at night"
    assert own.rows(db)["VID_1.mp4"]["state"] == "published" and not box.exists() and any("thumbnails" in str(c.url) for c in n.calls)
    assert "skipped" in own.upload(db, "VID_1.mp4", transport=n.transport())


def test_an_unfinished_file_is_refused(db, box):
    size = box.stat().st_size
    with pytest.raises(ValueError, match="bytes"):
        own.ask(db, "VID_1.mp4", size + 5, "x", "", [])
    os.utime(box)
    with pytest.raises(ValueError, match="a moment ago"):
        own.ask(db, "VID_1.mp4", size, "x", "", [])
    half = box.with_name("half.mp4")
    half.write_bytes(box.read_bytes()[: size // 2])
    os.utime(half, (time.time() - 300,) * 2)
    with pytest.raises(ValueError, match="cut short"):
        own.ask(db, "half.mp4", half.stat().st_size, "x", "", [])
    for bad in ("../VID_1.mp4", "none.mp4", "a.txt"):
        with pytest.raises(ValueError):
            own.ask(db, bad, 1, "x", "", [])
    assert own.rows(db) == {}


def test_a_refusal_and_a_break(db, box):
    size = box.stat().st_size
    own.ask(db, "VID_1.mp4", size, "x", "", [])
    n, _ = _net(httpx.Response(403, json={"error": {"message": "quota", "errors": [{"reason": "quotaExceeded"}]}}))
    with pytest.raises(Exception):  # noqa: B017
        own.upload(db, "VID_1.mp4", transport=n.transport())
    assert own.rows(db)["VID_1.mp4"]["state"] in ("failed", "unsure") and box.exists()
    n, _ = _net()
    own.ask(db, "VID_1.mp4", size, "x", "", [], again=True)
    assert own.upload(db, "VID_1.mp4", transport=n.transport())["published"] == "abc123"


def test_long_videos_take_no_place_and_his_own_press_goes_up(db, tmp_path):
    from akgs.crosspost import core as xp

    from .test_crosspost import _reel, _switch_on
    _switch_on(db, tiktok_on=False)
    _yt_connected(db)
    for i in range(xp.YT_DAY_HARD):
        xp.note_upload(db, f"v{i}")
    assert not xp.upload_room(db, old=False)
    own._save(db, "a.mp4", state="published", id="v0")
    assert xp.upload_room(db, old=False)                                   # one of them was a long video
    xp.note_upload(db, "short")
    m = _reel(db, tmp_path, ig="m-press")
    db.commit()
    with pytest.raises(xp.Gate):
        xp.upload(db, m.id, "youtube")
    n, sent = _net()
    try:
        xp.upload(db, m.id, "youtube", force=True, transport=n.transport())
    except xp.Gate:
        pytest.fail("he pressed Post himself")
    except Exception:  # noqa: BLE001 - the rest of the upload is tested in test_crosspost
        pass
