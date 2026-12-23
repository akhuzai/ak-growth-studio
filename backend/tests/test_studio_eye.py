"""The eye: lesson, exam and use. The model is MOCKED; what is tested is that only a model that beats the numbers is ever used."""
import base64
import json
import subprocess
from datetime import timedelta

import httpx
import pytest

from akgs import settings
from akgs.ai import local
from akgs.ai import router as ai
from akgs.models import utcnow
from akgs.studio import eye, score, service

from .test_studio_rescue import _reel, _video


@pytest.fixture
def school(db, cfg, tmp_path, monkeypatch):
    v = _video(tmp_path / "v.mp4")
    codes = [*eye.LESSON, *eye.EXAM]
    monkeypatch.setattr(eye, "LESSON", {c: ((7.0, 15.0), (2.0, 11.0)) for c in eye.LESSON})
    monkeypatch.setattr(eye, "EXAM", {c: ((14, 17.5),) for c in eye.EXAM})
    ms = {c: _reel(db, i, 1000, path=v, permalink=f"https://www.instagram.com/reel/{c}/", timestamp=utcnow() - timedelta(days=200 + i)) for i, c in enumerate(codes, 1)}
    settings.set_(db, "ai.free_only", True)
    settings.set_(db, "ai.providers", {"ollama": {"enabled": True}})
    settings.set_(db, local.K_MODEL, "qwen3.5:9b")
    monkeypatch.setattr(local, "installed", lambda _db: {"qwen3.5:9b": 7, "gemma4:e4b": 9, "embeddinggemma": 1})
    monkeypatch.setattr(local, "load", lambda: {"pressure": "normal", "battery": False, "idle_s": 0})
    box = {"good": "gemma4:e4b", "asked": [], "down": False}

    def h(r):
        b = json.loads(r.content)
        if box["down"]:
            return httpx.Response(500, text="no")
        pics = b["messages"][1]["images"]
        assert len(pics) == 2 and all(base64.b64decode(p)[:2] == b"\xff\xd8" for p in pics)
        n = int(b["messages"][1]["content"].split("Picture 2 has ")[1].split()[0])
        box["asked"].append(b["model"])
        k = box["pick"] if b["model"] == box["good"] else 1
        return httpx.Response(200, json={"message": {"content": json.dumps({"shots": [{"n": i, "see": "flames" if i == k else "normal driving", "power": 9 if i == k else 2}
                                                                                    for i in range(1, n + 1)]})}})
    monkeypatch.setattr(ai, "TRANSPORT", httpx.MockTransport(h))
    raw = service.moments.for_media(db, next(iter(ms.values())), path=v)[0]
    db.commit()
    e = score.score_entry(db, raw, m=None, ctx=None)
    ts = eye.shots(e)
    box["pick"] = next(i for i, t in enumerate(ts, 1) if 13.5 <= t <= 17.8)
    db.commit()
    return v, box, ms


def _numbers(monkeypatch, right: bool):
    """The measured numbers find it or not."""
    real = score.score_entry

    def f(db, entry, **kw):
        e = real(db, entry, **kw)
        for m in e["moments"]:
            m["estimate"]["score"] = 50 if (13.5 <= m["peak"] <= 17.8) == right else 10
        return e
    monkeypatch.setattr(score, "score_entry", f)


def test_only_a_model_that_beats_the_numbers_is_used(db, school, monkeypatch):
    v, box, ms = school
    _numbers(monkeypatch, right=False)
    r = eye.exam(db)
    assert r["model"] == "gemma4:e4b" and r["numbers"] == 0 and r["hits"] == r["of"] == len(eye.EXAM) and r["all"]["qwen3.5:9b"] == 0
    n = len(box["asked"])
    assert eye.exam(db)["skipped"] == "passed" and len(box["asked"]) == n
    e = score.score_entry(db, json.loads(json.dumps(next(iter(ms.values())).features["moments"])), m=None, ctx=None)
    out = eye.look(db, "media:1", e, v)
    top = max(out["moments"], key=lambda m: m["estimate"]["score"])
    assert top["seen"]["see"] == "flames" and 13.5 <= top["peak"] <= 17.8 and set(box["asked"][n:]) <= {"gemma4:e4b"}
    k = len(box["asked"])
    again = eye.look(db, "media:1", score.score_entry(db, json.loads(json.dumps(next(iter(ms.values())).features["moments"])), m=None, ctx=None))
    assert max(again["moments"], key=lambda m: m["estimate"]["score"])["seen"]["see"] == "flames" and len(box["asked"]) == k      # remembered


def test_a_model_that_is_not_better_changes_nothing(db, school, monkeypatch):
    v, box, ms = school
    _numbers(monkeypatch, right=True)
    r = eye.exam(db)
    assert r["model"] is None and r["numbers"] == r["of"]
    e = score.score_entry(db, json.loads(json.dumps(next(iter(ms.values())).features["moments"])), m=None, ctx=None)
    before = json.dumps(e)
    assert json.dumps(eye.look(db, "media:1", e, v)) == before


def test_on_battery_the_exam_waits_and_goes_on_later(db, school, monkeypatch):
    _v, box, _ms = school
    _numbers(monkeypatch, right=False)
    monkeypatch.setattr(local, "load", lambda: {"pressure": "normal", "battery": True, "idle_s": 0})
    r = eye.exam(db)
    assert "battery" in r["waiting"] and box["asked"] == [] and not eye.state(db).get("done")
    monkeypatch.setattr(local, "load", lambda: {"pressure": "normal", "battery": False, "idle_s": 0})
    assert eye.exam(db)["model"] == "gemma4:e4b"


def test_a_paid_model_never_sees_the_videos(db, school):
    settings.set_(db, "ai.free_only", False)
    settings.set_(db, "ai.routing", {"image_analysis": "anthropic:claude"})
    assert "skipped" in eye.exam(db)
