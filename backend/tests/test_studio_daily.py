"""The daily Instagram Reel: his format, real people only, and nothing leaves before his approval. Network MOCKED."""
from datetime import datetime, timedelta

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
    _reel(db, 2, 9_000_000, path=_video(tmp_path / "n.mp4", seconds=11), timestamp=utcnow() - timedelta(days=5))     # too new
    db.commit()
    service.analyze_batch(db, 5)
    c = Client()
    assert daily.run(db, client=c, acct_id="u", width=108, height=192)["made"] == 0      # a Reel he posted is never offered by itself
    r = daily.run(db, media_id=m.id, client=c, acct_id="u", width=108, height=192)
    assert r["made"] == 1, r
    return m, daily.sides()[0], c


def test_caption_people_and_tags_come_from_his_own_posts(db, made):
    m, s, c = made
    assert s["status"] == "ready", s["qc"]["reasons"]
    line, *rest = s["caption"].split("\n\n")
    assert line != "Flames on the main straight 🔥" and rest == [
        "ما شاء الله", "Camera: @insta360 #insta360x5\nMount: @theghostmount", "#risingtalents #GTR35 #Bahrain #insta360"]
    assert [c["username"] for c in s["collaborators"]] == ["drag_bah", "drag973", "theghostmount"]      # his three, always
    assert [t["username"] for t in s["user_tags"]] [:6] == ["insta360", "ali.gtr", "nissan", "nissanmiddleeast", "nissaninbahrain", "nissansaudi"]
    assert "gtrbahrainclub" in [t["username"] for t in s["user_tags"]] and len(s["user_tags"]) <= 20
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
    bad = client.post(f"/api/studio/daily/{s['id']}/approve", json={"caption": "x", "collaborators": list("abcdef")})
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
    assert (daily.next_slot(db).date() - it.scheduled_for.date()).days == 2                # one every two days
    assert client.post(f"/api/studio/daily/{s['id']}/unapprove").status_code == 200
    db.expire_all()
    assert db.query(PublishItem).one().status == "cancelled" and len(daily.waiting()) == 1
    assert client.post(f"/api/studio/daily/{s['id']}/approve", json={"caption": "again"}).status_code == 200
    db.expire_all()
    # approved, taken back, approved again: one upload job for the slot, so two can never post the same Reel side by side
    assert db.query(Job).filter(Job.kind == "publish_execute", Job.dedupe_key.like("%:%")).count() == 1


def test_a_rejected_video_never_comes_back_and_the_next_one_is_made(client, db, made, cfg):
    m, s, c = made
    login(client)
    db.commit()
    assert client.post(f"/api/studio/daily/{s['id']}/approve", json={"caption": "x"}).status_code == 200
    r = client.post(f"/api/studio/recuts/{s['id']}/discard", json={"reason": "clip"})      # also after he approved it
    assert r.status_code == 200, r.text
    db.expire_all()
    assert db.query(PublishItem).one().status == "cancelled" and recut.load(s["id"])["status"] == "discarded"
    assert db.query(Job).filter(Job.kind == "studio_daily", Job.status == "queued").count() == 1
    from akgs.studio import dupes
    assert m.id not in [x.id for x in daily.candidates(db, dupes._library(db))]
    assert daily.run(db, client=c, acct_id="u", width=108, height=192)["made"] == 0


def test_a_failed_upload_comes_back_with_the_reason(db, made):
    _m, s, _c = made
    a = daily.approve(db, s["id"], caption="x", collaborators=[], user_tags=[])
    it = db.get(PublishItem, a["publish_item_id"])
    it.status, it.error = "failed", "invalid user tag"
    daily.refresh(db)
    assert daily.waiting()[0]["error"] == "invalid user tag"


def test_a_dropped_upload_approved_again_goes_up_now_with_all_five(db, made):
    _m, s, _c = made
    five = ["theghostmount", "drag_bah", "drag973", "super_tuner", "bhwheely"]
    a = daily.approve(db, s["id"], caption="x", collaborators=[], user_tags=["insta360"])
    daily.people(db, s["id"], collaborators=five, user_tags=["insta360"], place="Bahrain")
    it = db.get(PublishItem, a["publish_item_id"])
    it.status, it.error, it.scheduled_for = "failed", "Request processing failed", utcnow() - timedelta(minutes=10)
    db.commit()
    daily.refresh(db)
    from akgs.studio import factory
    assert datetime.fromisoformat(factory.desk(db)["daily_next"]) <= utcnow()
    b = daily.approve(db, s["id"], caption="x", collaborators=five, user_tags=["insta360"])
    new = db.get(PublishItem, b["publish_item_id"])
    assert new.id != it.id and new.scheduled_for <= utcnow() and new.collaborators == [] and b["invite_by_hand"] == five and b["place"] == "Bahrain"
    assert [c["username"] for c in b["collaborators"]] == five
    with pytest.raises(ValueError):
        daily.approve(db, s["id"], caption="x", collaborators=five, user_tags=[])


def test_a_failed_reel_posted_through_the_queue_stops_waiting(db, made):
    _m, s, _c = made
    a = daily.approve(db, s["id"], caption="x", collaborators=[], user_tags=[])
    it = db.get(PublishItem, a["publish_item_id"])
    it.status, it.error = "failed", "Request processing failed"
    db.commit()
    daily.refresh(db)
    db.add(PublishItem(asset_id=it.asset_id, caption="x", mode="approved_queue", approved_by_owner=True, status="published", published_ig_media_id="m1"))
    db.commit()
    daily.refresh(db)
    assert daily.waiting() == [] and recut.load(s["id"])["status"] == "published" and recut.load(s["id"])["error"] is None


def test_the_hour_follows_the_weekday(db, cfg):
    now = utcnow().replace(hour=20)                                 # 23:00 in Bahrain: tomorrow
    d = (now + timedelta(hours=3) + timedelta(days=1)).weekday()
    settings.set_(db, "intel.posting_times", {"windows": [{"dow": d, "start_hour": 9, "n": 3}]})
    assert (daily.next_slot(db, now) + timedelta(hours=3)).hour == 19                    # three posts prove nothing
    settings.set_(db, "intel.posting_times", {"windows": [{"dow": (d + 2) % 7, "start_hour": 9, "n": 20}, {"dow": d, "start_hour": 21, "n": 9}]})
    assert (daily.next_slot(db, now) + timedelta(hours=3)).hour == 21


def test_a_take_he_posted_recently_or_three_times_is_never_used(db, cfg, tmp_path, made):
    """2026-12-22: a 2025 Reel looked old enough, but its footage was posted again in November."""
    from akgs.studio import dupes
    m, s, c = made
    newer = _reel(db, 7, 10, timestamp=utcnow() - timedelta(days=24), caption="again")
    newer.features = {**newer.features, "same_footage": {"v": dupes.V, "with": {str(m.id): 25.0}}}
    db.commit()
    rows = dupes._library(db)
    assert daily.candidates(db, rows) == []
    r = daily.run(db, client=c, acct_id="u", width=108, height=192)
    assert r["waiting"] == 0 and recut.load(s["id"])["status"] == "discarded"
    ts = [utcnow() - timedelta(days=d) for d in (500, 400, 300)]
    three = [_reel(db, 30 + i, 1, timestamp=t, caption="x") for i, t in enumerate(ts)]
    assert daily.worn(three, {x.id: 1 for x in three}) == {1} and daily.worn(three[:2], {x.id: 1 for x in three}) == set()


def test_a_reel_whose_old_chopped_edit_was_thrown_away_gets_a_new_one(db, made):
    m, s, c = made
    recut.discard(s["id"])
    assert daily.run(db, media_id=m.id, client=c, acct_id="u", width=108, height=192)["made"] == 0        # he said no to this one
    recut.save({**recut.load(s["id"]), "sources": [{**x, "role": "moment"} for x in s["sources"]]})
    assert daily.run(db, media_id=m.id, client=c, acct_id="u", width=108, height=192)["made"] == 1


def test_approved_reels_get_new_days_in_his_order_and_nothing_else_changes(client, db, made):
    """24 Dec 2026: one Reel every two days, mixed."""
    _m, s, _c = made
    login(client)
    ids = [s["id"]]
    for n in ("b", "c"):
        ids.append(recut.save({**s, "id": n * 16})["id"])
    for i in ids:
        assert client.post(f"/api/studio/daily/{i}/approve", json={"caption": f"words {i}", "collaborators": ["drag_bah"]}).status_code == 200
    want = [ids[2], ids[0], ids[1]]
    before = {i: recut.load(i) for i in ids}
    r = client.post("/api/studio/daily/arrange", json={"ids": want})
    assert r.status_code == 200, r.text
    db.expire_all()
    at = [db.get(PublishItem, recut.load(i)["publish_item_id"]).scheduled_for for i in want]
    assert [(b - a).days for a, b in zip(at, at[1:])] == [2, 2] and at[0] > utcnow()
    for i, when in zip(want, at):
        side = recut.load(i)
        assert side["goes_up_at"] == when.isoformat(timespec="minutes")
        assert {k: side[k] for k in ("caption", "approved_at", "publish_item_id", "file")} == {k: before[i][k] for k in ("caption", "approved_at", "publish_item_id", "file")}
        assert db.query(Job).filter(Job.dedupe_key == f"publish_execute:{when.isoformat()}", Job.status == "queued").count() == 1
    assert db.query(PublishItem).count() == 3
    # one he did not approve cannot get a day this way
    assert client.post(f"/api/studio/daily/{ids[1]}/unapprove").status_code == 200
    assert client.post("/api/studio/daily/arrange", json={"ids": ids}).status_code == 400


def test_a_reel_he_posted_himself_keeps_its_distance_too(db, cfg):
    now = utcnow().replace(hour=6)
    first = daily.next_slot(db, now)
    m = _reel(db, 9, 10, timestamp=first - timedelta(days=1), caption="mine")
    db.commit()
    assert (daily.next_slot(db, now) - first).days == 1
    m.is_trial = True
    db.commit()
    assert daily.next_slot(db, now) == first


def test_more_tags_five_partners_and_a_place_without_touching_the_approval(client, db, made):
    """25 Dec 2026."""
    _m, s, _c = made
    login(client)
    url, body = f"/api/studio/daily/{s['id']}/people", {"collaborators": ["drag_bah", "drag973", "theghostmount", "super_tuner", "shakersalmabad"],
                                                        "user_tags": ["insta360", "theghostmount", "nissan"], "place": "Bahrain International Circuit", "car": "Nissan GT-R R35"}
    assert client.post(url, json=body).status_code == 400                                 # not approved: this can never approve it
    assert client.post(f"/api/studio/daily/{s['id']}/approve", json={"caption": "words", "collaborators": ["drag_bah"]}).status_code == 200
    was = recut.load(s["id"])
    r = client.post(url, json=body)
    assert r.status_code == 200 and r.json()["place"] == "Bahrain International Circuit" and len(r.json()["invite_by_hand"]) == 5, r.text
    db.expire_all()
    it, now = db.query(PublishItem).one(), recut.load(s["id"])
    assert (it.collaborators, it.user_tags, it.caption, it.status) == ([], ["insta360", "nissan"], "words", "pending")
    assert all(now[k] == was[k] for k in ("approved_at", "goes_up_at", "caption", "file", "publish_item_id"))
    assert client.post(url, json={**body, "collaborators": list("abcdef")}).status_code == 400


def test_one_account_that_refuses_tags_does_not_stop_the_reel(db):
    import json
    from types import SimpleNamespace

    from akgs.ig import publish
    from akgs.ig.graph import GraphError
    sent = []

    def post(_path, **d):
        sent.append(d)
        if "closed" in (d.get("user_tags") or ""):
            raise GraphError("Invalid user id", kind="error")
        return {"id": "9"}
    c = SimpleNamespace(post=post)
    data = {"media_type": "REELS", "caption": "x", "user_tags": json.dumps([{"username": u} for u in ("open", "closed", "fine")])}
    assert publish._container(db, c, "me", data) == {"id": "9"}
    assert json.loads(sent[-1]["user_tags"]) == [{"username": "open"}, {"username": "fine"}] and sent[-1]["caption"] == "x"
    with pytest.raises(GraphError):
        publish._container(db, SimpleNamespace(post=lambda *_a, **_k: (_ for _ in ()).throw(GraphError("x", kind="network"))), "me", data)
