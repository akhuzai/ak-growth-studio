"""YouTube Data API v3 for cross-posting (2.0.46).

OAuth 2.0 for installed apps: loopback redirect to this app (http://127.0.0.1:<port>/api/crosspost/youtube/callback)
with PKCE. The owner's own Google Cloud project supplies the OAuth client ("Desktop app"); its id/secret, the
refresh token and the access token are kept in the encrypted SecretStore - the UI only ever learns "connected".
Uploads use the resumable protocol (one PUT, resumed once if interrupted). Since 2 Nov 2026 uploads from
unverified API projects are no longer forced private (YouTube API revision history), so privacyStatus applies.
A vertical video up to 3 minutes is shown as a Short; categoryId 2 = Autos & Vehicles.
"""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
from pathlib import Path
from urllib.parse import urlencode

import httpx
from sqlalchemy.orm import Session

from .. import settings
from ..config import get_config
from ..security.core import secret_store
from .core import K_YT_CHANNEL, K_YT_PRIVACY, NotConnected, PublishError

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
API = "https://www.googleapis.com/youtube/v3"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
THUMB_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set"
SCOPE_EDIT = "https://www.googleapis.com/auth/youtube.force-ssl"  # videos.update: fix titles of Shorts already posted
SCOPE_ANALYTICS = "https://www.googleapis.com/auth/yt-analytics.readonly"  # watch hours / Shorts views (analytics.py)
SCOPES = ("https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly", SCOPE_EDIT,
          SCOPE_ANALYTICS)
S_ID, S_SECRET, S_REFRESH, S_ACCESS, S_PENDING = (
    "youtube.client_id", "youtube.client_secret", "youtube.refresh_token", "youtube.access_token", "youtube.oauth_pending")
CHUNK = 8 * 1024 * 1024


def redirect_uri() -> str:
    return f"http://127.0.0.1:{get_config().boot.port}/api/crosspost/youtube/callback"


def _http(transport=None, long: bool = False) -> httpx.Client:
    t = httpx.Timeout(60.0, read=900.0, write=900.0) if long else httpx.Timeout(30.0)
    return httpx.Client(transport=transport, timeout=t, follow_redirects=False)


# --------------------------------------------------------------------------- client (owner's Google Cloud project)
def has_client(db: Session) -> bool:
    return secret_store.has(db, S_ID) and secret_store.has(db, S_SECRET)


def set_client(db: Session, client_id: str, client_secret: str) -> None:
    client_id, client_secret = (client_id or "").strip(), (client_secret or "").strip()
    if not client_id.endswith(".apps.googleusercontent.com") or len(client_secret) < 10:
        raise ValueError("That does not look like a Google OAuth client (the id ends with .apps.googleusercontent.com)")
    secret_store.put(db, S_ID, client_id)
    secret_store.put(db, S_SECRET, client_secret)


def import_client_json(db: Session, raw: bytes | str) -> str:
    data = json.loads(raw)
    block = data.get("installed") or data.get("web")
    if not block:
        raise ValueError("Not a Google OAuth client file")
    if "installed" not in data:
        raise ValueError("This client is a 'Web application'. Create an OAuth client of type 'Desktop app' instead.")
    set_client(db, block.get("client_id", ""), block.get("client_secret", ""))
    return block["client_id"].split("-")[0]


def find_client_file() -> Path | None:
    """Newest client_secret_*.json in the owner's Downloads folder (downloaded from Google Cloud Console)."""
    d = Path.home() / "Downloads"
    try:
        files = sorted(d.glob("client_secret_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return None
    return files[0] if files else None


# --------------------------------------------------------------------------- OAuth
def start(db: Session) -> str:
    if not has_client(db):
        raise NotConnected("Add the Google OAuth client first")
    state = secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    secret_store.put(db, S_PENDING, json.dumps({"state": state, "verifier": verifier, "at": time.time()}))
    q = {"client_id": secret_store.get(db, S_ID), "redirect_uri": redirect_uri(), "response_type": "code",
         "scope": " ".join(SCOPES), "access_type": "offline", "prompt": "consent", "include_granted_scopes": "true",
         "state": state, "code_challenge": challenge, "code_challenge_method": "S256"}
    return f"{AUTH_URL}?{urlencode(q)}"


def _save_access(db: Session, tok: dict) -> str:
    access = tok["access_token"]
    secret_store.put(db, S_ACCESS, json.dumps({"token": access, "exp": time.time() + int(tok.get("expires_in", 3600))}))
    return access


def finish(db: Session, code: str, state: str, transport=None) -> dict:
    pend = json.loads(secret_store.get(db, S_PENDING) or "{}")
    if not pend or not secrets.compare_digest(str(pend.get("state")), str(state or "")):
        raise ValueError("This sign-in link is not from this app (state mismatch). Press Connect YouTube again.")
    if time.time() - float(pend.get("at", 0)) > 900:
        raise ValueError("The sign-in took too long. Press Connect YouTube again.")
    with _http(transport) as http:
        r = http.post(TOKEN_URL, data={"code": code, "client_id": secret_store.get(db, S_ID),
                                       "client_secret": secret_store.get(db, S_SECRET), "redirect_uri": redirect_uri(),
                                       "grant_type": "authorization_code", "code_verifier": pend["verifier"]})
    tok = r.json() if r.content else {}
    if r.status_code != 200 or "access_token" not in tok:
        raise ValueError(f"Google refused the sign-in: {tok.get('error_description') or tok.get('error') or r.status_code}")
    if tok.get("refresh_token"):
        secret_store.put(db, S_REFRESH, tok["refresh_token"])
    elif not secret_store.has(db, S_REFRESH):
        raise ValueError("Google gave no long-term access. Remove the app at myaccount.google.com/permissions and connect again.")
    _save_access(db, tok)
    secret_store.delete(db, S_PENDING)
    ch = channel(db, transport)
    ch["scopes"] = str(tok.get("scope") or " ".join(SCOPES)).split()
    settings.set_(db, K_YT_CHANNEL, ch)
    return ch


def can_edit(db: Session) -> bool:
    return SCOPE_EDIT in ((settings.get(db, K_YT_CHANNEL) or {}).get("scopes") or [])


def access_token(db: Session, transport=None, force_refresh: bool = False) -> str:
    cur = json.loads(secret_store.get(db, S_ACCESS) or "{}")
    if cur.get("token") and cur.get("exp", 0) > time.time() + 90 and not force_refresh:
        return cur["token"]
    refresh = secret_store.get(db, S_REFRESH)
    if not refresh or not has_client(db):
        raise NotConnected("YouTube is not connected")
    with _http(transport) as http:
        r = http.post(TOKEN_URL, data={"client_id": secret_store.get(db, S_ID), "client_secret": secret_store.get(db, S_SECRET),
                                       "refresh_token": refresh, "grant_type": "refresh_token"})
    tok = r.json() if r.content else {}
    if r.status_code == 400 and tok.get("error") in ("invalid_grant", "unauthorized_client"):
        ch = dict(settings.get(db, K_YT_CHANNEL) or {})
        ch["expired"] = True
        settings.set_(db, K_YT_CHANNEL, ch)
        raise NotConnected("YouTube access expired or was removed - press Connect YouTube again "
                           "(in Google Cloud set the OAuth consent screen to 'In production' so it stops expiring every 7 days)")
    if r.status_code != 200 or "access_token" not in tok:
        raise PublishError(f"Google token refresh failed ({r.status_code})", retry=True, delay_s=600)
    return _save_access(db, tok)


def connected(db: Session) -> bool:
    ch = settings.get(db, K_YT_CHANNEL) or {}
    return has_client(db) and secret_store.has(db, S_REFRESH) and not ch.get("expired")


def stats(db: Session, transport=None) -> dict:
    """Subscribers / views / videos of the channel (YouTube monetization progress), cached for 10 minutes."""
    ch = dict(settings.get(db, K_YT_CHANNEL) or {})
    st = ch.get("stats") or {}
    if st and time.time() - float(st.get("at", 0)) < 600:
        return st
    try:
        j = _get(db, "channels", {"part": "statistics", "mine": "true"}, transport)
        s_ = ((j.get("items") or [{}])[0].get("statistics") or {})
        st = {"subscribers": int(s_.get("subscriberCount", 0)), "views": int(s_.get("viewCount", 0)),
              "videos": int(s_.get("videoCount", 0)), "hidden_subs": bool(s_.get("hiddenSubscriberCount")), "at": time.time()}
        ch["stats"] = st
        settings.set_(db, K_YT_CHANNEL, ch)
    except Exception:  # noqa: BLE001 - progress is informational
        pass
    return st


def status(db: Session) -> dict:
    ch = settings.get(db, K_YT_CHANNEL) or {}
    f = find_client_file()
    return {"connected": connected(db), "has_client": has_client(db), "channel": ch.get("title"), "can_edit": can_edit(db),
            "channel_id": ch.get("id"), "expired": bool(ch.get("expired")), "redirect_uri": redirect_uri(),
            "client_file_in_downloads": f.name if f else None,
            "stats": stats(db) if connected(db) else None}


def disconnect(db: Session, transport=None) -> None:
    tok = secret_store.get(db, S_REFRESH)
    if tok:
        try:
            with _http(transport) as http:
                http.post(REVOKE_URL, params={"token": tok})
        except httpx.HTTPError:
            pass
    for k in (S_REFRESH, S_ACCESS, S_PENDING):
        secret_store.delete(db, k)
    settings.set_(db, K_YT_CHANNEL, {})


# --------------------------------------------------------------------------- reads
def _get(db: Session, path: str, params: dict, transport=None) -> dict:
    for attempt in (0, 1):
        with _http(transport) as http:
            r = http.get(f"{API}/{path}", params=params,
                         headers={"Authorization": f"Bearer {access_token(db, transport, force_refresh=attempt == 1)}"})
        if r.status_code == 401 and attempt == 0:
            continue
        if r.status_code != 200:
            raise PublishError(f"YouTube {path}: {r.status_code} {r.text[:200]}", retry=r.status_code >= 500)
        return r.json()
    raise PublishError("YouTube refused the token", retry=False)


def channel(db: Session, transport=None) -> dict:
    j = _get(db, "channels", {"part": "snippet,contentDetails", "mine": "true"}, transport)
    items = j.get("items") or []
    if not items:
        raise ValueError("This Google account has no YouTube channel yet. Create the channel on YouTube, then connect again.")
    it = items[0]
    return {"id": it["id"], "title": (it.get("snippet") or {}).get("title"),
            "uploads": ((it.get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads")}


def check(db: Session, m, ps: dict, *, platform: str = "youtube", transport=None) -> dict | None:
    """Was an interrupted upload completed after all? Looks for the Reel's marker in recent uploads."""
    if ps.get("remote_id"):
        return {"status": "published", "url": f"https://youtube.com/shorts/{ps['remote_id']}"}
    ch = settings.get(db, K_YT_CHANNEL) or {}
    marker = m.shortcode or m.ig_media_id
    if not ch.get("uploads") or not marker:
        return None
    j = _get(db, "playlistItems", {"part": "snippet", "playlistId": ch["uploads"], "maxResults": 15}, transport)
    for it in j.get("items") or []:
        sn = it.get("snippet") or {}
        if marker in (sn.get("description") or ""):
            vid = (sn.get("resourceId") or {}).get("videoId")
            if vid:
                return {"status": "published", "remote_id": vid, "url": f"https://youtube.com/shorts/{vid}",
                        "note": "found on your channel after an interrupted upload"}
    return None


# --------------------------------------------------------------------------- upload
def _file_iter(path: Path, offset: int = 0):
    with open(path, "rb") as f:
        f.seek(offset)
        while True:
            b = f.read(CHUNK)
            if not b:
                break
            yield b


def _error(r: httpx.Response) -> PublishError:
    try:
        err = r.json().get("error") or {}
        reason = ((err.get("errors") or [{}])[0]).get("reason") or err.get("status") or ""
        msg = err.get("message") or r.text[:200]
    except ValueError:
        reason, msg = "", r.text[:200]
    if reason in ("quotaExceeded", "uploadLimitExceeded", "rateLimitExceeded", "userRateLimitExceeded"):
        return PublishError(f"YouTube limit reached ({reason}) - trying again later", retry=True, delay_s=6 * 3600)
    if r.status_code >= 500:
        return PublishError(f"YouTube server error {r.status_code}", retry=True, delay_s=900)
    return PublishError(f"YouTube refused the upload: {msg} ({reason or r.status_code})", retry=False)


def publish(db: Session, m, path: Path, caps: dict, *, platform: str = "youtube", transport=None) -> dict:
    privacy = settings.get(db, K_YT_PRIVACY) or "public"
    if privacy not in ("public", "unlisted", "private"):
        privacy = "public"
    meta = {"snippet": {"title": caps["title"][:100], "description": caps["youtube_description"],
                        "tags": caps["tags"], "categoryId": "2"},
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}}
    size = path.stat().st_size
    session = None
    for attempt in (0, 1):
        tok = access_token(db, transport, force_refresh=attempt == 1)
        with _http(transport) as http:
            r = http.post(UPLOAD_URL, params={"uploadType": "resumable", "part": "snippet,status",
                                              "notifySubscribers": "true" if caps.get("notify", True) else "false"}, json=meta,
                          headers={"Authorization": f"Bearer {tok}", "X-Upload-Content-Type": "video/mp4",
                                   "X-Upload-Content-Length": str(size)})
        if r.status_code == 401 and attempt == 0:
            continue
        if r.status_code != 200 or not r.headers.get("location"):
            raise _error(r)
        session = r.headers["location"]
        break
    if not session:
        raise PublishError("YouTube refused the token", retry=False)
    video = None
    offset = 0
    err: Exception | None = None
    for attempt in range(3):
        headers = {"Authorization": f"Bearer {access_token(db, transport)}", "Content-Type": "video/mp4",
                   "Content-Length": str(size - offset)}
        if offset:
            headers["Content-Range"] = f"bytes {offset}-{size - 1}/{size}"
        try:
            with _http(transport, long=True) as http:
                r = http.put(session, content=_file_iter(path, offset), headers=headers)
        except httpx.HTTPError as e:
            r = None
            err = e
        if r is not None and r.status_code in (200, 201):
            video = r.json()
            break
        if r is not None and r.status_code not in (308,) and r.status_code < 500:
            raise _error(r)
        # interrupted: ask how much arrived, then resume from there
        with _http(transport) as http:
            q = http.put(session, headers={"Authorization": f"Bearer {access_token(db, transport)}",
                                           "Content-Range": f"bytes */{size}", "Content-Length": "0"})
        if q.status_code in (200, 201):
            video = q.json()
            break
        rng = q.headers.get("range", "")
        offset = int(rng.split("-")[-1]) + 1 if rng.startswith("bytes=") else 0
        if attempt == 2:
            raise PublishError(f"YouTube upload kept breaking ({err if r is None else r.status_code})", retry=True)
    vid = (video or {}).get("id")
    if not vid:
        raise PublishError("YouTube did not return the new video id", retry=False)
    from .core import note_upload
    note_upload(db, vid)                                    # upload pacing (core.upload_room)
    ch = settings.get(db, K_YT_CHANNEL) or {}
    return {"status": "published", "id": vid, "url": f"https://youtube.com/shorts/{vid}",
            "note": f"{privacy} on {ch.get('title') or 'your channel'}"}


# --------------------------------------------------------------------------- custom thumbnail (long videos)
def set_thumbnail(db: Session, video_id: str, path: Path, transport=None) -> dict:
    """thumbnails.set (JPEG < 2 MB). YouTube refuses it e.g. when the channel is not verified for custom thumbnails:
    the answer is returned as {"status": "refused", "reason": ...}, never raised - the video itself is already up."""
    data = path.read_bytes()
    for attempt in (0, 1):
        with _http(transport) as http:
            r = http.post(THUMB_URL, params={"videoId": video_id, "uploadType": "media"}, content=data,
                          headers={"Authorization": f"Bearer {access_token(db, transport, force_refresh=attempt == 1)}",
                                   "Content-Type": "image/jpeg"})
        if r.status_code == 401 and attempt == 0:
            continue
        if r.status_code == 200:
            return {"status": "set"}
        try:
            err = r.json().get("error") or {}
            reason = ((err.get("errors") or [{}])[0]).get("reason") or err.get("status") or ""
            msg = err.get("message") or r.text[:200]
        except ValueError:
            reason, msg = "", r.text[:200]
        return {"status": "refused", "code": r.status_code, "reason": f"{msg} ({reason or r.status_code})"[:300]}
    return {"status": "refused", "code": 401, "reason": "YouTube refused the token"}


# --------------------------------------------------------------------------- fix titles of Shorts already posted
def update_meta(db: Session, video_id: str, caps: dict, transport=None) -> dict:
    """videos.update (snippet): title, description, tags, category. Needs the edit permission (youtube.force-ssl)."""
    if not can_edit(db):
        raise NotConnected("Reconnect YouTube once to allow editing titles (Connect YouTube)")
    body = {"id": video_id, "snippet": {"title": caps["title"][:100], "description": caps["youtube_description"],
                                        "tags": caps["tags"], "categoryId": "2"}}
    for attempt in (0, 1):
        with _http(transport) as http:
            r = http.put(f"{API}/videos", params={"part": "snippet"}, json=body,
                         headers={"Authorization": f"Bearer {access_token(db, transport, force_refresh=attempt == 1)}"})
        if r.status_code == 401 and attempt == 0:
            continue
        if r.status_code == 403 and "insufficient" in r.text.lower():
            ch = dict(settings.get(db, K_YT_CHANNEL) or {})
            ch["scopes"] = [x for x in (ch.get("scopes") or []) if x != SCOPE_EDIT]
            settings.set_(db, K_YT_CHANNEL, ch)
            raise NotConnected("Reconnect YouTube once to allow editing titles (Connect YouTube)")
        if r.status_code != 200:
            raise _error(r)
        return {"id": video_id, "title": body["snippet"]["title"]}
    raise PublishError("YouTube refused the token", retry=False)
