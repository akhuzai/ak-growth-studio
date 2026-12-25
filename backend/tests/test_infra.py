"""Webhooks + relay, backup/restore/migration, publishing modes, captions, API contract smoke (MOCKED APIs)."""
import hashlib
import hmac
import json
import time
from datetime import timedelta
from pathlib import Path

import httpx
import pytest

from akgs import settings
from akgs.ig import sync, webhooks
from akgs.models import Comment, LocalAsset, Media, PublishItem, WatchedFolder, utcnow
from akgs.security.core import secret_store

from .conftest import login, make_video


def _sig(secret, body):
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_webhook_signature_verification():
    body = b'{"object":"instagram"}'
    assert webhooks.verify_signature("s3cret", body, _sig("s3cret", body))
    assert not webhooks.verify_signature("s3cret", body, _sig("other", body))
    assert not webhooks.verify_signature("s3cret", body, None)
    assert webhooks.verify_challenge({"hub.mode": "subscribe", "hub.verify_token": "vt", "hub.challenge": "42"}, "vt") == "42"
    assert webhooks.verify_challenge({"hub.mode": "subscribe", "hub.verify_token": "bad", "hub.challenge": "42"}, "vt") is None


def test_direct_webhook_endpoint_dedupes_and_ingests(client, db, connected, meta):
    settings.set_(db, "ig.webhook_mode", "direct")
    secret_store.put(db, "ig:app_secret", "appsecret")
    meta.add_media(1, age_h=1)
    sync.incremental_sync(db)
    m = db.query(Media).one()
    db.commit()
    payload = {"object": "instagram", "entry": [{"id": meta.ig_user, "time": int(time.time()), "changes": [
        {"field": "comments", "value": {"id": "wc1", "text": "Insane shot", "from": {"id": "9", "username": "fan9"},
                                        "media": {"id": m.ig_media_id, "media_product_type": "REELS"}}}]}]}
    raw = json.dumps(payload).encode()
    bad = client.post("/api/webhooks/instagram", content=raw, headers={"x-hub-signature-256": _sig("wrong", raw)})
    assert bad.status_code == 403
    ok = client.post("/api/webhooks/instagram", content=raw, headers={"x-hub-signature-256": _sig("appsecret", raw)})
    assert ok.status_code == 200 and ok.json()["accepted"] == 1
    again = client.post("/api/webhooks/instagram", content=raw, headers={"x-hub-signature-256": _sig("appsecret", raw)})
    assert again.json()["duplicates"] == 1
    db.expire_all()
    c = db.query(Comment).one()
    assert c.via == "webhook" and c.origin == "live"


def test_webhooks_disabled_unless_direct_mode(client):
    assert client.post("/api/webhooks/instagram", content=b"{}").status_code == 404


def test_relay_end_to_end(db, connected, meta, monkeypatch, tmp_path):
    """Meta -> relay (verifies signature, keeps only comment fields) -> home app pulls with HMAC auth."""
    import importlib
    import sys
    monkeypatch.setenv("META_APP_SECRET", "appsecret")
    monkeypatch.setenv("META_VERIFY_TOKEN", "vt")
    monkeypatch.setenv("RELAY_SHARED_SECRET", "shared")
    monkeypatch.setenv("RELAY_DB", str(tmp_path / "relay.db"))
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "relay"))
    relay_app = importlib.reload(importlib.import_module("relay_app"))
    from fastapi.testclient import TestClient
    rc = TestClient(relay_app.app)
    assert rc.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "vt", "hub.challenge": "c"}).text == "c"
    meta.add_media(1, age_h=1)
    sync.incremental_sync(db)
    m = db.query(Media).one()
    ev = {"object": "instagram", "entry": [{"id": "1", "time": int(time.time()), "changes": [
        {"field": "comments", "value": {"id": "rc1", "text": "what camera?", "from": {"username": "fan"}, "media": {"id": m.ig_media_id}}}]}]}
    dm = {"object": "instagram", "entry": [{"id": "1", "time": int(time.time()), "messaging": [{"message": {"text": "private"}}]}]}
    for p in (ev, dm):
        raw = json.dumps(p).encode()
        assert rc.post("/webhook", content=raw, headers={"x-hub-signature-256": _sig("appsecret", raw)}).status_code == 200
    assert rc.post("/webhook", content=b"{}", headers={"x-hub-signature-256": "sha256=bad"}).status_code == 403
    assert rc.get("/events").status_code == 401
    settings.set_(db, "ig.relay_url", "http://relay.test")
    secret_store.put(db, "relay:shared_secret", "shared")
    secret_store.put(db, "ig:app_secret", "appsecret")
    db.commit()

    def bridge(req: httpx.Request):
        r = rc.get(req.url.raw_path.decode(), headers={"authorization": req.headers["authorization"]})
        return httpx.Response(r.status_code, content=r.content)
    res = webhooks.pull_relay(db, transport=httpx.MockTransport(bridge))
    db.commit()
    assert res["accepted"] == 1 and res["rejected_messaging"] == 0  # DM event never stored by relay
    assert db.query(Comment).one().via == "relay"
    assert webhooks.pull_relay(db, transport=httpx.MockTransport(bridge))["accepted"] == 0  # cursor advanced


def test_backup_restore_and_migration_roundtrip(cfg, db):
    from akgs import backup
    from akgs.db import SessionLocal
    from akgs.models import VoiceExample
    db.add(VoiceExample(comment_text="a", reply_text="Appreciate it", source="owner_correction"))
    secret_store.put(db, "ai:anthropic", "sk-ant-test")
    db.commit()
    z = backup.create_backup("manual")
    rep = backup.inspect_backup(z)
    assert rep["verify"]["ok"] and rep["verify"]["sha256_match"]
    db.add(VoiceExample(comment_text="b", reply_text="later", source="human_reply"))
    db.commit()
    db.close()
    backup.restore_backup(z)
    s = SessionLocal()
    assert s.query(VoiceExample).count() == 1
    assert secret_store.get(s, "ai:anthropic") == "sk-ant-test"
    s.close()
    bundle = backup.export_migration("correct horse battery")
    with pytest.raises(Exception):
        backup.import_migration(bundle, "wrong passphrase!!")
    assert backup.import_migration(bundle, "correct horse battery")["imported"]
    # corrupted backup is refused
    bad = z.with_name("akgs-real-bad-x.zip")
    bad.write_bytes(z.read_bytes()[:200])
    with pytest.raises(Exception):
        backup.restore_backup(bad)


def test_a_refused_upload_goes_through_the_link_and_is_posted_once(db, connected, meta, cfg, tmp_path, monkeypatch):
    """25 Dec 2026: rupload answered 400 "Request processing failed" three times to a good file."""
    import contextlib

    import httpx

    from akgs.ig import onelink, publish
    from akgs.ig.account import active_account, client_for
    from akgs.ig.graph import GraphError
    from akgs.media import delivery
    v = make_video(tmp_path / "ready.mp4", seconds=3)
    settings.set_(db, "autopilot.enabled", True)
    settings.set_(db, "publishing.mode", "approved_queue")
    links, bad, sent = [], [0], []

    def handler(request):
        if request.url.host == "rupload.facebook.com":
            request.read()
            return httpx.Response(400, json={"debug_info": {"retriable": False, "type": "ProcessingFailedError", "message": "Request processing failed"}})
        if request.url.path.endswith("/container1") and bad[0] and links:
            bad[0] -= 1
            return httpx.Response(200, json={"status_code": "ERROR", "status": "Error: 2207076"})
        r = meta.handler(request)
        if request.url.path.endswith("/media") and request.method == "POST":
            sent.append(meta.requests[-1][2])
        return r

    @contextlib.contextmanager
    def link(p, *a, **k):
        links.append(p.name)
        yield "https://x.lhr.life/v.mp4"
    monkeypatch.setattr(onelink, "public", link)
    a = LocalAsset(path=str(v), filename="ready.mp4", kind="video", ext=".mp4", size=v.stat().st_size, mtime=0, status="edit")
    db.add(a)
    db.flush()

    def go():
        i = PublishItem(asset_id=a.id, caption="Test", mode="approved_queue", approved_by_owner=True, user_tags=["insta360"])
        db.add(i)
        db.commit()
        c = client_for(db, active_account(db))
        c.http = httpx.Client(transport=httpx.MockTransport(handler))
        return i, publish.publish_item(db, i, agent_actions={"publish_approved"}, client=c, sleep=lambda s: None)
    i, r = go()
    assert r.get("published") and len(meta.published) == 1 and links == ["ready.mp4"] and i.status == "published"
    assert sent[-1]["video_url"] == "https://x.lhr.life/v.mp4" and "upload_type" not in sent[-1] and sent[-1]["caption"] == "Test" and "insta360" in sent[-1]["user_tags"]
    # Instagram cannot use the large copy: a 1080 one
    small, real = tmp_path / "small.mp4", delivery.ensure_api_ready
    small.write_bytes(v.read_bytes())
    monkeypatch.setattr(delivery, "ensure_api_ready", lambda p, d, name, *x, **k: (small, "smaller") if "1080" in name else real(p, d, name, *x, **k))
    links.clear()
    bad[0] = 1
    assert go()[1].get("published") and links == ["ready.mp4", "small.mp4"] and len(meta.published) == 2
    links.clear()
    bad[0] = 9
    with pytest.raises(GraphError, match="container ERROR"):
        go()
    assert len(links) == 2 and len(meta.published) == 2

    @contextlib.contextmanager
    def busy(*a, **k):
        raise onelink.NoLink("busy")
        yield
    monkeypatch.setattr(onelink, "public", busy)
    i, r = go()
    assert "blocked" in r and i.status == "pending" and len(meta.published) == 2


def test_publishing_modes(db, connected, meta, cfg, tmp_path):
    from akgs.ig import publish
    from akgs import policy
    folder = tmp_path / "publish"
    v = make_video(folder / "ready.mp4", seconds=3)
    f = WatchedFolder(path=str(folder), is_publish_folder=False)
    db.add(f)
    db.flush()
    a = LocalAsset(folder_id=f.id, path=str(v), filename="ready.mp4", kind="video", ext=".mp4", size=v.stat().st_size,
                   mtime=0, status="analyzed", scores={"quality": 0.9}, tags={})
    db.add(a)
    db.flush()
    item = PublishItem(asset_id=a.id, caption="Test\n#risingtalents #Bahrain #jdm", mode="approved_queue", approved_by_owner=True)
    db.add(item)
    settings.set_(db, "autopilot.enabled", True)
    db.commit()
    actions = {"publish_approved", "publish_autopilot", "publish_trial_reel"}
    with pytest.raises(policy.PolicyViolation):  # default = prepare only
        publish.publish_item(db, item, agent_actions=actions, sleep=lambda s: None)
    settings.set_(db, "publishing.mode", "approved_queue")
    res = publish.publish_item(db, item, agent_actions=actions, sleep=lambda s: None)
    assert res.get("published") and meta.published
    assert any("rupload" in r[1] for r in meta.requests)
    # restricted autopilot refuses files outside the designated publish folder
    item2 = PublishItem(asset_id=a.id, caption="x", mode="restricted_autopilot")
    db.add(item2)
    settings.set_(db, "publishing.mode", "restricted_autopilot")
    db.commit()
    r2 = publish.publish_item(db, item2, agent_actions=actions, sleep=lambda s: None)
    assert "blocked" in r2 and any("publish folder" in b for b in r2["blocked"])
    # trial reels need separate authorization
    item3 = PublishItem(asset_id=a.id, caption="x", mode="approved_queue", approved_by_owner=True, trial=True)
    db.add(item3)
    settings.set_(db, "publishing.mode", "approved_queue")
    db.commit()
    with pytest.raises(policy.PolicyViolation):
        publish.publish_item(db, item3, agent_actions=actions, sleep=lambda s: None)


def test_caption_format(db, cfg):
    from akgs.intel.content import assemble
    from akgs.models import Fact
    txt = assemble(db, "Late laps", "#jdm", {"camera": "Insta360 X5", "mount": "Ghost mount"})
    lines = txt.split("\n")
    assert lines[0] == "Late laps" and lines[1] == "ما شاء الله"
    assert lines[2] == "Camera: @insta360 #insta360x5" and lines[3] == "mount: @theghostmount"
    tags = lines[-1].split()
    assert len(tags) == 3 and "#risingtalents" in tags and "#Bahrain" in tags
    no_cam = assemble(db, "Late laps", "#jdm", {})
    assert "Camera" not in no_cam and "mount" not in no_cam  # only when verified for that clip
    _ = Fact


def test_api_contract_smoke_all_get_endpoints(client, db, connected):
    login(client)
    paths = ["/api/settings", "/api/policy", "/api/ai/providers", "/api/ai/costs", "/api/today", "/api/viral", "/api/media",
             "/api/assets", "/api/folders", "/api/publish-next", "/api/captions/history", "/api/dna", "/api/trial-reels",
             "/api/analytics?range=7d", "/api/analytics?range=all", "/api/calendar", "/api/comments", "/api/comments/stats",
             "/api/audience", "/api/audience/requests", "/api/voice", "/api/facts", "/api/chat", "/api/strategy", "/api/ideas",
             "/api/trends", "/api/competitors", "/api/experiments", "/api/events", "/api/sponsors", "/api/reports",
             "/api/publish-queue", "/api/activity", "/api/agents", "/api/jobs", "/api/schedules", "/api/health",
             "/api/security/events", "/api/backups", "/api/network", "/api/notifications", "/api/system", "/api/devices",
             "/api/setup/status", "/api/search?q=night gtr unpublished"]
    for p in paths:
        r = client.get(p)
        assert r.status_code == 200, (p, r.status_code, r.text[:300])
    assert client.post("/api/chat", json={"q": "What did you do today?"}).status_code == 200
    assert client.post("/api/jobs/run", json={"kind": "send_dm"}).status_code == 400


def test_path_traversal_blocked(client, cfg):
    login(client)
    for p in ["/api/files/cover/1/..%2F..%2Fmaster.key", "/api/reports/..%2Fmaster.key", "/api/backups/..%2Fakgs.db/download"]:
        assert client.get(p).status_code in (400, 404)
    r = client.post("/api/folders", json={"path": "/"})
    assert r.status_code == 400


def test_scheduler_threads_start_and_stop(cfg):
    from akgs.jobs import handlers  # noqa: F401
    from akgs.jobs.core import Scheduler
    s = Scheduler(workers=1, tick_s=0.2)
    s.start()
    time.sleep(1.5)
    assert s.running
    s.stop(timeout=5)
    assert not s.running


def test_fallback_without_ai_writes_no_words(db, cfg):
    """Owner rule 18 Dec 2026: with the AI down the app never writes words in public (only a mirrored emoji)."""
    from akgs.comments import reply, voice
    voice.ensure_seed(db)
    c = Comment(ig_comment_id="v0", text="Amazing shot bro", origin="live")
    db.add(c)
    db.flush()
    d = reply.fallback(db, c, {"intent": "compliment", "language": "en", "confidence": 0.8}, {})
    assert not d["should_reply"] and d["reply"] == ""
    e = Comment(ig_comment_id="v1", text="🔥", origin="live")
    db.add(e)
    db.flush()
    assert reply.fallback(db, e, {"intent": "emoji_reaction", "language": "en", "confidence": 0.8}, {})["reply"]


def test_migrations_work_when_data_path_needs_url_encoding(tmp_path):
    """Regression: Windows paths (C:\\...) and macOS "Application Support" are percent-encoded in
    str(engine.url); Alembic's ConfigParser used to reject the "%" and the app could not start."""
    from sqlalchemy import inspect

    from akgs.db import _make_engine
    from akgs.migrate import alembic_config, upgrade_to_head

    d = tmp_path / "Application Support" / "AK 100% Studio"
    d.mkdir(parents=True)
    engine = _make_engine(d / "akgs.db")
    try:
        upgrade_to_head(engine)
        assert "alembic_version" in inspect(engine).get_table_names()
        assert (d / "akgs.db").exists()
        url = alembic_config(engine).get_main_option("sqlalchemy.url")
        assert url == engine.url.render_as_string(hide_password=False)
    finally:
        engine.dispose()


def test_phone_qr_sign_in_is_one_time_and_lan_only(client):
    from fastapi.testclient import TestClient

    from .conftest import login

    login(client)
    r = client.post("/api/auth/pair")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["expires_in"] == 600
    code = (data["url"] or "").rsplit("/pair/", 1)[-1] if data["url"] else None
    if not code:  # no LAN address in this environment: create one directly through the same endpoint
        import akgs.api.routes_auth as ra
        code = "x" * 32
        with ra._pair_lock:
            ra._pair_codes[ra._pair_hash(code)] = __import__("time").monotonic() + 600

    app = client.app
    with TestClient(app, client=("8.8.8.8", 40000)) as public:  # internet address: refused
        assert public.post("/api/auth/pair/redeem", json={"token": code}).status_code == 403
    with TestClient(app, client=("192.168.1.44", 40001)) as phone:
        r = phone.post("/api/auth/pair/redeem", json={"token": code, "device_name": "iPhone"})
        assert r.status_code == 200, r.text
        assert phone.get("/api/auth/state").json()["logged_in"] is True
        again = phone.post("/api/auth/pair/redeem", json={"token": code})  # one-time
        assert again.status_code == 400
        assert "expired" in again.json()["detail"]


def test_oauth_redirect_defaults_to_localhost_over_plain_http(client):
    """Meta allows http://localhost redirects in Development mode; an https://127.0.0.1 or LAN redirect saved
    earlier (or from a phone) can't be reached by the plain-http server, so it falls back to localhost."""
    from .conftest import login

    login(client)
    port = client.get("/api/network").json()["port"]
    want = f"http://localhost:{port}/api/ig/oauth/callback"
    for saved in ("", f"https://127.0.0.1:{port}/api/ig/oauth/callback", f"https://192.168.1.20:{port}/api/ig/oauth/callback"):
        r = client.post("/api/setup/meta-app", json={"app_id": "1234567890123456", "app_secret": "s3cret-value",
                                                     "login_type": "facebook", "redirect_uri": saved})
        assert r.status_code == 200, r.text
        st = client.get("/api/setup/status").json()
        assert st["redirect_uri"] == want and st["app_id"] == "1234567890123456" and st["app_secret_saved"] and st["meta_app"]
        start = client.get("/api/ig/oauth/start").json()
        assert "redirect_uri=" + __import__("urllib.parse").parse.quote(want, safe="") in start["url"]
    # a non-numeric App ID gets a clear message, not a validation dump
    bad = client.post("/api/setup/meta-app", json={"app_id": "AK Growth Studio", "login_type": "facebook"})
    assert bad.status_code == 400 and "number" in bad.json()["detail"]


def test_profile_fields_match_the_login_type():
    """Regression (owner's first real connection): Facebook Login's IG User node has no `account_type`."""
    from akgs.ig.graph import GraphClient

    seen = {}
    for lt in ("facebook", "instagram"):
        c = GraphClient("tok", login_type=lt)
        c.get = lambda path, fields=None, **kw: seen.__setitem__(lt, fields) or {}
        c.me("17840000000000000")
    assert "account_type" not in seen["facebook"].split(",")
    assert "account_type" in seen["instagram"].split(",")
    assert "followers_count" in seen["facebook"] and "media_count" in seen["facebook"]


def test_account_totals_use_exact_windows_not_metas_two_day_default(db, connected, meta, client):
    """Regression (owner: "Account views 1.6M is wrong"): without since/until Meta returns a 2-day total.
    Totals are now requested per window and shown for the matching Analytics range."""
    from akgs.ig import sync
    from akgs.models import MetricSnapshot

    from .conftest import login

    r = sync.account_snapshot(db)
    db.commit()
    assert r["views"] == "ok"
    totals = [c for c in meta.user_insight_calls if c.get("metric_type") == "total_value"]
    assert totals and all(c.get("since") and c.get("until") for c in totals)
    assert {round((int(c["until"]) - int(c["since"])) / 86400) for c in totals} == {1, 7, 14, 30}
    series = [c for c in meta.user_insight_calls if c.get("metric_type") != "total_value"]
    assert series and all(c.get("since") for c in series)  # 30-day daily series, not the 2-day default
    assert not db.query(MetricSnapshot).filter_by(metric="views", period="day").count()

    login(client)
    for rng, want in (("7d", 7000), ("30d", 30000), ("today", 1000)):
        views = client.get(f"/api/analytics?range={rng}").json()["daily"]["views"]
        assert views["total_in_range"] == want, (rng, views)
    for rng, want in (("yesterday", 1000), ("90d", 90000)):  # 2.0.17: exact Bahrain yesterday; 90 d = 3 x 30-day windows
        assert client.get(f"/api/analytics?range={rng}").json()["daily"]["views"]["total_in_range"] == want, rng
    r90 = client.get("/api/analytics?range=90d").json()["daily"]["reach"]
    assert r90["total_in_range"] is None and "30 days" in r90["note"]  # unique people are never added up
    assert client.get("/api/analytics?range=all").json()["daily"]["views"]["total_in_range"] is None
    reach = client.get("/api/analytics?range=7d").json()["daily"]["reach"]
    assert reach["total_in_range"] == 7000  # Instagram's unique total for the window, never a sum of days
    assert len(reach["series"]) == 2
