"""YouTube titles in more languages: checked by code, written only after his approval, original untouched. YouTube and AI MOCKED."""
import json

import httpx
import pytest

from akgs import settings
from akgs.agents import AGENTS
from akgs.ai import router as ai
from akgs.crosspost import core as xp
from akgs.crosspost import inventory, languages
from akgs.jobs import handlers  # noqa: F401
from akgs.jobs.core import HANDLERS, JobContext
from akgs.office import inbox
from akgs.office.models import Proposal, ensure

from .test_crosspost import Net, _yt_connected

GOOD = {"ar": "بورش GT3 RS تعزف 🔊", "es": "El Porsche GT3 RS canta 🔊", "de": "Der Porsche GT3 RS singt 🔊", "fr": "La Porsche GT3 RS chante 🔊", "ja": "Porsche GT3 RS のサウンド 🔊"}
T = "Porsche GT3 RS sings 🔊"


def test_checks():
    good = {**GOOD, "ar": "Porsche GT3 RS صوتها يعزف 🔊"}
    assert all(languages.check(k, T, v) is None for k, v in good.items())
    bad = [("ar", GOOD["ar"]), ("es", "El Porsche canta"), ("es", "El Porsche GT3 RS 2024 canta"), ("ja", "Porsche GT3 RS sings"), ("de", T), ("fr", ""), ("fr", "Porsche GT3 RS 😍"), ("fr", "Porsche GT3 RS " + "x" * 100)]
    assert all(languages.check(k, T, v) for k, v in bad)


@pytest.fixture
def yt(db, cfg, monkeypatch, fake_ai):
    ensure(db)
    _yt_connected(db)
    ch = dict(settings.get(db, xp.K_YT_CHANNEL))
    from akgs.crosspost import youtube
    ch["scopes"] = [youtube.SCOPE_EDIT]
    settings.set_(db, xp.K_YT_CHANNEL, ch)
    settings.set_(db, "publishing.mode", "approved_queue")
    settings.set_(db, "ai.pricing_overrides", {})                                # a model on his computer costs nothing
    vids = [{"id": f"v{i}", "title": T if i == 0 else f"{T} {i}", "url": f"u{i}", "views": 100 - i, "privacy": "public"} for i in range(7)] + [{"id": "p", "title": "Private one", "url": "x", "views": 999, "privacy": "private"}]
    monkeypatch.setattr(inventory, "load", lambda *_a: {"videos": vids})

    def model(req):
        title = json.loads(json.loads(req.content)["messages"][1]["content"])["title"]
        n = title[len(T):]
        t = {k: v + n for k, v in {**GOOD, "ar": "Porsche GT3 RS صوتها يعزف 🔊"}.items()}
        t["fr"] = "Porsche 911 chante"                                           # one bad language in every answer
        return httpx.Response(200, json={"message": {"content": json.dumps({"titles": t})}, "prompt_eval_count": 1, "eval_count": 1})
    ai.TRANSPORT = httpx.MockTransport(model)
    store = {v["id"]: {"id": v["id"], "snippet": {"title": v["title"], "description": "original", "tags": ["a"], "categoryId": "2"}, "localizations": {"es": {"title": "mine", "description": "d"}} if v["id"] == "v1" else {}} for v in vids}
    puts = []

    def put(req):
        b = json.loads(req.content)
        puts.append(b)
        store[b["id"]].update(snippet=b["snippet"], localizations=b["localizations"])
        return httpx.Response(200, json=store[b["id"]])
    net = Net({("GET", r"/videos"): lambda r: httpx.Response(200, json={"items": [store[r.url.params["id"]]]}), ("PUT", r"/videos"): put})
    monkeypatch.setattr(xp, "TRANSPORT", net.transport())
    db.commit()
    return type("Y", (), {"store": store, "puts": puts})


def _run(db, payload):
    r = HANDLERS["youtube_languages"](JobContext(1, "youtube_languages", AGENTS["crossposter"], payload, db))
    db.commit()
    return r


def test_prepared_shown_and_written_only_after_approval(db, yt):
    r = _run(db, {})
    assert r.get("prepared") == 1 and r["videos"] == 5 and yt.puts == [], r
    p = db.query(Proposal).one()
    assert "fr:" not in p.body and "Private" not in p.body
    assert _run(db, {})["prepared"] == 0                                            # one at a time
    assert _run(db, {"proposal": p.id}) == {"skipped": "not approved"} and yt.puts == []
    inbox.review_new(db)
    assert p.status == "pending"
    body = p.body.replace("es: El Porsche GT3 RS canta 🔊\n", "es: ¡Qué sonido, Porsche GT3 RS! 🔊\n", 1)
    assert inbox.decide(db, p.id, "approved", body=body)["status"] == "done"
    out = _run(db, {"proposal": p.id})
    assert out["written"] == 5 and not out["failed"]
    v0, v1 = yt.store["v0"], yt.store["v1"]
    assert v0["snippet"]["title"] == T and v0["snippet"]["description"] == "original" and v0["snippet"]["tags"] == ["a"]
    assert v0["localizations"]["es"]["title"] == "¡Qué sonido, Porsche GT3 RS! 🔊" and v1["localizations"]["es"]["title"] == "mine"
    n = len(yt.puts)
    _run(db, {"proposal": p.id})
    assert len(yt.puts) == n                                                         # never twice


def test_a_changed_title_is_left_alone(db, yt):
    _run(db, {})
    p = db.query(Proposal).one()
    inbox.review_new(db)
    inbox.decide(db, p.id, "approved")
    yt.store["v0"]["snippet"]["title"] = "He renamed it"
    out = _run(db, {"proposal": p.id})
    assert out["written"] == 4 and "changed" in out["failed"][0] and yt.store["v0"]["localizations"] == {}


def test_on_battery_the_work_waits_a_quarter_of_an_hour(db, yt, monkeypatch):
    from datetime import timedelta

    from akgs.jobs.core import Blocked
    from akgs.models import utcnow
    from akgs.office import brain
    from akgs.office.models import Employee

    def wait(*a, **k):
        raise ai.AIUnavailable("WAIT: on battery")
    monkeypatch.setattr(ai, "call", wait)
    monkeypatch.setattr(brain, "staff_run", wait)
    db.add(Employee(title="t", mission="m", tools=[], every_hours=24, status="active", next_run_at=utcnow()))
    db.commit()
    with pytest.raises(Blocked):
        _run(db, {})
    with pytest.raises(Blocked):
        HANDLERS["office_staff"](JobContext(1, "office_staff", next(a for a in AGENTS.values() if "office_staff" in a.job_kinds), {}, db))
    e = db.query(Employee).filter_by(title="t").one()
    assert e.next_run_at < utcnow() + timedelta(minutes=15) and "الشاحن" in e.last_result
