"""The free AI on his computer: install with checksum, model download, exam, choice, zero dollars, memory by meaning. GitHub and Ollama MOCKED."""
import hashlib
import io
import json
import subprocess
import tarfile

import httpx
import pytest

from akgs import settings
from akgs.ai import bench, local
from akgs.ai import router as ai
from akgs.models import ChatMessage, Comment, ModelUsage, utcnow
from akgs.office import brain, knowledge, memory
from akgs.office.models import Memory, ensure


sp_popen = subprocess.Popen


def _tgz():
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:gz") as t:
        i = tarfile.TarInfo("bin/ollama")
        i.size = 4
        t.addfile(i, io.BytesIO(b"fake"))
    return b.getvalue()


class Machine:
    """GitHub + an Ollama with two models: 'good' knows the answers, 'bad' does not."""
    def __init__(self):
        self.models, self.up, self.file, self.digest, self.calls = {}, False, _tgz(), None, []

    def handler(self, req):
        u, p = str(req.url), req.url.path
        if "api.github.com" in u:
            d = self.digest or "sha256:" + hashlib.sha256(self.file).hexdigest()
            return httpx.Response(200, json={"tag_name": "v9.9", "assets": [{"name": "ollama-linux-amd64.tgz", "digest": d, "size": len(self.file), "browser_download_url": "https://github.com/x.tgz"}]})
        if u.endswith("x.tgz"):
            return httpx.Response(200, content=self.file)
        if not self.up:
            raise httpx.ConnectError("off")
        b = json.loads(req.content) if req.content else {}
        self.calls.append((p, b))
        if p == "/api/version":
            return httpx.Response(200, json={"version": "9.9"})
        if p == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": n if ":" in n else n + ":latest", "size": 3e9} for n in self.models]})
        if p == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": n, "size": 4e9, "size_vram": 4e9} for n in self.models]})
        if p == "/api/pull":
            if b["model"] == "missing:1b":
                return httpx.Response(200, text=json.dumps({"error": "file does not exist"}))
            self.models[b["model"]] = 1
            return httpx.Response(200, text='{"status":"x","total":10,"completed":5}\n{"status":"success"}')
        if p == "/api/embed":
            keys = ("عادم", "كاميرا", "نيسان")
            return httpx.Response(200, json={"embeddings": [[float(k in t) + 0.01 for k in keys] for t in b["input"]]})
        good, props = b["model"].startswith("good"), (b.get("format") or {}).get("properties") or {}
        user = b["messages"][-1]["content"]
        if "answer" in props:
            i = next(a for q, _o, a in bench.READ if q in user)
            d = {"answer": "ABCD"[i if good else (i + 1) % 4]}
        elif "calls" in props:
            want = next((sorted(w)[0] for q, w in bench.TOOL_CASES if q in user), None)
            d = {"say": "أنا مساعدك، وأقدر أجهز لك شنو تبي", "calls": [{"tool": want if good else "none", "args": "{}"}] if want else [], "done": True}
        elif "facts" in props:
            d = {"facts": [{"topic": "style", "fact": "يحب صوت العادم أعلى من الموسيقى", "quote": "أحب صوت العادم أكثر"}, {"topic": "person", "fact": "يحب القهوة", "quote": "أحب القهوة وايد"}]}
        else:
            d = {"language": "ar", "dialect": "", "meaning": "", "sentiment": "positive", "intent": "compliment" if good else "spam", "humor": False, "sarcasm": False, "is_question": False,
                 "facts_needed": [], "content_request_subject": "", "risk": "low", "reply_could_cause_harm": False, "confidence": 0.9}
        return httpx.Response(200, json={"message": {"content": json.dumps(d)}, "prompt_eval_count": 100, "prompt_eval_duration": 1e9, "eval_count": 30, "eval_duration": 1e9})


@pytest.fixture
def pc(db, cfg, monkeypatch):
    m = Machine()
    t = httpx.MockTransport(m.handler)
    monkeypatch.setattr(local, "TRANSPORT", t)
    monkeypatch.setattr(ai, "TRANSPORT", t)
    monkeypatch.setattr(local, "load", lambda: {"pressure": "normal", "battery": False, "idle_s": 0})
    monkeypatch.setattr(local.shutil, "disk_usage", lambda _p: type("U", (), {"free": 2**40})())

    class P:
        def __init__(self, *_a, **_k):
            m.up = True

        def poll(self):
            return None
    local.hardware()
    monkeypatch.setattr(local.subprocess, "Popen", P)
    monkeypatch.setattr(local.time, "sleep", lambda _s: None)
    ensure(db)
    settings.set_(db, local.K_CAND, ["bad:4b", "missing:1b", "good:4b"])
    db.commit()
    return m


def _all(db):
    out = []
    for _ in range(12):
        out.append(local.tick(db))
        db.commit()
    return out


def test_it_installs_downloads_tests_and_picks_the_better_model(db, pc):
    for i in range(6):
        db.add(Comment(ig_comment_id=f"c{i}", text="تصوير جبار", classifier="anthropic:claude-haiku-5-5", intent="compliment", risk="low", from_owner=False))
    out = _all(db)
    assert out[0].get("installed") and not any("error" in o for o in out), out
    t = settings.get(db, local.K_BENCH)
    assert t["good:4b"]["score"] > 95 > 40 > t["bad:4b"]["score"] and t["good:4b"]["comments_n"] == 6 and t["good:4b"]["tok_s"] == 30
    assert settings.get(db, local.K_MODEL) == "good:4b" and "missing:1b" in settings.get(db, local.K_STATE)["skip"]
    assert ai.resolve_route(db, "chat") == ("ollama", "good:4b") and ai.resolve_route(db, "comment_reply") is None   # word replies only after his approval
    n = len(pc.calls)
    local.tick(db)
    assert all(p in ("/api/version", "/api/tags") for p, _b in pc.calls[n:])                    # later it only looks if it is alive


def test_a_wrong_checksum_is_never_installed(db, pc):
    pc.digest = "sha256:" + "0" * 64
    assert "checksum" in local.tick(db)["error"] and local._binary() is None


def test_zero_dollars_means_no_paid_call(db, pc, monkeypatch):
    settings.set_(db, "ai.providers", {"anthropic": {"enabled": True}, "ollama": {"enabled": True}})
    settings.set_(db, "ai.routing", {"chat": "anthropic:claude-opus-5-5"})
    settings.set_(db, "ai.daily_budget_usd", 0)
    monkeypatch.setattr(ai.secret_store, "has", lambda *_a: True)
    assert ai.resolve_route(db, "chat") is None
    _all(db)
    r = ai.call(db, agent="central_ai", purpose="chat", system="x", user="x", schema=brain.SCHEMA, model_override="claude-sonnet-5-5")
    assert (r.provider, r.model, r.cost) == ("ollama", "good:4b", 0.0)
    assert {u.provider for u in db.query(ModelUsage)} == {"ollama"} and sum(u.cost_usd or 0 for u in db.query(ModelUsage)) == 0


def test_background_work_gives_way(db, pc, monkeypatch):
    _all(db)
    monkeypatch.setattr(local, "load", lambda: {"pressure": "high", "battery": False, "idle_s": 5})
    kw = {"agent": "staff", "purpose": "chat", "system": "x", "user": "x", "schema": brain.SCHEMA, "cache": False}
    with pytest.raises(ai.AIUnavailable, match="memory"):
        ai.call(db, **kw)
    tok = ai.INTERACTIVE.set(True)
    try:
        assert ai.call(db, **kw).model == "good:4b"                                             # his own question always runs
    finally:
        ai.INTERACTIVE.reset(tok)


def test_memory_is_found_by_meaning_and_made_once(db, pc):
    _all(db)
    memory.seed(db)
    db.add_all([ChatMessage(role="user", text="العادم لازم يكون أوضح شي بالفيديو"), ChatMessage(role="user", text="أبي كاميرا ثانية حق الليل")])
    db.commit()
    assert knowledge.index(db)["indexed"] > 5
    n = sum(p == "/api/embed" for p, _b in pc.calls)
    assert knowledge.index(db)["indexed"] == 0 and sum(p == "/api/embed" for p, _b in pc.calls) == n
    assert all(b["options"]["num_gpu"] == 0 for p, b in pc.calls if p == "/api/embed")
    assert "العادم" in knowledge.search(db, "صوت عادم", 1, ("chat",))[0]["text"]


def test_it_learns_about_him_only_with_his_own_words_as_proof(db, pc):
    _all(db)
    for t in ("أحب صوت العادم أكثر من الموسيقى", "سو لي فيديو", "شنو صار اليوم؟"):
        db.add(ChatMessage(role="user", text=t))
    db.commit()
    assert knowledge.learn_from_talk(db) == {"learned": 1, "refused": 1}
    assert db.query(Memory).filter_by(source="chat").one().evidence["quote"] == "أحب صوت العادم أكثر"
    assert knowledge.learn_from_talk(db)["learned"] == 0


def test_only_local_model_names(client, db, pc):
    from .conftest import login
    login(client)
    assert client.post("/api/office/ai", json={"candidates": ["gpt-oss:120b-cloud"]}).status_code == 400
    assert client.post("/api/office/ai", json={"candidates": ["../../x"]}).status_code == 400
    assert client.get("/api/office/ai").json()["machine"]["cores"]
    assert utcnow()


def test_public_words_only_after_he_saw_samples(db, pc):
    from akgs.office import inbox
    from akgs.office.models import Proposal
    for i in range(6):
        db.add(Comment(ig_comment_id=f"s{i}", text=f"this launch number {i} is crazy bro", classifier="anthropic:x", intent="compliment", language="en", risk="low", from_owner=False))
    settings.set_(db, "comments.emoji_first", False)
    old = pc.handler

    def h(req):
        b = json.loads(req.content) if req.content else {}
        if "should_reply" in ((b.get("format") or {}).get("properties") or {}):
            n = len(pc.calls)
            pc.calls.append(("draft", b))
            return httpx.Response(200, json={"message": {"content": json.dumps({"should_reply": True, "reply": f"That one was wild {'ABCDEFGH'[n % 8]} bro", "uses_facts": [], "needs_owner": False, "reason": "x"})}})
        return old(req)
    local.TRANSPORT = ai.TRANSPORT = httpx.MockTransport(h)
    _all(db)
    p = db.query(Proposal).filter_by(kind="replies").one()
    assert p.body.count("←") >= 4 and ai.resolve_route(db, "comment_reply") is None
    inbox.review_new(db)
    assert inbox.decide(db, p.id, "approved")["status"] == "done" and ai.resolve_route(db, "comment_reply") == ("ollama", "good:4b")


def test_his_voice_becomes_text_on_this_computer(client, db, pc, tmp_path, monkeypatch):
    from .conftest import login, make_video
    login(client)
    monkeypatch.setattr(local.subprocess, "Popen", sp_popen)
    clip = make_video(tmp_path / "v.mov", seconds=2, size="160x120").read_bytes()              # like an iPhone recording
    assert client.post("/api/office/voice", content=clip).status_code == 503                   # no listening model yet
    pc.up, pc.models["gemma4:e4b"] = True, 1
    old = pc.handler

    def h(req):
        if req.url.path == "/v1/audio/transcriptions":
            body = req.read()
            assert b"RIFF" in body and b"gemma4:e4b" in body
            return httpx.Response(200, json={"text": " شنو صار اليوم؟ "})
        return old(req)
    monkeypatch.setattr(local, "TRANSPORT", httpx.MockTransport(h))
    assert client.post("/api/office/voice", content=clip).json() == {"text": "شنو صار اليوم؟"}
    assert client.post("/api/office/voice", content=b"x" * 2000).status_code == 503 and client.post("/api/office/voice", content=b"").status_code == 400
    assert not (local.root() / "voice.tmp").exists()


def test_one_setup_at_a_time_and_all_steps_in_one_job(db, pc):
    r = local.work(db)
    assert r["models"] >= 2 and r["tested"] == 2 and settings.get(db, local.K_MODEL) == "good:4b"
    with local._setup:
        assert local.work(db) == {"already_running": True}


def test_hired_employees_do_not_depend_on_the_comment_model(db, pc):
    """A model kept away from comments must still run the employees (22 Dec 2026: they stood still for hours)."""
    from akgs.office import tools
    _all(db)
    settings.set_(db, "ai.routing", {"comment_classification": "ollama:off"})
    tools.hire(db, "x", "Find one strong Reel and plan a series.", ["numbers"], 24, "x", {"metric": "approved", "target": 1})
    db.commit()
    r = brain.staff_tick(db)
    assert r["runs"] == 1 and not r.get("paused")
