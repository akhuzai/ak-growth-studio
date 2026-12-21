"""2.0.46 cross-post: Reels the owner posts on Instagram -> his YouTube (Shorts) and TikTok. All network MOCKED."""
from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from akgs import settings
from akgs.crosspost import core as xp
from akgs.crosspost import tiktok, uploadpost, youtube
from akgs.jobs import handlers  # noqa: F401  (registers the job handlers)
from akgs.models import IGAccount, Job, LocalAsset, Media, Notification, utcnow
from akgs.security.core import secret_store

from .conftest import login


def _acct(db):
    a = db.query(IGAccount).first()
    if not a:
        a = IGAccount(ig_user_id="u-x", username="akhuzai", login_type="facebook", token_secret_name="t")
        db.add(a)
        db.flush()
    return a


def _reel(db, tmp_path, *, ig="m-x1", hours=1.0, caption="Night pull GT3 RS at BIC\nwhat a sound #porsche #gt3rs",
          music=False, trial=False, story=False, cached=True, duration=12.0):
    m = Media(ig_media_id=ig, account_id=_acct(db).id, media_type="VIDEO", media_product_type="STORY" if story else "REELS",
              caption=caption, is_story=story, is_trial=trial, timestamp=utcnow() - timedelta(hours=hours),
              permalink=f"https://www.instagram.com/reel/{ig.upper()}/", shortcode=ig.upper(),
              audio_type="MUSIC" if music else "ORIGINAL_SOUND", origin="new")
    if cached:
        f = tmp_path / f"{ig}.mp4"
        f.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"x" * 2000)
        m.local_cache_path = str(f)
        m.features = {"probe": {"duration": duration, "width": 1080, "height": 1920}}
    db.add(m)
    db.flush()
    return m


def _switch_on(db, since_hours=2.0, youtube_on=True, tiktok_on=True):
    settings.set_(db, "autopilot.enabled", True)
    settings.set_(db, xp.K_ENABLED, True)
    settings.set_(db, xp.K_SINCE, (utcnow() - timedelta(hours=since_hours)).isoformat(timespec="seconds"))
    settings.set_(db, xp.K_YT, youtube_on)
    settings.set_(db, xp.K_TT, tiktok_on)
    settings.set_(db, xp.K_DELAY, 15)


def _yt_connected(db):
    secret_store.put(db, youtube.S_ID, "123-abc.apps.googleusercontent.com")
    secret_store.put(db, youtube.S_SECRET, "GOCSPX-secretsecret")
    secret_store.put(db, youtube.S_REFRESH, "1//refresh")
    secret_store.put(db, youtube.S_ACCESS, json.dumps({"token": "ya29.token", "exp": time.time() + 3000}))
    settings.set_(db, xp.K_YT_CHANNEL, {"id": "UC1", "title": "AKHUZAI", "uploads": "UU1"})


def _tt_connected(db):
    secret_store.put(db, tiktok.S_KEY, "awkeyabcdef123")
    secret_store.put(db, tiktok.S_SECRET, "tiktoksecret0123456789")
    secret_store.put(db, tiktok.S_REFRESH, "rft.refresh")
    secret_store.put(db, tiktok.S_ACCESS, json.dumps({"token": "act.token", "exp": time.time() + 80000}))
    settings.set_(db, xp.K_TT_ACCOUNT, {"open_id": "o1", "display_name": "akhuzai"})


class Net:
    """Records requests; routes by host/path to small handlers."""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req)
        for (method, pattern), fn in self.routes.items():
            if req.method == method and re.search(pattern, str(req.url)):
                return fn(req)
        return httpx.Response(404, json={"error": f"unmocked {req.method} {req.url}"})

    def transport(self):
        return httpx.MockTransport(self)


# --------------------------------------------------------------------------- scan
def test_scan_queues_only_new_reels_and_holds_music(db, tmp_path):
    _switch_on(db)
    _yt_connected(db)
    _tt_connected(db)
    new = _reel(db, tmp_path, ig="m-new", hours=1)
    old = _reel(db, tmp_path, ig="m-old", hours=5)          # before the switch was turned on
    fresh = _reel(db, tmp_path, ig="m-fresh", hours=0.1)     # inside the 15-minute wait
    trial = _reel(db, tmp_path, ig="m-trial", hours=1, trial=True)
    story = _reel(db, tmp_path, ig="m-story", hours=1, story=True)
    music = _reel(db, tmp_path, ig="m-music", hours=1, music=True)
    db.commit()
    out = xp.scan(db)
    db.commit()
    assert out["queued"] == 2 and out["held"] == 2
    assert xp.get_ps(new, "youtube")["status"] == "queued" and xp.get_ps(new, "tiktok")["status"] == "queued"
    for m in (old, fresh, trial, story):
        assert xp.get_ps(m, "youtube") == {} and xp.get_ps(m, "tiktok") == {}
    assert xp.get_ps(music, "youtube")["status"] == "held"
    keys = {j.dedupe_key for j in db.query(Job).filter(Job.kind == "crosspost_upload")}
    assert keys == {f"xpost:{new.id}:youtube", f"xpost:{new.id}:tiktok"}
    # a second scan does nothing new (idempotent)
    assert xp.scan(db)["queued"] == 0
    assert db.query(Notification).filter(Notification.kind == "crosspost_held").count() == 2


def test_switching_on_starts_from_now(db, tmp_path):
    xp.turn_on(db, True)
    since = settings.get(db, xp.K_SINCE)
    assert since and abs((utcnow() - xp._since(db)).total_seconds()) < 5
    xp.turn_on(db, True)  # already on: 'since' is kept
    assert settings.get(db, xp.K_SINCE) == since


# --------------------------------------------------------------------------- YouTube
def test_youtube_upload_metadata_and_idempotent(db, tmp_path):
    _switch_on(db, tiktok_on=False)
    _yt_connected(db)
    m = _reel(db, tmp_path, ig="m-yt")
    db.commit()
    seen = {}

    def init(req):
        seen["meta"] = json.loads(req.content)
        seen["init_q"] = parse_qs(urlparse(str(req.url)).query)
        return httpx.Response(200, headers={"location": "https://upload.example/session/1"})

    def put(req):
        seen["bytes"] = len(req.read())
        return httpx.Response(200, json={"id": "vid123"})

    net = Net({("POST", r"upload/youtube/v3/videos"): init, ("PUT", r"upload\.example/session/1"): put})
    res = xp.upload(db, m.id, "youtube", transport=net.transport())
    db.commit()
    assert res["status"] == "published" and res["url"] == "https://youtube.com/shorts/vid123"
    sn, st = seen["meta"]["snippet"], seen["meta"]["status"]
    assert sn["title"] == "Night pull GT3 RS at BIC | Porsche"  # gt3rs is already in the title and sn["categoryId"] == "2"
    assert sn["tags"] == ["porsche", "gt3rs"]
    assert "instagram.com/reel/M-YT" in sn["description"] and "#Shorts" in sn["description"]
    assert st == {"privacyStatus": "public", "selfDeclaredMadeForKids": False}
    assert seen["init_q"]["uploadType"] == ["resumable"] and seen["init_q"]["notifySubscribers"] == ["true"]
    assert seen["bytes"] == Path(m.local_cache_path).stat().st_size
    n = len(net.calls)
    again = xp.upload(db, m.id, "youtube", transport=net.transport())
    assert again["already"] == "published" and len(net.calls) == n  # never uploads twice


def test_youtube_interrupted_upload_is_found_not_reuploaded(db, tmp_path):
    _switch_on(db, tiktok_on=False)
    _yt_connected(db)
    m = _reel(db, tmp_path, ig="m-int")
    xp.set_ps(db, m, "youtube", status="uploading", attempts=1)
    f = dict(m.features)
    f["crosspost"]["youtube"]["at"] = (utcnow() - timedelta(hours=3)).isoformat(timespec="seconds")
    m.features = f
    db.commit()
    net = Net({("GET", r"youtube/v3/playlistItems"): lambda r: httpx.Response(200, json={"items": [
        {"snippet": {"description": "x\nInstagram: https://www.instagram.com/reel/M-INT/", "resourceId": {"videoId": "v9"}}}]})})
    res = xp.upload(db, m.id, "youtube", transport=net.transport())
    assert res["status"] == "published" and res["remote_id"] == "v9"
    assert not any("upload/youtube" in str(c.url) for c in net.calls)


def test_youtube_quota_error_retries_later(db, tmp_path):
    _switch_on(db, tiktok_on=False)
    _yt_connected(db)
    m = _reel(db, tmp_path, ig="m-q")
    db.commit()
    net = Net({("POST", r"upload/youtube/v3/videos"): lambda r: httpx.Response(
        403, json={"error": {"message": "quota", "errors": [{"reason": "quotaExceeded"}]}})})
    with pytest.raises(xp.PublishError) as e:
        xp.upload(db, m.id, "youtube", transport=net.transport())
    assert e.value.retry and e.value.delay_s >= 3600
    assert xp.get_ps(m, "youtube")["status"] == "queued"


def test_youtube_expired_refresh_token_asks_to_reconnect(db, tmp_path):
    _switch_on(db, tiktok_on=False)
    _yt_connected(db)
    secret_store.put(db, youtube.S_ACCESS, json.dumps({"token": "old", "exp": 0}))
    m = _reel(db, tmp_path, ig="m-exp")
    db.commit()
    net = Net({("POST", r"oauth2\.googleapis\.com/token"): lambda r: httpx.Response(400, json={"error": "invalid_grant"})})
    with pytest.raises(xp.Gate):
        xp.upload(db, m.id, "youtube", transport=net.transport())
    assert not youtube.connected(db)
    assert db.query(Notification).filter(Notification.kind == "crosspost_disconnected").count() == 1


# --------------------------------------------------------------------------- TikTok
def test_tiktok_inbox_upload_chunks_and_status(db, tmp_path, monkeypatch):
    monkeypatch.setattr(tiktok, "POLL_SLEEP", 0)
    monkeypatch.setattr(tiktok, "SINGLE_MAX", 1000)
    monkeypatch.setattr(tiktok, "CHUNK", 900)
    _switch_on(db, youtube_on=False)
    _tt_connected(db)
    m = _reel(db, tmp_path, ig="m-tt")  # 2012 bytes -> chunk 900, count 2 (last part takes the rest)
    db.commit()
    seen = {"ranges": []}

    def init(req):
        seen["init"] = json.loads(req.content)
        return httpx.Response(200, json={"data": {"publish_id": "v_inbox_file~1", "upload_url": "https://up.tiktok.example/u"},
                                         "error": {"code": "ok"}})

    def put(req):
        seen["ranges"].append(req.headers["content-range"])
        return httpx.Response(206 if len(seen["ranges"]) == 1 else 201)

    net = Net({("POST", r"inbox/video/init"): init, ("PUT", r"up\.tiktok\.example"): put,
               ("POST", r"status/fetch"): lambda r: httpx.Response(200, json={"data": {"status": "SEND_TO_USER_INBOX"},
                                                                                "error": {"code": "ok"}})})
    res = xp.upload(db, m.id, "tiktok", transport=net.transport())
    db.commit()
    size = Path(m.local_cache_path).stat().st_size
    assert seen["init"]["source_info"] == {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": 900,
                                           "total_chunk_count": size // 900}
    assert seen["ranges"] == [f"bytes 0-899/{size}", f"bytes 900-{size - 1}/{size}"]
    assert res["status"] == "in_tiktok_inbox"
    assert db.query(Notification).filter(Notification.kind == "crosspost_tiktok_inbox").count() == 1


def test_tiktok_pkce_challenge_is_hex_sha256(db):
    secret_store.put(db, tiktok.S_KEY, "awkeyabcdef123")
    secret_store.put(db, tiktok.S_SECRET, "tiktoksecret0123456789")
    url = tiktok.start(db)
    q = parse_qs(urlparse(url).query)
    verifier = json.loads(secret_store.get(db, tiktok.S_PENDING))["verifier"]
    assert q["code_challenge"] == [hashlib.sha256(verifier.encode()).hexdigest()]
    assert q["code_challenge_method"] == ["S256"] and q["scope"] == ["user.info.basic,video.upload"]
    assert q["redirect_uri"][0].startswith("http://127.0.0.1:") and q["redirect_uri"][0].endswith("/api/crosspost/tiktok/callback/")


def test_tiktok_too_many_drafts_waits(db, tmp_path):
    _switch_on(db, youtube_on=False)
    _tt_connected(db)
    m = _reel(db, tmp_path, ig="m-spam")
    db.commit()
    net = Net({("POST", r"inbox/video/init"): lambda r: httpx.Response(
        403, json={"error": {"code": "spam_risk_too_many_pending_share", "message": "too many"}})})
    with pytest.raises(xp.PublishError) as e:
        xp.upload(db, m.id, "tiktok", transport=net.transport())
    assert e.value.retry and e.value.delay_s == 6 * 3600


# --------------------------------------------------------------------------- the file
def test_library_original_only_when_same_cut(db, tmp_path):
    m = _reel(db, tmp_path, ig="m-lib", duration=12.0)
    orig = tmp_path / "IMG_0001.MOV"
    orig.write_bytes(b"orig" * 100)
    a = LocalAsset(path=str(orig), filename=orig.name, kind="video", ext=".mov", size=400, mtime=time.time(),
                   status="analyzed", probe={"duration": 12.3, "width": 2160, "height": 3840})
    db.add(a)
    db.flush()
    m.local_asset_id = a.id
    path, source, _ = xp.source_file(db, m)
    assert source == "library_original" and path == orig
    a.probe = {"duration": 15.0, "width": 2160, "height": 3840}   # a longer cut: not the same video
    db.flush()
    assert xp.source_file(db, m)[1] == "instagram_copy"
    a.probe = {"duration": 12.0, "width": 3840, "height": 2160}   # landscape original of a vertical Reel
    db.flush()
    assert xp.source_file(db, m)[1] == "instagram_copy"


def test_music_reel_without_file_uses_library_only_when_owner_presses_post(db, tmp_path):
    _switch_on(db, tiktok_on=False)
    _yt_connected(db)
    m = _reel(db, tmp_path, ig="m-mus", music=True, cached=False)
    orig = tmp_path / "edit.mp4"
    orig.write_bytes(b"e" * 500)
    a = LocalAsset(path=str(orig), filename=orig.name, kind="video", ext=".mp4", size=500, mtime=time.time(),
                   status="analyzed", probe={"duration": 10.0, "width": 1080, "height": 1920})
    db.add(a)
    db.flush()
    m.local_asset_id = a.id
    db.commit()

    class NoFileClient:
        def get_media(self, mid, fields=None):
            return {"id": mid, "media_type": "VIDEO", "media_audio_type": "MUSIC"}  # no media_url (licensed music)

    with pytest.raises(xp.NoFile):
        xp.source_file(db, m, client=NoFileClient())
    net = Net({("POST", r"upload/youtube/v3/videos"): lambda r: httpx.Response(200, headers={"location": "https://upload.example/s"}),
               ("PUT", r"upload\.example/s"): lambda r: httpx.Response(200, json={"id": "vm"})})
    res = xp.upload(db, m.id, "youtube", force=True, client=NoFileClient(), transport=net.transport())
    assert res["status"] == "published" and res["source"] == "library_original"


def test_gate_respects_autopilot_and_switches(db, tmp_path):
    _switch_on(db)
    _yt_connected(db)
    xp.gate(db, "youtube")
    settings.set_(db, "autopilot.enabled", False)
    with pytest.raises(xp.Gate, match="AUTOPILOT"):
        xp.gate(db, "youtube")
    xp.gate(db, "youtube", manual=True)  # the owner pressing Post on one Reel still works
    with pytest.raises(xp.Gate, match="not connected"):
        xp.gate(db, "tiktok", manual=True)


def test_upload_job_runs_through_policy_and_agent(db, tmp_path):
    from akgs.jobs.core import enqueue, run_job
    _switch_on(db, tiktok_on=False)
    _yt_connected(db)
    m = _reel(db, tmp_path, ig="m-job")
    db.commit()
    net = Net({("POST", r"upload/youtube/v3/videos"): lambda r: httpx.Response(200, headers={"location": "https://upload.example/j"}),
               ("PUT", r"upload\.example/j"): lambda r: httpx.Response(200, json={"id": "vj"})})
    xp.TRANSPORT = net.transport()
    try:
        j = enqueue(db, "crosspost_upload", {"media_id": m.id, "platform": "youtube"}, dedupe_key=f"xpost:{m.id}:youtube")
        assert j.agent == "crossposter"
        db.commit()
        assert run_job(j.id) == "done"
    finally:
        xp.TRANSPORT = None
    db.expire_all()
    assert xp.get_ps(db.get(Media, m.id), "youtube")["status"] == "published"


# --------------------------------------------------------------------------- Upload-Post
def test_uploadpost_idempotency_key_fields_and_status(db, tmp_path):
    _switch_on(db, youtube_on=False)
    settings.set_(db, xp.K_TT_VIA, "upload_post")
    uploadpost.set_key(db, "up_live_key_0123456789", "akhuzai")
    m = _reel(db, tmp_path, ig="m-up")
    db.commit()
    seen = {}

    def upload(req):
        seen["idem"] = req.headers.get("idempotency-key")
        seen["auth"] = req.headers.get("authorization")
        seen["body"] = req.read()
        return httpx.Response(200, json={"success": True, "request_id": "akgs-xpost-m-up-tiktok"})

    net = Net({("POST", r"api\.upload-post\.com/api/upload$"): upload,
               ("GET", r"upload-status"): lambda r: httpx.Response(200, json={
                   "status": "completed", "results": {"tiktok": {"status": "success", "url": "https://www.tiktok.com/@akhuzai/video/1"}}})})
    res = xp.upload(db, m.id, "tiktok", transport=net.transport())
    assert res["status"] == "processing"
    assert seen["idem"] == "akgs-xpost-m-up-tiktok" and seen["auth"] == "Apikey up_live_key_0123456789"
    assert b'name="platform[]"' in seen["body"] and b"tiktok" in seen["body"] and b'name="tiktok_title"' in seen["body"]
    # the scan / next run looks it up instead of uploading again
    done = xp.upload(db, m.id, "tiktok", transport=net.transport())
    assert done["status"] == "published" and done["url"].endswith("/video/1")
    assert sum(1 for c in net.calls if str(c.url).endswith("/api/upload")) == 1


# --------------------------------------------------------------------------- API + safety
def test_api_flow_never_returns_secrets_and_checks_oauth_state(client):
    login(client)
    r = client.post("/api/crosspost/settings", json={"enabled": True, "delay_min": 20, "music": "skip"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["enabled"] and d["since"] and d["settings"]["crosspost_delay_min"] == 20
    assert client.post("/api/crosspost/settings", json={"music": "maybe"}).status_code == 400
    assert client.post("/api/crosspost/settings", json={"dm": True}).status_code == 400
    r = client.post("/api/crosspost/youtube/client", json={"client_id": "1-x.apps.googleusercontent.com",
                                                           "client_secret": "GOCSPX-verysecret"})
    assert r.status_code == 200 and r.json()["has_client"] and not r.json()["connected"]
    url = client.post("/api/crosspost/youtube/connect").json()["url"]
    q = parse_qs(urlparse(url).query)
    assert url.startswith("https://accounts.google.com/") and q["code_challenge_method"] == ["S256"]
    assert q["access_type"] == ["offline"] and "youtube.upload" in q["scope"][0]
    assert q["redirect_uri"][0].endswith("/api/crosspost/youtube/callback")
    bad = client.get("/api/crosspost/youtube/callback", params={"code": "c", "state": "forged"})
    assert bad.status_code == 400 and "not connected" in bad.text
    body = client.get("/api/crosspost").text
    assert "GOCSPX" not in body and "verysecret" not in body
    assert client.get("/api/crosspost/youtube/callback").status_code == 400  # public, but needs a code


def test_api_requires_login(client):
    assert client.get("/api/crosspost").status_code == 401
    assert client.post("/api/crosspost/settings", json={"enabled": True}).status_code in (401, 403)


def test_crosspost_code_has_no_dm_paths():
    from akgs.hotpatch import DM_RE
    root = Path(xp.__file__).parent
    files = list(root.glob("*.py")) + [root.parent / "api" / "routes_crosspost.py"]
    for f in files:
        assert not DM_RE.search(f.read_text()), f.name


def test_reel_deleted_on_instagram_is_never_uploaded(db, tmp_path):
    _switch_on(db, tiktok_on=False)
    _yt_connected(db)
    m = _reel(db, tmp_path, ig="m-gone")
    m.features = {**m.features, "deleted_on_instagram": True}
    db.commit()
    with pytest.raises(ValueError, match="no longer exists"):
        xp.send_now(db, m.id, "youtube")
    net = Net({})
    res = xp.upload(db, m.id, "youtube", force=True, transport=net.transport())
    assert "skipped" in res and xp.get_ps(m, "youtube")["status"] == "skipped" and not net.calls
    assert xp.item(db, m)["deleted"] is True


def test_instagram_says_reel_is_gone_marks_skipped_not_retry(db, tmp_path):
    from akgs.ig.graph import GraphError
    _switch_on(db, tiktok_on=False)
    _yt_connected(db)
    m = _reel(db, tmp_path, ig="m-gone2", cached=False)
    db.commit()

    class GoneClient:
        def get_media(self, mid, fields=None):
            raise GraphError("Unsupported get request. Object with ID '1' does not exist, cannot be loaded due to missing permissions")

    res = xp.upload(db, m.id, "youtube", force=True, client=GoneClient(), transport=Net({}).transport())
    assert "skipped" in res and xp.get_ps(m, "youtube")["status"] == "skipped"

    class FlakyClient:
        def get_media(self, mid, fields=None):
            raise GraphError("Service temporarily unavailable", status=503)

    m2 = _reel(db, tmp_path, ig="m-flaky", cached=False)
    db.commit()
    with pytest.raises(xp.PublishError) as e:
        xp.upload(db, m2.id, "youtube", force=True, client=FlakyClient(), transport=Net({}).transport())
    assert e.value.retry


def test_titles_follow_youtube_rules_and_overrides_win(db, tmp_path):
    m = _reel(db, tmp_path, ig="m-cap", caption="R35 🔥\n\nما شاء الله\n\nCamera: @insta360 #insta360x6\nMount: @theghostmount"
              "\n\n#risingtalents #GTR35 #Bahrain #insta360")
    c = xp.captions(db, m)
    assert c["title"] == "R35 🔥 | GTR35 · Bahrain"          # own hashtags as words, gear/program tags left out
    assert "@" not in c["youtube_description"] and "Camera: insta360" in c["youtube_description"]
    assert "#GTR35 #Bahrain #Shorts" in c["youtube_description"] and "#risingtalents" not in c["youtube_description"]
    assert "instagram.com/reel/M-CAP" in c["youtube_description"] and len(c["tags"]) <= 8
    xp.set_meta(db, m, "Nissan GT-R R35 🔥 | Bahrain International Circuit", None)
    assert xp.captions(db, m)["title"] == "Nissan GT-R R35 🔥 | Bahrain International Circuit"
    xp.set_meta(db, m, None, "Owner text only")
    d = xp.captions(db, m)["youtube_description"]
    assert d.startswith("Owner text only") and "instagram.com/reel/M-CAP" in d  # the link that finds it again stays


def test_backfill_upload_does_not_notify_subscribers(db, tmp_path):
    _switch_on(db, tiktok_on=False)
    _yt_connected(db)
    m = _reel(db, tmp_path, ig="m-old1", hours=200)
    db.commit()
    seen = {}
    net = Net({("POST", r"upload/youtube/v3/videos"): lambda r: (seen.setdefault("q", parse_qs(urlparse(str(r.url)).query)),
                                                                  httpx.Response(200, headers={"location": "https://upload.example/b"}))[1],
               ("PUT", r"upload\.example/b"): lambda r: httpx.Response(200, json={"id": "vb"})})
    xp.upload(db, m.id, "youtube", force=True, transport=net.transport())
    assert seen["q"]["notifySubscribers"] == ["false"]


def test_refresh_titles_of_posted_shorts(db, tmp_path):
    _switch_on(db, tiktok_on=False)
    _yt_connected(db)
    m = _reel(db, tmp_path, ig="m-ref", caption="R35 🔥\n#GTR35 #Bahrain")
    xp.set_ps(db, m, "youtube", status="published", remote_id="vr1", url="https://youtube.com/shorts/vr1")
    db.commit()
    with pytest.raises(xp.NotConnected):          # connected before the edit permission existed
        xp.refresh_youtube_meta(db, transport=Net({}).transport())
    ch = dict(settings.get(db, xp.K_YT_CHANNEL))
    ch["scopes"] = list(youtube.SCOPES)
    settings.set_(db, xp.K_YT_CHANNEL, ch)
    sent = []

    def upd(req):
        sent.append(json.loads(req.content))
        return httpx.Response(200, json={"id": "vr1"})

    net = Net({("PUT", r"youtube/v3/videos\?part=snippet"): upd})
    out = xp.refresh_youtube_meta(db, transport=net.transport())
    assert out["updated"] == 1 and sent[0]["id"] == "vr1" and sent[0]["snippet"]["title"] == "R35 🔥 | GTR35 · Bahrain"
    assert sent[0]["snippet"]["categoryId"] == "2"
    again = xp.refresh_youtube_meta(db, transport=net.transport())
    assert again["updated"] == 0 and again["unchanged"] == 1 and len(sent) == 1   # unchanged text is not sent again


def test_backfill_sends_most_liked_older_reels_quietly_each_day(db, tmp_path):
    _switch_on(db, tiktok_on=False)
    _yt_connected(db)
    ch = dict(settings.get(db, xp.K_YT_CHANNEL)); ch["stats"] = {"subscribers": 1, "at": time.time()}
    settings.set_(db, xp.K_YT_CHANNEL, ch)
    settings.set_(db, xp.K_BACKFILL, 2)
    from akgs.crosspost import inventory as yinv   # 2.0.47: older Reels go out only after the channel was read
    yinv.save({"at": yinv.iso_utc(utcnow()), "full_at": yinv.iso_utc(utcnow()), "recent_at": yinv.iso_utc(utcnow()), "videos": []})
    a = _reel(db, tmp_path, ig="m-a", hours=400); a.like_count = 900
    b = _reel(db, tmp_path, ig="m-b", hours=500); b.like_count = 5000
    c = _reel(db, tmp_path, ig="m-c", hours=600); c.like_count = 100
    d = _reel(db, tmp_path, ig="m-d", hours=700, music=True); d.like_count = 99999
    e = _reel(db, tmp_path, ig="m-e", hours=800); e.like_count = 80000
    e.features = {**e.features, "deleted_on_instagram": True}
    db.commit()
    out = xp.scan(db)
    assert out["backfill"] == 2
    assert xp.get_ps(b, "youtube")["status"] == "queued" and xp.get_ps(a, "youtube")["status"] == "queued"
    assert xp.get_ps(c, "youtube") == {} and xp.get_ps(d, "youtube") == {} and xp.get_ps(e, "youtube") == {}
    assert xp.scan(db)["backfill"] == 0          # today's 2 are used
    seen = {}
    net = Net({("POST", r"upload/youtube/v3/videos"): lambda r: (seen.setdefault("q", parse_qs(urlparse(str(r.url)).query)),
                                                                  httpx.Response(200, headers={"location": "https://upload.example/f"}))[1],
               ("PUT", r"upload\.example/f"): lambda r: httpx.Response(200, json={"id": "vf"})})
    xp.upload(db, b.id, "youtube", transport=net.transport())
    assert seen["q"]["notifySubscribers"] == ["false"]


def test_long_video_from_most_liked_reels_with_chapters(db, tmp_path):
    from akgs.config import get_config
    from akgs.crosspost import compile as xc
    from akgs.media import probe as P
    from .conftest import make_video
    _switch_on(db, tiktok_on=False)
    _yt_connected(db)
    for i, likes in enumerate([500, 900, 100]):
        m = _reel(db, tmp_path, ig=f"m-c{i}", hours=24 * (i + 1), caption=f"Car {i} 🔥\n@insta360\n#Car{i} #insta360x6")
        m.local_cache_path = str(make_video(tmp_path / f"c{i}.mp4", seconds=4, size="320x568"))
        m.like_count = likes
    gone = _reel(db, tmp_path, ig="m-gone3", hours=30)
    gone.local_cache_path = str(make_video(tmp_path / "g.mp4", seconds=4, size="320x568"))
    gone.features = {"deleted_on_instagram": True}
    gone.like_count = 99999
    mus = _reel(db, tmp_path, ig="m-mus3", hours=30, music=True)
    mus.local_cache_path = str(make_video(tmp_path / "mu.mp4", seconds=4, size="320x568", tone=False))
    mus.like_count = 99998
    db.commit()
    seen = {}

    def init(req):
        seen["meta"] = json.loads(req.content)
        seen["q"] = parse_qs(urlparse(str(req.url)).query)
        return httpx.Response(200, headers={"location": "https://upload.example/long"})

    net = Net({("POST", r"upload/youtube/v3/videos"): init,
               ("PUT", r"upload\.example/long"): lambda r: httpx.Response(200, json={"id": "LONG1"})})
    rec = xc.make(db, days=30, target=60, min_seconds=5, transport=net.transport())
    assert rec["clips"] == 3 and rec["url"] == "https://youtu.be/LONG1"
    desc = seen["meta"]["snippet"]["description"]
    assert "00:00 Car 1 🔥" in desc and "00:04 Car 0 🔥" in desc and "00:08 Car 2 🔥" in desc   # most liked first
    assert "@" not in desc.split("Instagram:")[0] and "#insta360x6" not in desc
    assert seen["q"]["notifySubscribers"] == ["true"]
    out = get_config().sub("compilations") / "compilation_latest.mp4"
    pr = P.summarize_probe(P.ffprobe(out))
    assert abs(pr["duration"] - 12) < 0.6 and pr["width"] == 1080 and pr["height"] == 1920
    assert settings.get(db, xc.K_COMPILES)[0]["video_id"] == "LONG1"
    short = xc.make(db, days=30, target=60, transport=net.transport())     # 12 s is too short for a long video
    assert "skipped" in short


def test_titles_readable_tags_and_emoji_only_captions(db, tmp_path):
    from akgs.crosspost.core import _pretty_tag
    assert _pretty_tag("PorscheGT2rs") == "Porsche GT2 RS" and _pretty_tag("BMWM2") == "BMW M2"
    assert _pretty_tag("porschegt") == "Porsche GT" and _pretty_tag("488Pista") == "488 Pista"
    assert _pretty_tag("AudiR8") == "Audi R8" and _pretty_tag("Bahrain") == "Bahrain"
    m = _reel(db, tmp_path, ig="m-t1", caption="GT2 RS, A beast with a fiery soul🔥\n#PorscheGT2rs #GT2rs #PorscheGT2 #GT2")
    assert xp.captions(db, m)["title"] == "GT2 RS, A beast with a fiery soul🔥 | Porsche GT2 RS"
    m2 = _reel(db, tmp_path, ig="m-t2", caption="🔥🔥🔥 ما شاء الله\n#AudiR8 #Bahrain #insta360x6 #risingtalents")
    assert xp.captions(db, m2)["title"] == "Audi R8 · Bahrain 🔥🔥"
    m3 = _reel(db, tmp_path, ig="m-t3", caption="Volume up to the Titanium 😍🔊\n#gt #porsche #rs #porschegt")
    assert xp.captions(db, m3)["title"] == "Volume up to the Titanium 😍🔊 | Porsche"
    m4 = _reel(db, tmp_path, ig="m-t4", caption="🔥🔥")            # nothing to go on: his caption as it is
    assert xp.captions(db, m4)["title"] == "🔥🔥"
    from akgs.models import Fact
    db.add(Fact(key="car", value="Nissan GT-R R35", scope="media", media_id=m4.id, verified=True))
    db.flush()
    assert xp.captions(db, m4)["title"] == "Nissan GT-R R35 🔥🔥"


def test_child_safety_hold_until_owner_checks(db, tmp_path):
    _switch_on(db, tiktok_on=False)
    _yt_connected(db)
    m = _reel(db, tmp_path, ig="m-kid", hours=1, caption="My son's first track day 🔥\n#GTR35 #Bahrain")
    m2 = _reel(db, tmp_path, ig="m-kid2", hours=1, caption="ياهل يسوق 😂 #drift")
    settings.set_(db, xp.K_CHILD_HOLD, True)          # off by default (owner's rule); this checks the switch
    db.commit()
    for x in (m, m2):
        assert xp.child_hold(x)
        res = xp.upload(db, x.id, "youtube")
        assert "held" in res and xp.get_ps(x, "youtube")["status"] == "held"
    ok = _reel(db, tmp_path, ig="m-adult", hours=1, caption="Kidney bean GT3 RS? no, Python green 🔥 #GT3RS")
    assert xp.child_hold(ok) is None          # 'kidney' is not 'kid'


def test_titles_skip_affiliate_code_program_tags_and_accents(db, tmp_path):
    m = _reel(db, tmp_path, ig="m-t5", caption="🔥\n#INRUIEP #risingtalent #insta360")
    assert xp.captions(db, m)["title"] == "🔥"
    m2 = _reel(db, tmp_path, ig="m-t6", caption="Bat Huracán 🦇\n#Huracan #Bahrain")
    assert xp.captions(db, m2)["title"] == "Bat Huracán 🦇 | Bahrain"


def test_child_caption_uploads_by_default_owner_rule(db, tmp_path):
    _switch_on(db, tiktok_on=False)
    _yt_connected(db)
    m = _reel(db, tmp_path, ig="m-kid3", hours=1, caption="Kids love the GT-R 🔥 #GTR35")
    db.commit()
    import pytest
    with pytest.raises(xp.PublishError):  # not held: it went on to upload (the mocked YouTube answered 503)
        xp.upload(db, m.id, "youtube", transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    assert xp.get_ps(m, "youtube")["status"] != "held"
