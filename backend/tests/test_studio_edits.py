"""Finished edits from the project's own repo: pinned by commit + sha256, checked, never published by themselves."""
import hashlib

import httpx
import pytest

from akgs import settings
from akgs.studio import edits, recut

from .test_studio_rescue import _video

C = "a" * 40


def _add(db, data, sha=None, **kw):
    seen = []

    def h(req):
        seen.append(str(req.url))
        return httpx.Response(200, content=data)
    a = {"commit": C, "name": "x.mp4", "sha256": sha or hashlib.sha256(data).hexdigest(), "title": "R35 on fire",
         "description": "Real flames.\n\n#insta360Christmas #Shorts", "tags": ["GTR35"], **kw}
    return edits.add(db, transport=httpx.MockTransport(h), **a), seen


def test_import_is_pinned_checked_and_only_goes_up_with_his_youtube_switch(db, cfg, tmp_path):
    data = _video(tmp_path / "v.mp4").read_bytes()
    side, seen = _add(db, data)
    assert seen == [f"https://raw.githubusercontent.com/akhuzai/ak-growth-studio/{C}/x.mp4"]
    assert [r.split(":")[0] for r in side["qc"]["reasons"]] == ["resolution", "fps"] and side["status"] == "draft"   # test clip is tiny
    with pytest.raises(ValueError, match="passed QC"):
        recut.request_publish(db, side["id"], owner=True)
    recut.save({**side, "status": "ready"})
    assert recut.auto_due(db) == []                      # his switch is off
    settings.set_(db, recut.K_AUTO, True)                # 2026-12-22: "everything on YouTube by yourself"
    settings.set_(db, recut.K_PER_DAY, 5)
    assert [s["id"] for s in recut.auto_due(db)] == [side["id"]]
    again, seen = _add(db, data)
    assert again["existing"] and not seen


def test_wrong_hash_or_odd_names_are_refused(db, cfg, tmp_path):
    with pytest.raises(ValueError, match="sha256"):
        _add(db, b"other", sha="0" * 64)
    assert not list(recut.recuts_dir().iterdir())
    for bad in ({"commit": "main"}, {"name": "../x.mp4"}, {"name": "a/b.mp4"}):
        with pytest.raises(ValueError, match="bad commit"):
            _add(db, b"x", **bad)
