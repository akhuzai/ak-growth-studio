"""No repeats: the same car on the same outing is offered once, and what he rejected never comes back (23-24 Dec 2026)."""
import json

import numpy as np

from akgs.studio import album, alike, daily, recut

from .test_studio_album import cloud  # noqa: F401


def _look(seed, maker="nissan", colour="silver or grey", place="public road", light="sunset or dusk", day="2025-11-21", see=True):
    pic = np.random.default_rng(seed).integers(0, 255, alike.W * alike.H * 3).tolist()
    return {"v": alike.V, "day": day, "pic": pic, "see": {"maker": maker, "colour": colour, "place": place, "light": light} if see else None}


def test_what_counts_as_a_repeat():
    a = _look(1)
    assert alike.repeats(a, _look(2))                                                # same car, same day, another clip
    assert alike.repeats(a, _look(2, place="race circuit", light="daylight"))        # still the same outing
    assert alike.repeats(a, _look(2, day="2025-03-01"))                              # another day, same car, place and light
    assert not alike.repeats(a, _look(2, day="2025-03-01", place="race circuit", light="night"))
    assert not alike.repeats(a, _look(2, maker="porsche")) and not alike.repeats(a, _look(2, colour="red"))
    assert alike.repeats(a, _look(1, maker="toyota")) and not alike.repeats(a, _look(1, colour="red"))
    assert not alike.repeats(a, _look(2, maker="unknown"))                           # not enough known, and the pictures differ
    assert alike.repeats(_look(1, see=False), a) and not alike.repeats(_look(2, see=False), a)


def test_a_repeat_is_refused_before_its_original_is_downloaded(db, cfg, cloud, monkeypatch):  # noqa: F811
    _m, c = cloud
    album.look_through(db)
    monkeypatch.setattr(alike, "_describe", lambda _db, _f: _look(0)["see"])
    recut.save({"id": "aaaaaaaaaaaaaaa1", "series": "daily", "status": "discarded", "album_id": "POSTED-1", "media_id": None, "file": "/gone.mp4", "created_at": "2026-01-01", "title": "x", "sources": []})
    c.calls.clear()
    r = daily.run(db, width=108, height=192)
    assert r["made"] == 0 and not any("/big/" in x for x in c.calls)
    assert "same car" in album.load()["items"]["FRESH-2"]["refused"]
    assert daily.run(db, width=108, height=192)["made"] == 0


def test_when_the_model_has_to_wait_nothing_is_offered_and_nothing_is_lost(db, cfg, cloud, monkeypatch):  # noqa: F811
    album.look_through(db)

    def wait(*_):
        raise alike.Wait("battery")
    keep = alike._describe
    monkeypatch.setattr(alike, "_describe", wait)
    r = daily.run(db, width=108, height=192)
    assert r["made"] == 0 and "battery" in r["note"] and not album.load()["items"]["FRESH-2"].get("refused")
    monkeypatch.setattr(alike, "_describe", keep)
    assert daily.run(db, width=108, height=192)["made"] == 1


def test_a_waiting_repeat_is_taken_away(db, cfg, cloud, monkeypatch):  # noqa: F811
    album.look_through(db)
    assert daily.run(db, width=108, height=192)["made"] == 1
    s = daily.waiting()[0]
    recut.save({"id": "aaaaaaaaaaaaaaa2", "series": "daily", "status": "ready", "approved_at": "2026-01-01", "album_id": "OLD-9", "media_id": None, "file": "/gone.mp4", "created_at": "2026-01-01", "title": "x", "sources": []})
    for key in ("album:FRESH-2", "album:OLD-9"):                 # the test picture is one flat colour, which proves nothing
        alike._file(key).write_text(json.dumps(_look(1)))
    daily.run(db, width=108, height=192)
    assert recut.load(s["id"])["status"] == "discarded" and recut.load("aaaaaaaaaaaaaaa2")["status"] == "ready"
