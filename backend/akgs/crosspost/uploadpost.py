"""Upload-Post (upload-post.com) as an optional publisher for cross-posting (2.0.46).

For owners who want TikTok posted publicly with no tap: Upload-Post publishes through its own approved
TikTok/YouTube apps. The owner connects his TikTok/YouTube inside his Upload-Post account and pastes his API
key into this app (kept in the encrypted SecretStore). Every request carries an Idempotency-Key built from the
Instagram media id + platform, so a retry can never post the same Reel twice.
Paid plan needed for TikTok (Upload-Post's free tier blocks TikTok).
"""
from __future__ import annotations

from pathlib import Path

import httpx
from sqlalchemy.orm import Session

from .. import settings
from ..security.core import secret_store
from .core import K_TT_MODE, K_TT_PRIVACY, K_UP_USER, K_YT_PRIVACY, NotConnected, PublishError

API = "https://api.upload-post.com/api"
S_KEY = "uploadpost.api_key"
_DONE = {"completed", "complete", "success", "succeeded", "published", "done", "finished"}
_FAILED = {"failed", "error", "errored", "rejected"}


def _http(transport=None, long: bool = False) -> httpx.Client:
    t = httpx.Timeout(60.0, read=900.0, write=900.0) if long else httpx.Timeout(30.0)
    return httpx.Client(transport=transport, timeout=t)


def set_key(db: Session, api_key: str, user: str) -> None:
    api_key, user = (api_key or "").strip(), (user or "").strip()
    if len(api_key) < 16 or " " in api_key:
        raise ValueError("That does not look like an Upload-Post API key")
    if not user:
        raise ValueError("Type the Upload-Post profile name (the 'user' you connected TikTok/YouTube to)")
    secret_store.put(db, S_KEY, api_key)
    settings.set_(db, K_UP_USER, user)


def connected(db: Session) -> bool:
    return secret_store.has(db, S_KEY) and bool(settings.get(db, K_UP_USER))


def status(db: Session) -> dict:
    return {"connected": connected(db), "user": settings.get(db, K_UP_USER) or None}


def disconnect(db: Session) -> None:
    secret_store.delete(db, S_KEY)
    settings.set_(db, K_UP_USER, None)


def _key(db: Session) -> str:
    k = secret_store.get(db, S_KEY)
    if not k:
        raise NotConnected("Upload-Post is not connected")
    return k


def _idem(m, platform: str) -> str:
    return f"akgs-xpost-{m.ig_media_id}-{platform}"


def publish(db: Session, m, path: Path, caps: dict, *, platform: str, transport=None) -> dict:
    idem = _idem(m, platform)
    fields: list[tuple[str, str]] = [("user", settings.get(db, K_UP_USER) or ""), ("platform[]", platform),
                                     ("async_upload", "true"), ("request_id", idem), ("external_id", idem)]
    if platform == "youtube":
        privacy = settings.get(db, K_YT_PRIVACY) or "public"
        fields += [("title", caps["title"][:100]), ("youtube_title", caps["title"][:100]),
                   ("youtube_description", caps["youtube_description"]), ("categoryId", "2"),
                   ("privacyStatus", privacy if privacy in ("public", "unlisted", "private") else "public"),
                   ("selfDeclaredMadeForKids", "false")]
        fields += [("tags[]", t) for t in caps["tags"]]
    else:
        fields += [("title", caps["tiktok"] or caps["title"]), ("tiktok_title", caps["tiktok"] or caps["title"])]
        if (settings.get(db, K_TT_MODE) or "direct") == "draft":
            fields.append(("post_mode", "MEDIA_UPLOAD"))
        privacy = settings.get(db, K_TT_PRIVACY)
        if privacy in ("PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR", "SELF_ONLY"):
            fields.append(("privacy_level", privacy))
    data: dict[str, list[str]] = {}
    for k, v in fields:  # httpx multipart: repeated keys as lists
        data.setdefault(k, []).append(v)
    with open(path, "rb") as f, _http(transport, long=True) as http:
        r = http.post(f"{API}/upload", data=data, files={"video": (path.name, f, "video/mp4")},
                      headers={"Authorization": f"Apikey {_key(db)}", "Idempotency-Key": idem})
    try:
        j = r.json()
    except ValueError:
        j = {}
    if r.status_code in (401, 403) and "tiktok" in r.text.lower() and platform == "tiktok":
        raise PublishError("Upload-Post refused TikTok (its free plan blocks TikTok)", retry=False)
    if r.status_code in (401, 403):
        raise NotConnected("Upload-Post refused the API key - paste it again")
    if r.status_code == 429 or r.status_code >= 500:
        raise PublishError(f"Upload-Post busy ({r.status_code}) - trying again later", retry=True, delay_s=1800)
    if r.status_code >= 400 or j.get("success") is False:
        raise PublishError(f"Upload-Post: {j.get('error') or j.get('message') or r.status_code}", retry=False)
    got = _parse(j, platform, bare_success=False)
    if got and got["status"] in ("published", "failed"):
        if got["status"] == "failed":
            raise PublishError(got.get("error") or "Upload-Post reported a failure", retry=False)
        return {"status": "published", "id": j.get("request_id") or idem, "url": got.get("url"), "note": "via Upload-Post"}
    return {"status": "processing", "id": j.get("request_id") or idem, "url": None, "note": "Upload-Post is posting it"}


def _find_url(obj) -> str | None:
    if isinstance(obj, dict):
        for k in ("url", "post_url", "video_url", "platform_post_url", "share_url", "link"):
            v = obj.get(k)
            if isinstance(v, str) and v.startswith("http"):
                return v
        for v in obj.values():
            u = _find_url(v)
            if u:
                return u
    if isinstance(obj, list):
        for v in obj:
            u = _find_url(v)
            if u:
                return u
    return None


def _parse(j: dict, platform: str, *, bare_success: bool = True) -> dict | None:
    """Upload-Post's status shape is loosely documented: read the platform's part if present, else the top."""
    part = j
    for key in ("results", "result", "platforms"):
        block = j.get(key)
        if isinstance(block, dict) and isinstance(block.get(platform), dict):
            part = block[platform]
            break
        if isinstance(block, list):
            hit = next((b for b in block if isinstance(b, dict) and b.get("platform") == platform), None)
            if hit:
                part = hit
                break
    s = str(part.get("status") or j.get("status") or "").lower()
    if part.get("success") is True and not s and (bare_success or part is not j):
        s = "success"  # in the upload answer a bare top-level success only means "accepted" (async)
    if s in _DONE:
        return {"status": "published", "url": _find_url(part) or _find_url(j)}
    if s in _FAILED or part.get("success") is False:
        return {"status": "failed", "error": str(part.get("error") or j.get("error") or "failed")[:300]}
    return None


def check(db: Session, m, ps: dict, *, platform: str = "tiktok", transport=None) -> dict | None:
    rid = ps.get("remote_id") or _idem(m, platform)
    try:
        with _http(transport) as http:
            r = http.get(f"{API}/upload-status", params={"request_id": rid},
                         headers={"Authorization": f"Apikey {_key(db)}"})
        j = r.json()
    except (httpx.HTTPError, ValueError, NotConnected):
        return None
    got = _parse(j, platform)
    if not got:
        return None
    if got["status"] == "published":
        return {"status": "published", "remote_id": rid, "url": got.get("url"), "note": "via Upload-Post"}
    return {"status": "failed", "remote_id": rid, "error": got.get("error")}
