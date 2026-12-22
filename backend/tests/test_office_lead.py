"""Results, strategy, shared knowledge, goals, the company's own rounds and the proof list. Network and AI MOCKED."""
from datetime import timedelta

import pytest

from akgs import settings
from akgs.models import IGAccount, Job, Media, MetricSnapshot, utcnow
from akgs.office import director, lead, memory, results, tools
from akgs.office.models import Employee, Memory, Outcome, Report, ensure
from akgs.studio import daily

from .conftest import login


@pytest.fixture
def office(db, cfg):
    ensure(db)
    memory.seed(db)
    db.commit()
    return db


def _post(db, i, days, views, cap="Porsche GT3 RS launch 🔥"):
    t = utcnow() - timedelta(days=days)
    a = db.query(IGAccount).first()
    if a is None:
        a = IGAccount(ig_user_id="u", username="akhuzai", login_type="facebook", token_secret_name="t")
        db.add(a)
        db.flush()
    m = Media(account_id=a.id, ig_media_id=f"m{i}", media_type="VIDEO", media_product_type="REELS", caption=cap, timestamp=t, permalink=f"https://instagram.com/reel/{i}")
    db.add(m)
    db.flush()
    for h, k in ((24, .7), (48, .9), (72, 1)):
        if days * 24 >= h:
            db.add(MetricSnapshot(media_id=m.id, metric="views", value=views * k, available=True, age_hours=h, captured_at=t + timedelta(hours=h)))
    return m


def test_a_post_is_judged_at_the_same_age_and_the_team_hears_it(office):
    db = office
    for i in range(12):
        _post(db, i, 60 - i, 1000)
    hit, flop, fresh = _post(db, 90, 6, 5000), _post(db, 91, 5, 100), _post(db, 92, 0.2, 9000)
    db.commit()
    assert results.judge(db)["judged"] == 2                                  # a post of 5 hours is not judged yet
    r = {o.ref: o for o in db.query(Outcome)}
    assert r[f"instagram:{hit.id}"].ratio == 5 and r[f"instagram:{flop.id}"].ratio == 0.1 and f"instagram:{fresh.id}" not in r
    assert results.judge(db)["judged"] == 0
    assert len(results.heard(db, "editor")) == 2 and results.heard(db, "success_analyst") == []
    assert all(m.topic != "team" for m in memory.recall(db, ""))


def test_strategy_moves_with_results_and_says_why(office):
    db = office
    settings.set_(db, "office.why", {"found": [{"trait": "brand:porsche", "text": "فيها Porsche", "clear": True, "ratio": 2.0}]})
    a = results.build_strategy(db)
    assert a["version"] == 1 and settings.get(db, results.K_STRATEGY)["weights"] == {"brand:porsche": 1.41}
    assert results.build_strategy(db) == {"changed": 0, "version": 1}
    for i in range(8):
        m = _post(db, i, 20, 10)
        db.add(Outcome(ref=f"instagram:{m.id}", ratio=0.2, age_h=72))
    db.flush()
    assert results.build_strategy(db)["version"] == 2
    st = settings.get(db, results.K_STRATEGY)
    assert st["weights"].get("brand:porsche", 1) < 1.0 and "8" in st["history"][0]["changes"][0]["why"]
    good, bad = Media(caption="Nissan GTR", media_type="VIDEO"), db.query(Media).first()
    assert results.strategy_weight(db, bad) < results.strategy_weight(db, good)


def test_quality_is_his_approval_and_real_views_not_jobs(office):
    db = office
    for i in range(500):
        db.add(Job(kind="studio_daily", agent="editor", status="done", result={"made": 1}, finished_at=utcnow(), payload={}))
    memory.decide(db, "video", "a", "approved")
    for i in range(3):
        memory.decide(db, "video", f"r{i}", "rejected", note="clip")
    card = {c["key"]: c for c in director.scorecard(db)}
    assert card["editor"]["quality"] == 25 and card["market_scout"]["quality"] is None
    db.add(Outcome(ref="youtube:x", ratio=4.0, age_h=100, made_by="editor"))
    assert results.impact(db)["editor"]["quality"] == 62


def test_a_new_employee_needs_a_goal_that_can_be_measured(office):
    db = office
    ok = {"mission": "Find one strong Reel and plan a series of three from it.", "tools": ["numbers", "propose"], "every_hours": 24, "goal": {"metric": "approved", "target": 3}}
    assert tools.check_hire(ok) is None
    for g in (None, {"metric": "vibes", "target": 3}, {"metric": "approved", "target": 0}, {"metric": "approved"}):
        assert "goal" in tools.check_hire({**ok, "goal": g})
    e = tools.hire(db, "س", ok["mission"], ok["tools"], 24, "x", ok["goal"])
    e.created_at = utcnow() - timedelta(days=31)
    db.flush()
    acts = director.close_gaps(db)
    assert e.status == "dismissed" and any(a["do"] == "dismissed" for a in acts)


def test_the_company_starts_work_by_itself_and_not_twice(office):
    db = office
    r = lead.round_(db)
    acts = db.query(Report).filter_by(kind="lead").one().data["actions"]
    assert r["started"] == len(acts) >= 2 and all(any(ch.isdigit() for ch in a["why"]) for a in acts)
    kinds = {j.kind for j in db.query(Job)}
    assert {"studio_daily", "office_ideas"} <= kinds and not kinds & {"studio_publish", "publish_execute", "youtube_upload"}
    assert lead.round_(db)["started"] == 0


def test_nothing_counts_as_working_before_it_worked_for_real(office):
    db = office
    p = {x["name"]: x["state"] for x in lead.proof(db)}
    assert set(p.values()) == {"trial"}
    db.add(Job(kind="studio_daily", agent="editor", status="done", result={"made": 2}, finished_at=utcnow(), payload={}))
    for _ in range(3):
        db.add(Job(kind="office_market", agent="market_scout", status="failed", error="x", finished_at=utcnow(), payload={}))
    db.flush()
    p = {x["name"]: x["state"] for x in lead.proof(db)}
    assert p["المونتاج اليومي للانستا"] == "works" and p["متابعة السوق والمنافسين"] == "broken"


def test_first_page(client, office):
    login(client)
    lead.round_(office)
    office.commit()
    c = client.get("/api/office/center?seen=true").json()
    assert c["did"] and c["ai"]["model"] is None and c["waiting"]["proposals"] == 0
    assert client.get("/api/office/center").status_code == 200 and client.get("/api/office/proof").status_code == 200
    assert daily.KEEP == 7 and office.query(Employee).count() >= 0 and office.query(Memory).count()
