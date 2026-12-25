"""Photo posts: a folder becomes a post that waits for him; only his approval sends it (Meta and the public link are mocked)."""
import contextlib
import json
from datetime import timedelta

import httpx
import pytest
from PIL import Image

from akgs import settings
from akgs.ig import onelink, publish
from akgs.ig.graph import GraphError
from akgs.models import Job, PublishItem, utcnow
from akgs.studio import photos

from .test_trials import IG


@pytest.fixture()
def folder(db, connected, tmp_path, monkeypatch):
    root = tmp_path / "Photos"
    d = root / "Ferrari"
    d.mkdir(parents=True)
    for i in range(4):
        Image.new("RGB", (1440, 1800), (60 * i, 0, 0)).save(d / f"{i}.jpg")
    (d / "post.json").write_text(json.dumps({"title": "Ferrari", "caption": "Pick one", "place": "BIC", "photos": [f"{i}.jpg" for i in range(4)]}))
    monkeypatch.setattr(photos, "inbox", lambda: root)
    monkeypatch.setattr(onelink, "public", contextlib.contextmanager(lambda p, wait_s=0, more=(): (yield "https://x.lhr.life/abc.jpg")))
    settings.set_(db, "publishing.mode", "approved_queue")
    settings.set_(db, "autopilot.enabled", True)
    db.commit()
    assert photos.scan() == []
    return d


def _go(db, ig, item):
    return publish.publish_item(db, item, client=ig, agent_actions={"publish_approved"}, sleep=lambda s: None)


def test_nothing_is_queued_before_he_approves(db, folder):
    p = photos.posts()[0]
    assert p["status"] == "waiting" and len(p["files"]) == 4 and db.query(PublishItem).count() == 0
    before = {f.name: f.read_bytes() for f in folder.iterdir()}
    photos.reject(db, p["id"], "darker")
    assert photos.load(p["id"])["note"] == "darker" and before == {f.name: f.read_bytes() for f in folder.iterdir()}
    with pytest.raises(ValueError):
        photos.approve(db, p["id"], caption="x", order=[0])
    spec = json.loads((folder / "post.json").read_text())
    (folder / "post.json").write_text(json.dumps({**spec, "rev": 2}))
    photos.scan()
    assert photos.load(p["id"])["status"] == "waiting" and photos.load(p["id"])["rev"] == 2


def test_exactly_his_pictures_in_his_order(db, folder):
    p = photos.posts()[0]
    a = photos.approve(db, p["id"], caption="Pick one #Ferrari", order=[2, 0, 3])
    item = db.query(PublishItem).one()
    assert a["status"] == "approved" and item.approved_by_owner and item.scheduled_for > utcnow() and db.query(Job).filter(Job.dedupe_key == f"publish_execute:photos:{item.id}").count() == 1
    Image.new("RGB", (1440, 1800)).save(folder / "2.jpg")                         # a changed folder never changes what he approved
    spec = json.loads((folder / "post.json").read_text())
    (folder / "post.json").write_text(json.dumps({**spec, "rev": 9}))
    photos.scan()
    assert [f.name for f in photos.chosen(item)] == ["r1_02.jpg", "r1_00.jpg", "r1_03.jpg"]
    ig = IG()
    assert _go(db, ig, item)["pictures"] == 3
    kids = [d for _, d in ig.sent if d.get("is_carousel_item")]
    assert [k["image_url"] for k in kids] == ["https://x.lhr.life/abc.jpg", "https://x.lhr.life/abc-1.jpg", "https://x.lhr.life/abc-2.jpg"]
    top = next(d for _, d in ig.sent if d.get("media_type") == "CAROUSEL")
    assert top["children"] == "ig1,ig2,ig3" and top["caption"] == "Pick one #Ferrari" and ig.sent[-1][0].endswith("media_publish")
    photos.refresh(db)
    assert photos.load(p["id"])["status"] == "published" and publish.due_items(db) == []
    with pytest.raises(ValueError):
        photos.approve(db, p["id"], caption="again", order=[0])


def test_one_picture_is_a_plain_post(db, folder):
    photos.approve(db, photos.posts()[0]["id"], caption="One", order=[1])
    ig = IG()
    _go(db, ig, db.query(PublishItem).one())
    assert [d for _, d in ig.sent][0]["caption"] == "One" and len(ig.sent) == 2


def test_taken_back_is_never_sent(db, folder):
    p = photos.approve(db, photos.posts()[0]["id"], caption="One", order=[1])
    photos.take_back(db, p["id"])
    item = db.query(PublishItem).one()
    assert item.status == "cancelled" and photos.chosen(item) == [] and photos.load(p["id"])["status"] == "waiting"


def test_no_link_waits_and_a_lost_answer_is_not_sent_again(db, folder, monkeypatch):
    p = photos.approve(db, photos.posts()[0]["id"], caption="One", order=[0, 1])
    item, ig, good = db.query(PublishItem).one(), IG(), onelink.public

    @contextlib.contextmanager
    def none(*a, **k):
        raise onelink.NoLink("busy")
        yield
    monkeypatch.setattr(onelink, "public", none)
    assert "blocked" in _go(db, ig, item) and item.status == "pending" and ig.sent == []
    monkeypatch.setattr(onelink, "public", good)
    real = ig.post

    def lost(path, **d):
        r = real(path, **d)
        if path.endswith("media_publish"):
            ig.get = lambda *a, **k: {"status_code": "PUBLISHED"}
            raise GraphError("timeout", kind="network")
        return r
    ig.post = lost
    with pytest.raises(GraphError, match="Look at your profile"):
        _go(db, ig, item)
    assert sum(x[0].endswith("media_publish") for x in ig.sent) == 1 and p


def test_a_day_without_another_post(db, folder):
    now = utcnow()
    first = photos.free_day(db, now)
    p = photos.approve(db, photos.posts()[0]["id"], caption="One", order=[1])
    assert p["goes_up_at"] == first.isoformat(timespec="minutes") and photos.free_day(db, now) == first + timedelta(days=1)


def test_bad_folders_are_named_and_skipped(db, folder):
    d = folder.parent / "Bad"
    d.mkdir()
    for photos_ in (["../Ferrari/0.jpg"], ["missing.jpg"], []):
        (d / "post.json").write_text(json.dumps({"photos": photos_}))
        assert photos.scan()[0].startswith("Bad:")
    (d / "post.json").write_text("{")
    assert len(photos.scan()) == 1 and len(photos.posts()) == 1


def test_the_link_serves_the_pictures_of_the_post_only(tmp_path):
    fs = [tmp_path / f"{i}.jpg" for i in range(3)]
    for i, f in enumerate(fs):
        f.write_bytes(bytes([i]) * 50)
    with onelink.local(fs[0], tuple(fs[1:])) as (port, name), httpx.Client(trust_env=False) as c:
        base = f"http://127.0.0.1:{port}/"
        got = [c.get(base + onelink.beside(name, i)) for i in range(4)]
        assert [r.status_code for r in got] == [200, 200, 200, 404] and [r.content for r in got[:3]] == [f.read_bytes() for f in fs]
        assert got[0].headers["content-type"] == "image/jpeg"


def test_the_page_from_start_to_end(client, folder):
    from .conftest import login
    c = client
    assert c.get("/api/photos").status_code in (401, 403)
    login(c)
    d = c.get("/api/photos").json()
    p = d["posts"][0]
    assert p["status"] == "waiting" and d["free"] and "files" not in p
    assert c.get(f"/api/photos/{p['id']}/0").headers["content-type"] == "image/jpeg" and c.get(f"/api/photos/{p['id']}/9").status_code == 404
    assert len(c.get(f"/api/photos/{p['id']}/0?small=true").content) < len(c.get(f"/api/photos/{p['id']}/0").content) + 1
    assert c.post(f"/api/photos/{p['id']}/approve", json={"caption": "", "order": [0]}).status_code == 400
    t = (utcnow() + timedelta(hours=3, days=1)).strftime("%Y-%m-%dT18:30")
    r = c.post(f"/api/photos/{p['id']}/approve", json={"caption": "Hi", "order": [1, 0], "at": t})
    assert r.status_code == 200 and r.json()["goes_up_at"].endswith("15:30")
    assert c.post(f"/api/photos/{p['id']}/unapprove", json={}).json()["status"] == "waiting"
    assert c.post(f"/api/photos/{p['id']}/reject", json={"note": "x"}).json()["status"] == "rejected"
