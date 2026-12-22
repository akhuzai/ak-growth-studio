"""Same Reel, several openings, as Trial Reels: real files, one approval, a check after the first one, an honest result. Instagram and tunnel MOCKED."""
import contextlib
from datetime import timedelta

import httpx
import pytest

from akgs import settings
from akgs.ig import onelink, publish
from akgs.models import Media, MetricSnapshot, PublishItem, utcnow
from akgs.office import inbox
from akgs.office.models import Proposal
from akgs.studio import daily, recut, rescue, trials

from .test_studio_daily import made  # noqa: F401


class IG:
    version = "v24.0"
    token = "t"

    def __init__(self, feed=False):
        self.feed, self.sent, self.n = feed, [], 0

    def publishing_limit(self, _id):
        return {"data": [{"quota_usage": 0, "config": {"quota_total": 50}}]}

    def post(self, path, **data):
        self.sent.append((path, data))
        self.n += 1
        return {"id": f"ig{self.n}"}

    def get(self, _path, fields=""):
        return {"is_shared_to_feed": self.feed} if "is_shared" in fields else {"status_code": "FINISHED"}


@pytest.fixture
def test_card(db, made, connected, monkeypatch):  # noqa: F811
    from akgs.media import delivery
    monkeypatch.setattr(delivery, "ensure_api_ready", lambda p, *a, **k: (p, None))
    monkeypatch.setattr(onelink, "public", contextlib.contextmanager(lambda p: (yield f"https://x.trycloudflare.com/{p.name}")))
    monkeypatch.setattr(onelink, "selftest", lambda: None)
    settings.set_(db, "publishing.mode", "approved_queue")
    settings.set_(db, "autopilot.enabled", True)
    db.commit()
    r = trials.prepare(db)
    assert r["prepared"] >= 2, r
    inbox.review_new(db)
    return db.query(Proposal).filter_by(kind="trials").one()


def _send(db, ig):
    out = []
    for it in db.query(PublishItem).filter(PublishItem.status == "pending").order_by(PublishItem.id).all():
        db.refresh(it)
        if it.status == "pending":
            out.append(publish.publish_item(db, it, client=ig, agent_actions={"publish_approved", "publish_trial_reel"}, sleep=lambda s: None))
    return out


def test_versions_differ_only_in_the_opening_and_wait_for_him(db, test_card):
    p = test_card
    vs = p.payload["versions"]
    sides = [recut.load(v["rid"]) for v in vs]
    assert p.status == "pending" and p.body == sides[0]["caption"] and len({s["caption"] for s in sides}) == 1
    at = sorted(v["at"] for v in vs)
    assert all(b - a >= rescue.PRE + 1.2 for a, b in zip(at, at[1:]))
    assert daily.waiting() == [] and db.query(PublishItem).count() == 0                 # not offered twice, nothing queued
    with pytest.raises(ValueError):
        daily.approve(db, vs[0]["rid"], caption="x", collaborators=[], user_tags=[])
    assert trials.prepare(db)["prepared"] == 0


def test_no_gives_the_daily_reel_back(db, test_card):
    inbox.decide(db, test_card.id, "rejected")
    assert [s["id"] for s in daily.waiting()] == [test_card.payload["versions"][0]["rid"]] and trials.open_tests(db) == []
    assert db.query(PublishItem).count() == 0


def test_trials_go_by_url_with_his_words_and_the_best_is_named(db, test_card):
    p, ig = test_card, IG()
    r = inbox.decide(db, p.id, "approved", body="My words 🔥")
    assert r["status"] == "done", r
    items = db.query(PublishItem).order_by(PublishItem.id).all()
    assert all(i.trial and i.approved_by_owner and i.collaborators == [] for i in items) and items[1].scheduled_for - items[0].scheduled_for >= timedelta(minutes=59)
    assert all(x["trial"] for x in _send(db, ig))
    path, d = ig.sent[0]
    assert d["trial_params"] == {"graduation_strategy": "MANUAL"} and d["video_url"].startswith("https://") and d["caption"] == "My words 🔥" and "upload_type" not in d
    acct = db.query(Media).first().account_id
    assert trials.follow(db)["running"] == 1                                             # not read yet
    for n, it in enumerate(items):
        m = Media(account_id=acct, ig_media_id=it.published_ig_media_id, media_type="VIDEO", media_product_type="REELS", timestamp=utcnow() - timedelta(hours=30), is_trial=True)
        db.add(m)
        db.flush()
        for age, v in ((23, 500 + 1500 * (n == 1)), (25, 600 + 1500 * (n == 1))):
            db.add(MetricSnapshot(media_id=m.id, metric="views", value=v, available=True, age_hours=age, captured_at=m.timestamp + timedelta(hours=age)))
    db.commit()
    assert trials.follow(db)["decided"] == 1
    db.refresh(p)
    assert p.payload["winner"] == 1 and "نسخة 2" in p.result and "Share to everyone" in p.result and trials.open_tests(db) == []


def test_only_the_versions_he_ticked_go_up(db, test_card):
    from akgs.studio import trials as t
    p = test_card
    vs = p.payload["versions"]
    p.payload = {**p.payload, "versions": vs + [dict(vs[1])]}
    with pytest.raises(ValueError):
        inbox.decide(db, p.id, "approved", keep=[vs[0]["rid"]])
    assert p.status == "pending" and db.query(PublishItem).count() == 0
    p.payload = {**p.payload, "versions": vs + [{**vs[1], "rid": "other"}]}
    assert inbox.decide(db, p.id, "approved", keep=[v["rid"] for v in vs])["status"] == "done"
    assert db.query(PublishItem).count() == len(vs) and p.payload["left_out"] == ["other"] and t.open_tests(db) == [p]


def test_when_it_is_not_confirmed_as_a_trial_the_rest_never_goes_up(db, test_card):
    inbox.decide(db, test_card.id, "approved")
    ig = IG(feed=True)
    assert [x["trial"] for x in _send(db, ig)] == [False]
    assert {i.status for i in db.query(PublishItem)} == {"published", "cancelled"}
    assert settings.get(db, "publishing.trial_reels_allowed") is False and trials.prepare(db)["prepared"] == 0


def test_no_public_address_means_nothing_is_sent(db, test_card, monkeypatch):
    @contextlib.contextmanager
    def none(_p):
        raise onelink.NoLink("no tunnel")
        yield
    monkeypatch.setattr(onelink, "public", none)
    inbox.decide(db, test_card.id, "approved")
    ig = IG()
    from akgs.ig.graph import GraphError
    from akgs.models import Job
    it = db.query(PublishItem).first()

    def go():
        return publish.publish_item(db, it, client=ig, agent_actions={"publish_approved", "publish_trial_reel"}, sleep=lambda s: None)
    assert "blocked" in go() and it.status == "pending"                                  # busy: again in 20 minutes
    assert db.query(Job).filter(Job.dedupe_key.like("publish_execute:retry:%")).count() == 1
    it.scheduled_for = utcnow() - timedelta(hours=7)
    with pytest.raises(GraphError):
        go()
    assert ig.sent == []


def test_the_address_is_read_from_the_tunnel_and_checked_from_outside(tmp_path, monkeypatch):
    monkeypatch.setattr(onelink.time, "sleep", lambda s: None)
    log = tmp_path / "l"
    alive = type("P", (), {"poll": lambda self: None})()
    log.write_text("INF |  https://a-b-c.trycloudflare.com  |\nINF Registered tunnel connection connIndex=0")
    monkeypatch.setattr(onelink.socket, "gethostbyname", lambda h: "104.16.0.1")
    edge = [httpx.Response(530), httpx.Response(206, headers={"content-range": "bytes 0-0/9"})]
    names = [{}, {"Answer": [{"data": "1.1.1.1"}]}]
    asked = []

    def net(r):
        asked.append((r.url.host, r.headers["host"]))
        return edge.pop(0) if r.url.host == "104.16.0.1" else httpx.Response(200, json=names.pop(0))
    monkeypatch.setattr(onelink, "TRANSPORT", httpx.MockTransport(net))
    assert onelink._address(alive, log, "x.mp4", 9, 5) == "https://a-b-c.trycloudflare.com/x.mp4"
    # the tunnel itself first, then each resolver once: one that said "missing" is never asked again
    assert [h for h, _ in asked] == ["104.16.0.1"] * 2 + ["dns.google", "cloudflare-dns.com"] and asked[0][1] == "a-b-c.trycloudflare.com"
    names[:], edge[:] = [{}, {}, {}], [httpx.Response(206, headers={"content-range": "bytes 0-0/9"})]
    with pytest.raises(onelink.NoLink, match="3 resolvers"):
        onelink._address(alive, log, "x.mp4", 9, 5)
    log.write_text("quick tunnel provisioning failed with status 429:")
    with pytest.raises(onelink.NoLink, match="429"):
        onelink._address(type("P", (), {"poll": lambda self: 1})(), log, "x.mp4", 9, 5)


def test_the_link_serves_one_file_and_nothing_else(tmp_path):
    f = tmp_path / "v.mp4"
    f.write_bytes(bytes(range(256)) * 40)
    with onelink.local(f) as (port, name), httpx.Client(trust_env=False) as c:
        base = f"http://127.0.0.1:{port}"
        assert c.get(f"{base}/{name}").content == f.read_bytes()
        r = c.get(f"{base}/{name}", headers={"Range": "bytes=10-19"})
        assert r.status_code == 206 and r.content == f.read_bytes()[10:20]
        assert c.get(f"{base}/{name}", headers={"Range": "bytes=-5"}).content == f.read_bytes()[-5:]
        assert int(c.head(f"{base}/{name}").headers["content-length"]) == 10240
        assert [c.get(base + x).status_code for x in ("/", "/v.mp4", "/../v.mp4", f"/{name}/x")] == [404] * 4


def test_a_download_that_does_not_match_is_not_installed(cfg, monkeypatch):
    def net(req):
        if "api.github.com" in str(req.url):
            return httpx.Response(200, json={"assets": [{"name": onelink._asset(), "digest": "sha256:" + "0" * 64, "browser_download_url": "https://github.com/x"}]})
        return httpx.Response(200, content=b"evil")
    monkeypatch.setattr(onelink, "TRANSPORT", httpx.MockTransport(net))
    with pytest.raises(onelink.NoLink, match="checksum"):
        onelink.binary()


def test_two_services_the_second_only_when_the_first_fails(cfg, tmp_path, monkeypatch):
    f = tmp_path / "v.mp4"
    f.write_bytes(b"x" * 100)
    monkeypatch.setattr(onelink.time, "sleep", lambda s: None)
    monkeypatch.setattr(onelink, "TRANSPORT", httpx.MockTransport(lambda r: httpx.Response(206, headers={"content-range": "bytes 0-0/100"})))
    say = ["sh", "-c", "echo 'ab12.lhr.life tunneled with tls termination, https://ab12.lhr.life'; exec sleep 30"]
    monkeypatch.setattr(onelink, "_ssh", lambda d, port: say)
    real, slept = onelink._process, __import__("threading").Event()

    @contextlib.contextmanager
    def proc(cmd, log):
        with real(cmd, log) as p:
            slept.wait(0.5)
            yield p
    monkeypatch.setattr(onelink, "_process", proc)
    with onelink.public(f) as url:
        assert url.startswith("https://ab12.lhr.life/") and url.endswith(".mp4")
    monkeypatch.setattr(onelink, "_ssh", lambda d, port: ["sh", "-c", "echo refused; exit 1"])
    monkeypatch.setattr(onelink, "binary", lambda: "sh")
    monkeypatch.setattr(onelink, "_address", lambda *a: "https://cf/x")
    with onelink.public(f) as url:
        assert url == "https://cf/x"

    def no(*a):
        raise onelink.NoLink("HTTP 530")
    monkeypatch.setattr(onelink, "_address", no)
    with pytest.raises(onelink.NoLink, match="localhost.run: stopped: refused.*cloudflare: HTTP 530"):
        with onelink.public(f):
            pass


def test_none_of_his_ssh_keys_are_offered(tmp_path):
    c = " ".join(onelink._ssh(tmp_path, 5))
    assert all(x in c for x in ("IdentitiesOnly=yes", "IdentityAgent=none", "IdentityFile=/dev/null", "-F /dev/null", "80:127.0.0.1:5 nokey@localhost.run"))
