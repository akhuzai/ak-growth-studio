"""The company around the app: memory, colleagues' review, decisions, director, tools and the central AI. AI and network MOCKED."""
import json
from datetime import timedelta

import httpx
import pytest

from akgs import policy, settings
from akgs.agents import AGENTS, KIND_TO_AGENT
from akgs.ai import router as ai
from akgs.jobs import core, handlers  # noqa: F401
from akgs.models import CalendarItem, ChatMessage, Job, PublishItem, Schedule, Sponsor, utcnow
from akgs.office import brain, director, inbox, memory, research, tools
from akgs.office.models import Decision, Employee, Memory, Mission, Proposal, Report, ensure

from .conftest import login


@pytest.fixture
def office(db):
    ensure(db)
    memory.seed(db)
    db.commit()
    return db


IDEA = "لقطة قريبة للعادم وقت السحب، من ورا وبدون كلام، لأن الجمهور يطلب صوت العادم في الكومنتات"


class Script:
    """A model that answers from a list and remembers what it was shown."""
    def __init__(self):
        self.answers, self.seen = [], []

    def handler(self, req):
        b = json.loads(req.content)
        self.seen.append(b["messages"][0]["content"] + "\n" + b["messages"][1]["content"])
        say, calls = self.answers.pop(0) if self.answers else ("خلصت", [])
        data = {"say": say, "calls": [{"tool": t, "args": json.dumps(a)} for t, a in calls], "done": not calls}
        return httpx.Response(200, json={"message": {"content": json.dumps(data)}, "prompt_eval_count": 500, "eval_count": 60})


@pytest.fixture
def model(office, fake_ai):
    s = Script()
    ai.TRANSPORT = httpx.MockTransport(s.handler)
    return s


def talk(db, text):
    a = brain.ask(db, text)
    db.commit()
    q = db.query(ChatMessage).filter_by(role="user").order_by(ChatMessage.id.desc()).first()
    r = brain.answer(db, q.id, a.id)
    db.commit()
    return db.get(ChatMessage, a.id), r


def test_every_office_job_has_an_owner_a_handler_and_a_rhythm():
    kinds = {k for k in KIND_TO_AGENT if k.startswith("office_")}
    assert kinds == {k for k in core.HANDLERS if k.startswith("office_")}
    assert kinds - {"office_chat"} == {s[1] for s in core.DEFAULT_SCHEDULES if s[1].startswith("office_")}


def test_memory_keeps_his_words_and_never_secrets(office):
    db = office
    a = memory.remember(db, "content", "يحب لقطات الليل على الحلبة", source="chat")
    assert memory.remember(db, "content", "يحب لقطات الليل على الحلبة.", source="review").id == a.id and a.source == "chat"
    assert memory.remember(db, "person", "my password is hunter22", source="owner") is None
    assert memory.remember(db, "person", "البطاقة 4111111111111111", source="owner") is None
    a.active = False
    assert memory.remember(db, "content", "يحب لقطات الليل على الحلبة", source="review") is None        # forgotten stays forgotten
    assert memory.recall(db, "")[0].topic in ("rule", "style", "person")


def test_his_decisions_change_what_comes_next(office):
    db = office
    for i in range(4):
        memory.decide(db, "video", f"p{i}", "approved", features={"brand": "porsche"})
        memory.decide(db, "video", f"n{i}", "rejected", features={"brand": "nissan"}, note="car")
    memory.decide(db, "video", "x", "rejected", features={"brand": "porsche"}, note="caption")
    memory.decide(db, "video", "e", "edited", features={"car": "Porsche GT3 RS", "brand": "porsche"}, changes={"line": {"from": "a", "to": "Porsche GT3 RS on fire 🔥"}})
    assert memory.weight(db, "porsche", None) > 1.2 > 1 > memory.weight(db, "nissan", None)
    assert memory.weight(db, "bmw", None) == 1
    assert memory.own_lines(db) == ["{c} on fire 🔥"]
    memory.learn(db)
    txt = " ".join(m.statement for m in db.query(Memory).filter_by(source="decision"))
    assert "porsche" in txt and "nissan" in txt and "السيارة" in txt


def test_colleagues_block_weak_and_repeated_proposals(office):
    db = office
    ok = research.propose(db, "idea", "content_planner", "صور البورش بالليل", "12 شخص طلبوها في الكومنتات هالشهر", key="a", evidence={"people": 12})
    no = research.propose(db, "idea", "content_planner", "صور شي حلو", "فكرة حلوة وايد بس بدون أي رقم", key="b")
    ad = research.propose(db, "idea", "x", "Elevate your content", "Unleash the power of your seamless videos", key="c")
    assert research.propose(db, "idea", "x", "again", "again again again", key="a") is None
    assert inbox.review_new(db)["passed"] == 1
    assert (ok.status, no.status, ad.status) == ("pending", "blocked", "blocked")
    assert {r["by"] for r in ok.reviews} == {"quality_assurance", "brand_voice"}
    inbox.decide(db, ok.id, "rejected", note="ما أحب التصوير بالليل")
    again = research.propose(db, "idea", "content_planner", "صور البورش بالليل", "13 شخص طلبوها في الكومنتات", key="d", evidence={"people": 13})
    inbox.review_new(db)
    assert again.status == "blocked" and "رفضته" in again.reviews[0]["note"]
    assert any("بالليل" in m.statement for m in db.query(Memory).filter_by(source="decision"))


def test_approval_carries_the_work_out_once(office):
    db = office
    def ready(kind, title, body, key, **kw):
        p = research.propose(db, kind, "x", title, body, key=key, **kw)
        p.status = "pending"
        db.flush()
        return p
    p = ready("idea", "صور السوبرا", "طلبوها 20 شخص في الكومنتات", "i")
    r = inbox.decide(db, p.id, "approved", title="صور السوبرا الحمرا")
    assert r["status"] == "done" and db.query(CalendarItem).one().title == "صور السوبرا الحمرا"
    assert db.query(Decision).one().verdict == "edited"
    with pytest.raises(ValueError):
        inbox.decide(db, p.id, "approved")
    p = ready("collab", "رعاية", "Hi team, a ready message", "c", payload={"username": "insta360", "brand": "Insta360"})
    inbox.decide(db, p.id, "approved")
    assert db.query(Sponsor).one().status == "prospect" and db.query(Job).count() == 0          # nothing is sent to anyone
    p = ready("hire", "x", "نحتاجه عشان السلاسل", "h", payload={"mission": "short", "tools": ["numbers"], "every_hours": 24})
    assert inbox.decide(db, p.id, "approved")["status"] == "failed" and db.query(Employee).count() == 0


def test_tools_cannot_publish_or_leave_the_app(office):
    c = tools.Ctx(office, "central_ai", owner_spoke=True)
    assert "error" in tools.run(c, "run_job", {"kind": "publish_execute"}) and "error" in tools.run(c, "run_job", {"kind": "studio_publish"})
    outside = {a for a in policy.EXTERNAL_WRITES} if hasattr(policy, "EXTERNAL_WRITES") else {"publish", "reply_comment", "like_comment"}
    for a in ("central_ai", "staff", "chief_executive", "operations"):
        assert not outside & set(AGENTS[a].actions)
    for k in tools.SAFE_JOBS:
        assert k in core.HANDLERS, k
    for bad in ("{", "[1]", '{"nope": 1}'):
        assert "error" in tools.run(c, "numbers", bad)
    for t in tools.READING:                                         # every reading tool answers on an empty library too
        r = tools.run(c, t, {"id": 1} if t == "reel" else {})
        assert not (isinstance(r, dict) and str(r.get("error", "")).startswith(("TypeError", "ValueError", "KeyError"))), (t, r)
    assert office.query(PublishItem).count() == 0


def test_chat_uses_tools_saves_memory_and_proposes(office, model):
    db = office
    model.answers = [("", [("numbers", {"days": 7}), ("remember", {"topic": "style", "text": "يبي لقطات العادم من قريب"})]),
                     ("", [("propose", {"kind": "idea", "title": "عادم السوبرا", "text": IDEA})]), ("جهزت لك فكرة وحدة.", [])]
    a, r = talk(db, "أبي لقطات عادم من قريب أكثر")
    assert a.text == "جهزت لك فكرة وحدة." and a.grounding["state"] == "done" and r["saved"] == 1 and len(a.grounding["proposals"]) == 1
    assert "[numbers" in model.seen[1] and "drag973" in model.seen[0]                  # results and memory reach the model
    model.answers = [("هلا", [])]
    talk(db, "هلا")
    assert "العادم من قريب" in model.seen[-1] and "جهزت لك فكرة" in model.seen[-1]       # remembers across messages


def test_a_task_becomes_a_mission_and_reports_back(office, model):
    db = office
    model.answers = [("", [("run_job", {"kind": "office_library"})]), ("بديت التحليل.", [])]
    talk(db, "حلل ليش ريلزي تنجح")
    m = db.query(Mission).one()
    assert brain.missions_tick(db) == {"finished": 0}
    j = db.get(Job, m.steps[0]["job_id"])
    j.status, j.result, j.finished_at = "done", {"learned": 4}, utcnow()
    db.commit()
    model.answers = [("لقينا 4 أسباب واضحة.", [])]
    assert brain.missions_tick(db) == {"finished": 1}
    assert db.get(Mission, m.id).status == "done" and db.query(ChatMessage).order_by(ChatMessage.id.desc()).first().text == "لقينا 4 أسباب واضحة."


def test_chat_without_a_provider_still_answers(office):
    a, _r = talk(office, "شلون الوضع")
    assert a.text and a.grounding["state"] == "done"


def test_budget_stops_the_ai_and_says_so(office, model):
    settings.set_(office, "ai.daily_budget_usd", 0)
    office.commit()
    a, _r = talk(office, "هلا")
    assert a.grounding["state"] == "failed" and model.seen == []


def test_hired_specialist_works_with_only_its_tools(office, model):
    db = office
    e = tools.hire(db, "مخطط", "Find one strong Reel and plan a series of three from it.", ["numbers", "propose"], 24, "x")
    db.commit()
    model.answers = [("", [("make_edit", {"id": 1}), ("propose", {"kind": "idea", "title": "سلسلة العادم", "text": IDEA})]), ("اقترحت سلسلة.", [])]
    assert brain.staff_tick(db)["proposals"] == 1
    e = db.get(Employee, e.id)
    assert e.runs == e.useful == 1 and e.next_run_at > utcnow() + timedelta(hours=23) and e.cost_usd > 0
    assert db.query(Proposal).one().agent == "مخطط" and "no tool 'make_edit'" in model.seen[1]
    assert brain.staff_tick(db)["runs"] == 0


def test_director_repairs_hires_and_dismisses(office):
    db = office
    now = utcnow()
    for k in ("studio_analyze", "studio_publish"):
        db.add(Job(kind=k, agent=KIND_TO_AGENT[k], status="failed", error="network", finished_at=now, payload={}))
    settings.set_(db, "office.why", {"found": [{"trait": "brand:porsche", "clear": True, "ratio": 2.0, "n": 20, "text": "x"}]})
    db.add(Employee(title="كسول", mission="x", tools=[], runs=12, useful=0))
    db.commit()
    director.round_(db)
    done = db.query(Report).one().data["actions"]
    acts = {(a["do"], a["who"]) for a in done}
    assert [a["why"].split(":")[0] for a in done if a["do"] == "retried"] == ["studio_analyze"]                     # never repeats a publish
    assert ("hired", "مخطط السلاسل") in acts and ("dismissed", "كسول") in acts and ("assigned", "market_scout") in acts
    n = db.query(Job).count()
    director.round_(db)
    assert db.query(Job).count() == n                                                    # one more try, not endless tries
    assert len(director.scorecard(db)) == len(AGENTS)


def test_day_review_once_after_nine(office, model, monkeypatch):
    db = office
    t = utcnow().replace(hour=19, minute=0)                                              # 22:00 in Bahrain
    monkeypatch.setattr(brain, "utcnow", lambda: t)
    model.answers = [("", [("remember", {"topic": "system", "text": "مونتاجات النيسان انرفضت مرتين"})]), ("اليوم هادي.", [])]
    assert brain.day_review(db)["learned"] == 1 and brain.day_review(db) is None
    monkeypatch.setattr(brain, "utcnow", lambda: t.replace(hour=9) + timedelta(days=1))
    assert brain.day_review(db) is None


def test_api(client, db, office):
    assert client.get("/api/office/inbox").status_code == 401
    login(client)
    for u in ("chat", "inbox", "company", "memory", "market"):
        r = client.get(f"/api/office/{u}")
        assert r.status_code == 200, (u, r.text)
    p = research.propose(db, "rule", "x", "قاعدة", "لا تنزل شي بعد 12 بالليل", key="r")
    inbox.review_new(db)
    db.commit()
    assert client.post(f"/api/office/proposals/{p.id}", json={"verdict": "maybe"}).status_code == 422
    assert client.post(f"/api/office/proposals/{p.id}", json={"verdict": "approved"}).json()["status"] == "done"
    assert client.post(f"/api/office/proposals/{p.id}", json={"verdict": "approved"}).status_code == 400
    mid = client.post("/api/office/memory", json={"text": "أحب الأفلام القصيرة"}).json()["id"]
    assert client.delete(f"/api/office/memory/{mid}").json()["ok"]
    assert client.post("/api/office/run/publish_execute").status_code == 400
    r = client.post("/api/office/chat", json={"text": "هلا"}).json()
    assert r["info"]["state"] == "thinking" and db.query(Job).filter_by(kind="office_chat").one().priority == 9
    assert db.query(Schedule).count() >= 0


def test_a_proposal_may_only_use_numbers_that_a_tool_gave(office):
    c = tools.Ctx(office, "central_ai")
    p = {"kind": "idea", "title": "عادم السوبرا", "text": IDEA + ". الريل جاب 14,200 مشاهدة"}
    assert "no tool" in tools.run(c, "propose", p)["error"]
    c.seen.append('{"views": 14200}')
    assert tools.run(c, "propose", p)["id"]
    assert "ids" in tools.run(c, "propose", {**p, "title": "ثاني", "text": IDEA + " (ID 639)"})["error"]
    assert "thin" in tools.run(c, "propose", {**p, "title": "ثالث", "text": "صور شي"})["error"]


def test_the_same_call_is_not_repeated(office):
    c = tools.Ctx(office, "central_ai", owner_spoke=True)
    assert tools.run(c, "run_job", {"kind": "studio_recut"})["started"]
    assert "already" in tools.run(c, "run_job", '{"kind": "studio_recut"}')["error"] and len(c.jobs) == 1
    assert "find_reels" in tools.run(c, "make_compilation", {"series": "engine_sound", "car": "Honda"})["error"]


def test_a_search_for_honda_never_returns_a_nissan(db, cfg):
    from akgs.office import tools
    from .test_studio_rescue import _reel
    _reel(db, 901, 5000, caption="Nissan GTR on the straight #honda #nissan")
    _reel(db, 902, 4000, caption="Honda S2000 screaming #honda")
    db.commit()
    c = type("C", (), {"db": db})()
    out = str(tools.find_reels(c, "honda"))
    assert "S2000" in out and "GTR on the straight" not in out
