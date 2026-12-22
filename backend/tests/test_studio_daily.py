"""The daily Instagram Reel: his format, real people only, and nothing leaves before his approval. Network MOCKED."""
from datetime import timedelta

import pytest

from akgs import settings
from akgs.models import Job, LocalAsset, PublishItem, utcnow
from akgs.studio import daily, factory, recut

from .conftest import login
from .test_studio_rescue import _reel, _video

CAP = "Flames on the main straight 🔥\n\nما شاء الله\n\nOwner: @ali.gtr\nCamera: @insta360 #insta360x5\nMount: @theghostmount\n\n#risingtalents #GTR35 #Bahrain"


class Client:
    def __init__(self):
        self.asked = []

    def get(self, path, **_):
        assert path.endswith("/collaborators")
        return {"data": [{"username": "ali.gtr", "invite_status": "Accpeted"}, {"username": "no.answer", "invite_status": "Pending"}]
                if path.startswith("RSC1/") else []}

    def business_discovery(self, _acct, handle):
        self.asked.append(handle)
        known = {"nissan": "Nissan", "nissaninbahrain": "Nissan Bahrain"}
        if handle not in known:
            raise RuntimeError("not found")
        return {"business_discovery": {"username": handle, "name": known[handle], "biography": ""}}


@pytest.fixture
def made(db, cfg, tmp_path):
    from akgs.studio import service
    m = _reel(db, 1, 3_000_000, path=_video(tmp_path / "r.mp4"), caption=CAP, timestamp=utcnow() - timedelta(days=200))
    _reel(db, 2, 9_000_000, path=_video(tmp_path / "n.mp4", seconds=21), timestamp=utcnow() - timedelta(days=5))     # too new
    db.commit()
    service.analyze_batch(db, 5)
    c = Client()
    r = daily.run(db, client=c, acct_id="u", width=108, height=192)
    assert r["made"] == 1 and r["note"] is None, r
    return m, daily.sides()[0], c


def test_caption_people_and_tags_come_from_his_own_posts(db, made):
    m, s, c = made
    assert s["status"] == "ready", s["qc"]["reasons"]
    line, *rest = s["caption"].split("\n\n")
    assert line != "Flames on the main straight 🔥" and rest == [
        "ما شاء الله", "Camera: @insta360 #insta360x5\nMount: @theghostmount", "#risingtalents #GTR35 #Bahrain #insta360"]
    assert s["collaborators"] == [{"username": "ali.gtr", "why": "same_reel"}]          # never one who did not accept
    assert [t["username"] for t in s["user_tags"]] == ["insta360", "theghostmount", "nissan", "nissaninbahrain"]
    assert daily.run(db, client=c, acct_id="u", width=108, height=192)["made"] == 0       # once per Reel


def test_nothing_goes_out_without_his_press_and_it_can_never_go_to_youtube(client, db, made, monkeypatch):
    from akgs.crosspost import youtube
    _m, s, _c = made
    login(client)
    settings.set_(db, recut.K_AUTO, True)
    settings.set_(db, "autopilot.enabled", True)
    monkeypatch.setattr(youtube, "connected", lambda *_: True)
    db.commit()
    assert recut.auto_due(db) == [] and factory.waiting() == [] and factory.tick(db) == {"line": 0}
    assert client.post(f"/api/studio/recuts/{s['id']}/publish").status_code == 400
    assert db.query(PublishItem).count() == 0
    d = client.get("/api/studio/desk").json()
    assert [x["id"] for x in d["daily"]] == [s["id"]] and d["daily"][0]["caption"] == s["caption"]
    bad = client.post(f"/api/studio/daily/{s['id']}/approve", json={"caption": "x", "collaborators": ["a", "b", "c", "d"]})
    assert bad.status_code == 400
    r = client.post(f"/api/studio/daily/{s['id']}/approve", json={"caption": "My words 🔥 #GTR35", "collaborators": ["@ali.gtr"],
                                                                  "user_tags": ["insta360", "gtr.club"]})
    assert r.status_code == 200, r.text
    db.expire_all()
    it = db.query(PublishItem).one()
    assert (it.caption, it.collaborators, it.user_tags, it.approved_by_owner) == ("My words 🔥 #GTR35", ["ali.gtr"], ["insta360", "gtr.club"], True)
    assert (it.scheduled_for + timedelta(hours=3)).hour == 19 and it.scheduled_for > utcnow()
    assert db.query(LocalAsset).one().status == "edit"
    j = db.query(Job).filter(Job.kind == "publish_execute", Job.dedupe_key.like("%:%")).one()
    assert j.run_after == it.scheduled_for
    assert settings.get(db, daily.K_LEARNED)["tags"] == {"nissan": ["gtr.club"]}         # remembered for the next GT-R
    assert daily.next_slot(db).date() > it.scheduled_for.date()                          # one a day
    assert client.post(f"/api/studio/recuts/{s['id']}/discard").status_code == 400
    assert client.post(f"/api/studio/daily/{s['id']}/unapprove").status_code == 200
    db.expire_all()
    assert db.query(PublishItem).one().status == "cancelled" and len(daily.waiting()) == 1


def test_a_failed_upload_comes_back_with_the_reason(db, made):
    _m, s, _c = made
    a = daily.approve(db, s["id"], caption="x", collaborators=[], user_tags=[])
    it = db.get(PublishItem, a["publish_item_id"])
    it.status, it.error = "failed", "invalid user tag"
    daily.refresh(db)
    assert daily.waiting()[0]["error"] == "invalid user tag"


def test_no_permission_to_read_partners_is_said_and_does_not_stop_the_edits(db, cfg):
    class No:
        def get(self, *_a, **_k):
            e = RuntimeError("no permission")
            e.kind = "permission"
            raise e
    _reel(db, 1, 100, timestamp=utcnow() - timedelta(days=200))
    db.commit()
    assert "could not be read" in daily.run(db, client=No())["note"]


def test_his_regular_partners_lead_and_the_rest_are_tagged(db, cfg):
    """2026-12-22: Instagram listed theghostmount / drag_bah / drag973 on most Reels, but the drafts showed nobody."""
    rows = []
    for i in range(1, 13):
        m = _reel(db, i, 100, timestamp=utcnow() - timedelta(days=i), caption="x")
        who = ["theghostmount", "drag_bah", "drag973"][: 3 if i < 11 else 2] + (["super_tuner"] if i < 6 else [])
        m.features = {**m.features, "collaborators": [{"username": u, "status": "accepted"} for u in who]}
        rows.append(m)
    old = _reel(db, 20, 9, timestamp=utcnow() - timedelta(days=300), caption="GTR #GTR35")
    old.features = {**old.features, "collaborators": [{"username": "the.owner", "status": "accepted"}, {"username": "theghostmount", "status": "accepted"}]}
    db.commit()
    who, tags = daily.people_for(db, old, None, [*rows, old], None, "")
    assert [p["username"] for p in who] == ["theghostmount", "drag_bah", "the.owner"]
    assert [t["username"] for t in tags] == ["insta360", "drag973", "super_tuner"]


def test_the_hour_follows_the_weekday(db, cfg):
    now = utcnow().replace(hour=20)                                 # 23:00 in Bahrain: tomorrow
    d = (now + timedelta(hours=3) + timedelta(days=1)).weekday()
    settings.set_(db, "intel.posting_times", {"windows": [{"dow": d, "start_hour": 9, "n": 3}]})
    assert (daily.next_slot(db, now) + timedelta(hours=3)).hour == 19                    # three posts prove nothing
    settings.set_(db, "intel.posting_times", {"windows": [{"dow": (d + 2) % 7, "start_hour": 9, "n": 20}, {"dow": d, "start_hour": 21, "n": 9}]})
    assert (daily.next_slot(db, now) + timedelta(hours=3)).hour == 21
