"""TikTok Content Posting API for cross-posting (2.0.46) - "Upload" mode.

The video is sent to the owner's TikTok inbox as a draft (scope video.upload); TikTok notifies him and he
presses Post in the TikTok app. TikTok's Direct Post (posting publicly with no tap) needs TikTok's own audit
of the developer app - unaudited apps can only post privately (SELF_ONLY) - so it is not used here; for
public posting with no tap the owner can route TikTok through his Upload-Post account (uploadpost.py).

Login Kit for Desktop: http redirect to 127.0.0.1 with a port is allowed, PKCE is required and the code
challenge is the HEX SHA-256 of the verifier (not base64url). Tokens live in the encrypted SecretStore.
Chunks: a file up to 64 MB goes in one piece; bigger files in 10 MB chunks (the last chunk takes the rest),
total_chunk_count = floor(size / chunk_size), as TikTok's media transfer guide requires.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import string
import time
from pathlib import Path
from urllib.parse import urlencode

import httpx
from sqlalchemy.orm import Session

from .. import settings
from ..config import get_config
from ..security.core import secret_store
from .core import K_TT_ACCOUNT, NotConnected, PublishError

AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
TOKEN_URL = "https://open.tiktokapis.com/v2/oauth/token/"
REVOKE_URL = "https://open.tiktokapis.com/v2/oauth/revoke/"
USER_INFO_URL = "https://open.tiktokapis.com/v2/user/info/"
INBOX_INIT_URL = "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/"
STATUS_URL = "https://open.tiktokapis.com/v2/post/publish/status/fetch/"
SCOPES = "user.info.basic,video.upload"
S_KEY, S_SECRET, S_REFRESH, S_ACCESS, S_PENDING = (
    "tiktok.client_key", "tiktok.client_secret", "tiktok.refresh_token", "tiktok.access_token", "tiktok.oauth_pending")
SINGLE_MAX = 64 * 1024 * 1024
CHUNK = 10_000_000
POLL_SLEEP = 5  # seconds between status checks right after upload (tests set 0)
_VERIFIER_CHARS = string.ascii_letters + string.digits + "-._~"


def redirect_uri() -> str:
    return f"http://127.0.0.1:{get_config().boot.port}/api/crosspost/tiktok/callback/"


def _http(transport=None, long: bool = False) -> httpx.Client:
    t = httpx.Timeout(60.0, read=900.0, write=900.0) if long else httpx.Timeout(30.0)
    return httpx.Client(transport=transport, timeout=t)


def has_client(db: Session) -> bool:
    return secret_store.has(db, S_KEY) and secret_store.has(db, S_SECRET)


def set_client(db: Session, client_key: str, client_secret: str) -> None:
    client_key, client_secret = (client_key or "").strip(), (client_secret or "").strip()
    if not (8 <= len(client_key) <= 64) or len(client_secret) < 16 or " " in client_key:
        raise ValueError("That does not look like a TikTok client key and secret (from your app page on developers.tiktok.com)")
    secret_store.put(db, S_KEY, client_key)
    secret_store.put(db, S_SECRET, client_secret)


def start(db: Session) -> str:
    if not has_client(db):
        raise NotConnected("Add the TikTok client key and secret first")
    state = secrets.token_urlsafe(24)
    verifier = "".join(secrets.choice(_VERIFIER_CHARS) for _ in range(64))
    challenge = hashlib.sha256(verifier.encode()).hexdigest()  # TikTok desktop: hex, not base64url
    secret_store.put(db, S_PENDING, json.dumps({"state": state, "verifier": verifier, "at": time.time()}))
    q = {"client_key": secret_store.get(db, S_KEY), "scope": SCOPES, "response_type": "code",
         "redirect_uri": redirect_uri(), "state": state, "code_challenge": challenge, "code_challenge_method": "S256"}
    return f"{AUTH_URL}?{urlencode(q)}"


def _save(db: Session, tok: dict) -> str:
    if tok.get("refresh_token"):
        secret_store.put(db, S_REFRESH, tok["refresh_token"])
    secret_store.put(db, S_ACCESS, json.dumps({"token": tok["access_token"],
                                               "exp": time.time() + int(tok.get("expires_in", 86400))}))
    return tok["access_token"]


def _token_call(data: dict, transport=None) -> tuple[int, dict]:
    with _http(transport) as http:
        r = http.post(TOKEN_URL, data=data, headers={"Content-Type": "application/x-www-form-urlencoded",
                                                     "Cache-Control": "no-cache"})
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, {}


def finish(db: Session, code: str, state: str, transport=None) -> dict:
    pend = json.loads(secret_store.get(db, S_PENDING) or "{}")
    if not pend or not secrets.compare_digest(str(pend.get("state")), str(state or "")):
        raise ValueError("This sign-in link is not from this app (state mismatch). Press Connect TikTok again.")
    if time.time() - float(pend.get("at", 0)) > 900:
        raise ValueError("The sign-in took too long. Press Connect TikTok again.")
    code_, tok = _token_call({"client_key": secret_store.get(db, S_KEY), "client_secret": secret_store.get(db, S_SECRET),
                              "code": code, "grant_type": "authorization_code", "redirect_uri": redirect_uri(),
                              "code_verifier": pend["verifier"]}, transport)
    if code_ != 200 or "access_token" not in tok:
        raise ValueError(f"TikTok refused the sign-in: {tok.get('error_description') or tok.get('error') or code_}")
    if "video.upload" not in str(tok.get("scope", "video.upload")):
        raise ValueError("TikTok did not grant 'video.upload'. Add the Content Posting API to your TikTok app and connect again.")
    _save(db, tok)
    secret_store.delete(db, S_PENDING)
    acct = {"open_id": tok.get("open_id"), "display_name": None}
    try:
        with _http(transport) as http:
            r = http.get(USER_INFO_URL, params={"fields": "open_id,display_name"},
                         headers={"Authorization": f"Bearer {tok['access_token']}"})
        acct["display_name"] = ((r.json().get("data") or {}).get("user") or {}).get("display_name")
    except (httpx.HTTPError, ValueError):
        pass
    settings.set_(db, K_TT_ACCOUNT, acct)
    return acct


def access_token(db: Session, transport=None, force_refresh: bool = False) -> str:
    cur = json.loads(secret_store.get(db, S_ACCESS) or "{}")
    if cur.get("token") and cur.get("exp", 0) > time.time() + 120 and not force_refresh:
        return cur["token"]
    refresh = secret_store.get(db, S_REFRESH)
    if not refresh or not has_client(db):
        raise NotConnected("TikTok is not connected")
    code_, tok = _token_call({"client_key": secret_store.get(db, S_KEY), "client_secret": secret_store.get(db, S_SECRET),
                              "grant_type": "refresh_token", "refresh_token": refresh}, transport)
    if "access_token" not in tok:
        if tok.get("error") in ("invalid_grant", "invalid_request") or code_ in (400, 401):
            acct = dict(settings.get(db, K_TT_ACCOUNT) or {})
            acct["expired"] = True
            settings.set_(db, K_TT_ACCOUNT, acct)
            raise NotConnected("TikTok access expired or was removed - press Connect TikTok again")
        raise PublishError(f"TikTok token refresh failed ({code_})", retry=True, delay_s=600)
    return _save(db, tok)


def connected(db: Session) -> bool:
    acct = settings.get(db, K_TT_ACCOUNT) or {}
    return has_client(db) and secret_store.has(db, S_REFRESH) and not acct.get("expired")


def status(db: Session) -> dict:
    acct = settings.get(db, K_TT_ACCOUNT) or {}
    return {"connected": connected(db), "has_client": has_client(db), "account": acct.get("display_name"),
            "expired": bool(acct.get("expired")), "redirect_uri": redirect_uri(), "mode": "draft"}


def disconnect(db: Session, transport=None) -> None:
    tok = json.loads(secret_store.get(db, S_ACCESS) or "{}").get("token")
    if tok and has_client(db):
        try:
            with _http(transport) as http:
                http.post(REVOKE_URL, data={"client_key": secret_store.get(db, S_KEY),
                                            "client_secret": secret_store.get(db, S_SECRET), "token": tok},
                          headers={"Content-Type": "application/x-www-form-urlencoded"})
        except httpx.HTTPError:
            pass
    for k in (S_REFRESH, S_ACCESS, S_PENDING):
        secret_store.delete(db, k)
    settings.set_(db, K_TT_ACCOUNT, {})


# --------------------------------------------------------------------------- posting
_RETRY_LATER = {"spam_risk_too_many_pending_share": 6 * 3600, "spam_risk_too_many_posts": 12 * 3600,
                "rate_limit_exceeded": 600, "reached_active_user_cap": 6 * 3600}


def _api_error(j: dict, status_code: int) -> PublishError:
    err = j.get("error") or {}
    code = err.get("code") or str(status_code)
    if code in _RETRY_LATER:
        return PublishError(f"TikTok asked to wait ({code}) - trying again later", retry=True, delay_s=_RETRY_LATER[code])
    if status_code >= 500:
        return PublishError(f"TikTok server error {status_code}", retry=True, delay_s=900)
    return PublishError(f"TikTok refused it: {err.get('message') or code} ({code})", retry=False)


def _post_json(db: Session, url: str, body: dict, transport=None) -> dict:
    for attempt in (0, 1):
        with _http(transport) as http:
            r = http.post(url, json=body, headers={"Authorization": f"Bearer {access_token(db, transport, attempt == 1)}",
                                                   "Content-Type": "application/json; charset=UTF-8"})
        try:
            j = r.json()
        except ValueError:
            j = {}
        code = (j.get("error") or {}).get("code")
        if code == "access_token_invalid" and attempt == 0:
            continue
        if r.status_code != 200 or code not in (None, "ok"):
            raise _api_error(j, r.status_code)
        return j.get("data") or {}
    raise PublishError("TikTok refused the token", retry=False)


def _status(db: Session, publish_id: str, transport=None) -> dict:
    return _post_json(db, STATUS_URL, {"publish_id": publish_id}, transport)


def _map_status(d: dict, publish_id: str) -> dict | None:
    s = (d.get("status") or "").upper()
    if s == "SEND_TO_USER_INBOX":
        return {"status": "in_tiktok_inbox", "remote_id": publish_id, "note": "in your TikTok inbox - press Post in TikTok"}
    if s == "PUBLISH_COMPLETE":
        return {"status": "published", "remote_id": publish_id, "note": "posted on TikTok"}
    if s == "FAILED":
        return {"status": "failed", "remote_id": publish_id, "error": f"TikTok: {d.get('fail_reason') or 'failed'}"}
    return None


def check(db: Session, m, ps: dict, *, platform: str = "tiktok", transport=None) -> dict | None:
    pid = ps.get("remote_id")
    if not pid:
        return None
    try:
        return _map_status(_status(db, pid, transport), pid)
    except PublishError:
        return None


def publish(db: Session, m, path: Path, caps: dict, *, platform: str = "tiktok", transport=None) -> dict:
    size = path.stat().st_size
    if size <= SINGLE_MAX:
        chunk, count = size, 1
    else:
        chunk, count = CHUNK, size // CHUNK
    data = _post_json(db, INBOX_INIT_URL, {"source_info": {"source": "FILE_UPLOAD", "video_size": size,
                                                           "chunk_size": chunk, "total_chunk_count": count}}, transport)
    pid, upload_url = data.get("publish_id"), data.get("upload_url")
    if not pid or not upload_url:
        raise PublishError("TikTok did not return an upload address", retry=True)
    with open(path, "rb") as f, _http(transport, long=True) as http:
        for i in range(count):
            first = i * chunk
            last = size - 1 if i == count - 1 else first + chunk - 1
            f.seek(first)
            body = f.read(last - first + 1)
            r = http.put(upload_url, content=body, headers={"Content-Type": "video/mp4", "Content-Length": str(len(body)),
                                                            "Content-Range": f"bytes {first}-{last}/{size}"})
            if r.status_code not in (200, 201, 206):
                raise PublishError(f"TikTok upload failed at part {i + 1}/{count} ({r.status_code})", retry=True)
    for _ in range(6):  # usually lands in the inbox within seconds; otherwise the scan checks again later
        time.sleep(POLL_SLEEP)
        try:
            got = _map_status(_status(db, pid, transport), pid)
        except PublishError:
            got = None
        if got:
            if got["status"] == "failed":
                raise PublishError(got["error"], retry=False)
            return {"status": got["status"], "id": pid, "url": None, "note": got["note"]}
    return {"status": "processing", "id": pid, "url": None, "note": "TikTok is processing it"}
