"""Cross-post API (2.0.46): Reels the owner posts on Instagram -> his YouTube (Shorts) and TikTok.

Owner-only routes (session + CSRF) to switch it on, connect the accounts and act on single Reels; two public
OAuth callback routes that only accept a state value this app created (15-minute window). Secrets are never
returned - only whether they are set.
"""
from __future__ import annotations

import html as _html

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import activity, settings
from ..config import get_config
from ..crosspost import core as xp
from ..crosspost import tiktok, uploadpost, youtube
from ..jobs.core import enqueue
from .deps import Auth, get_db

router = APIRouter(prefix="/api/crosspost", dependencies=[Auth])
public = APIRouter(prefix="/api/crosspost")

_CHOICES = {
    "youtube_via": ("youtube_api", "upload_post"), "tiktok_via": ("tiktok_app", "upload_post"),
    "youtube_privacy": ("public", "unlisted", "private"), "tiktok_mode": ("draft", "direct"),
    "tiktok_privacy": ("PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR", "SELF_ONLY", None),
    "music": ("hold", "skip", "post"),
}
_BOOLS = ("youtube", "tiktok", "include_trials")


@router.get("")
def overview(db: Session = Depends(get_db)):
    return xp.overview(db)


@router.post("/settings")
def save_settings(body: dict, db: Session = Depends(get_db)):
    changed = {}
    for k, v in (body or {}).items():
        if k == "enabled":
            xp.turn_on(db, bool(v))
        elif k in _BOOLS:
            settings.set_(db, f"publishing.crosspost_{k}", bool(v))
        elif k in _CHOICES:
            if v not in _CHOICES[k]:
                raise HTTPException(400, f"'{v}' is not a valid choice for {k}")
            settings.set_(db, f"publishing.crosspost_{k}", v)
        elif k == "backfill_per_day":
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 20:
                raise HTTPException(400, "Older Reels per day must be 0 to 20")
            settings.set_(db, xp.K_BACKFILL, int(v))
        elif k == "delay_min":
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 240:
                raise HTTPException(400, "Wait time must be 0 to 240 minutes")
            settings.set_(db, xp.K_DELAY, int(v))
        else:
            raise HTTPException(400, f"Unknown cross-post setting '{k}'")
        changed[k] = v
    if changed:
        activity.log(db, "crossposter", "Cross-post settings changed by the owner", "ok", evidence=changed)
    db.commit()
    return xp.overview(db)


# --------------------------------------------------------------------------- YouTube
class GoogleClient(BaseModel):
    client_id: str
    client_secret: str


@router.post("/youtube/client")
def youtube_client(body: GoogleClient, db: Session = Depends(get_db)):
    try:
        youtube.set_client(db, body.client_id, body.client_secret)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    db.commit()
    return youtube.status(db)


@router.post("/youtube/client/import")
def youtube_client_import(db: Session = Depends(get_db)):
    """Reads the newest client_secret_*.json the owner downloaded from Google Cloud Console (Downloads folder)."""
    f = youtube.find_client_file()
    if not f:
        raise HTTPException(404, "No client_secret_*.json in your Downloads folder. In Google Cloud press Download JSON on the OAuth client.")
    try:
        youtube.import_client_json(db, f.read_bytes())
    except (ValueError, OSError) as e:
        raise HTTPException(400, str(e)) from e
    activity.log(db, "crossposter", "YouTube OAuth client imported", "ok", evidence={"file": f.name})
    db.commit()
    return youtube.status(db)


@router.post("/youtube/connect")
def youtube_connect(db: Session = Depends(get_db)):
    try:
        url = youtube.start(db)
    except xp.NotConnected as e:
        raise HTTPException(400, str(e)) from e
    db.commit()
    return {"url": url}


@router.post("/youtube/disconnect")
def youtube_disconnect(db: Session = Depends(get_db)):
    youtube.disconnect(db)
    activity.log(db, "crossposter", "YouTube disconnected by the owner", "ok")
    db.commit()
    return youtube.status(db)


# --------------------------------------------------------------------------- TikTok
class TikTokClient(BaseModel):
    client_key: str
    client_secret: str


@router.post("/tiktok/client")
def tiktok_client(body: TikTokClient, db: Session = Depends(get_db)):
    try:
        tiktok.set_client(db, body.client_key, body.client_secret)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    db.commit()
    return tiktok.status(db)


@router.post("/tiktok/connect")
def tiktok_connect(db: Session = Depends(get_db)):
    try:
        url = tiktok.start(db)
    except xp.NotConnected as e:
        raise HTTPException(400, str(e)) from e
    db.commit()
    return {"url": url}


@router.post("/tiktok/disconnect")
def tiktok_disconnect(db: Session = Depends(get_db)):
    tiktok.disconnect(db)
    activity.log(db, "crossposter", "TikTok disconnected by the owner", "ok")
    db.commit()
    return tiktok.status(db)


# --------------------------------------------------------------------------- Upload-Post
class UploadPostKey(BaseModel):
    api_key: str
    user: str


@router.post("/upload-post")
def uploadpost_key(body: UploadPostKey, db: Session = Depends(get_db)):
    try:
        uploadpost.set_key(db, body.api_key, body.user)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    activity.log(db, "crossposter", "Upload-Post connected by the owner", "ok", evidence={"user": body.user})
    db.commit()
    return uploadpost.status(db)


@router.post("/upload-post/disconnect")
def uploadpost_disconnect(db: Session = Depends(get_db)):
    uploadpost.disconnect(db)
    db.commit()
    return uploadpost.status(db)


# --------------------------------------------------------------------------- single Reels
def _platform(p: str) -> str:
    if p not in xp.PLATFORMS:
        raise HTTPException(404, "Unknown platform")
    return p


@router.post("/items/{media_id}/{platform}/send")
def send(media_id: int, platform: str, db: Session = Depends(get_db)):
    p = _platform(platform)
    if not xp.connected(db, p):
        raise HTTPException(400, f"Connect {xp.LABEL[p]} first")
    try:
        out = xp.send_now(db, media_id, p)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    activity.log(db, "crossposter", f"Owner pressed Post to {xp.LABEL[p]}", "ok", evidence={"media_id": media_id})
    db.commit()
    return out


@router.post("/items/{media_id}/{platform}/skip")
def skip(media_id: int, platform: str, db: Session = Depends(get_db)):
    try:
        out = xp.skip(db, media_id, _platform(platform))
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    db.commit()
    return out


@router.post("/youtube/refresh")
def youtube_refresh(body: dict | None = None, db: Session = Depends(get_db)):
    """Apply the current title rules (and the team's titles) to Shorts already on YouTube."""
    limit = int((body or {}).get("limit") or 25)
    try:
        out = xp.refresh_youtube_meta(db, limit=max(1, min(60, limit)))
    except xp.NotConnected as e:
        db.rollback()
        raise HTTPException(400, str(e)) from e
    db.commit()
    return out


class CompileBody(BaseModel):
    theme: str | None = None      # a theme key (GET /youtube/long "themes"), "next" = the rotation; none + days = recent
    days: int | None = None       # only clips posted in the last N days
    title: str | None = None      # the owner's own title (else built from his clips' captions/hashtags)


@router.post("/youtube/compilation")
def youtube_compilation(body: CompileBody, db: Session = Depends(get_db)):
    """The owner pressed "Make a long video now": one themed long YouTube video from his own Reels."""
    from ..crosspost import compile as xc
    from ..models import utcnow
    if not xp.connected(db, "youtube"):
        raise HTTPException(400, "Connect YouTube first")
    theme = (body.theme or "").strip().lower() or None
    if theme and theme != "next" and not xc.valid_key(theme):
        raise HTTPException(400, f"Unknown theme '{body.theme}'")
    if body.days is not None and not 7 <= body.days <= 3650:
        raise HTTPException(400, "days must be 7 to 3650")
    if body.title is not None and "@" in body.title:
        raise HTTPException(400, "No '@' in a YouTube title")
    run = f"owner:{utcnow().isoformat(timespec='seconds')}"
    payload = {"theme": theme, "days": body.days, "title": (body.title or "").strip() or None, "run": run}
    j = enqueue(db, "crosspost_compile", payload, priority=4, dedupe_key="xpost_compile", trigger="owner")
    activity.log(db, "crossposter", "Owner asked for a long YouTube video", "ok",
                 evidence={"theme": theme, "days": body.days, "queued": j is not None})
    db.commit()
    if j is None:
        return {"queued": False, "already_queued": True}
    return {"queued": True, "run": run, "theme": theme or "next", "job_id": j.id}


class OwnBody(BaseModel):
    name: str
    size: int                     # bytes of the finished file: a copy that is not whole is refused
    title: str
    description: str = ""
    tags: list[str] = []
    again: bool = False           # an upload that broke off: the channel was looked at and it is not there


@router.get("/youtube/own")
def youtube_own(db: Session = Depends(get_db)):
    from ..crosspost import own
    return {"folder": str(own.folder()), "videos": own.rows(db)}


@router.post("/youtube/own")
def youtube_own_add(body: OwnBody, db: Session = Depends(get_db)):
    """One of his own long videos, waiting in AK Studio/YouTube, goes up as it is."""
    from ..crosspost import own
    if not xp.connected(db, "youtube"):
        raise HTTPException(400, "Connect YouTube first")
    try:
        return own.ask(db, body.name, body.size, body.title, body.description, body.tags, body.again)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/youtube/long")
def youtube_long(theme: str | None = None, db: Session = Depends(get_db)):
    """Long-video factory: schedule, next slot, next theme preview (clips + estimated length), history."""
    from ..crosspost import compile as xc
    if theme and not xc.valid_key(theme.strip().lower()):
        raise HTTPException(400, f"Unknown theme '{theme}'")
    return xc.overview(db, theme.strip().lower() if theme else None)


@router.post("/youtube/long/settings")
def youtube_long_settings(body: dict, db: Session = Depends(get_db)):
    """{days?: ["tue","fri"], hour_bh?: 0-23 (Bahrain), enabled?: bool, rotation?: [theme keys]}"""
    from ..crosspost import compile as xc
    try:
        saved = xc.save_schedule(db, body)
    except ValueError as e:
        db.rollback()
        raise HTTPException(400, str(e)) from e
    activity.log(db, "crossposter", "Long-video schedule changed by the owner", "ok", evidence=saved)
    db.commit()
    return xc.overview(db)


class MetaItem(BaseModel):
    media_id: int
    title: str | None = None
    description: str | None = None


class MetaBody(BaseModel):
    items: list[MetaItem]


@router.post("/meta")
def set_meta(body: MetaBody, db: Session = Depends(get_db)):
    """Owner/team titles and descriptions for YouTube (used for new uploads and by /youtube/refresh)."""
    from ..models import Media
    n = 0
    for it in body.items[:200]:
        m = db.get(Media, it.media_id)
        if not m:
            continue
        xp.set_meta(db, m, it.title, it.description)
        n += 1
    activity.log(db, "crossposter", f"YouTube titles set for {n} Reels", "ok")
    db.commit()
    return {"saved": n}


@router.post("/scan-now")
def scan_now(db: Session = Depends(get_db)):
    enqueue(db, "crosspost_scan", {}, priority=3, dedupe_key="crosspost_scan:owner", trigger="owner")
    db.commit()
    return {"queued": True}


# --------------------------------------------------------------------------- 2.0.47 channel inventory / analytics / revive
@router.get("/youtube/inventory")
def youtube_inventory(page: int = 1, per_page: int = 50, kind: str = "all", raw: bool | None = None,
                      db: Session = Depends(get_db)):
    from ..crosspost import inventory
    if kind not in ("all", "short", "long"):
        raise HTTPException(400, "kind must be all, short or long")
    return {"summary": inventory.summary(db), **inventory.page(db, page, per_page, kind, raw)}


class InventoryRefresh(BaseModel):
    recent_only: bool = False


@router.post("/youtube/inventory/refresh")
def youtube_inventory_refresh(body: InventoryRefresh | None = None, db: Session = Depends(get_db)):
    from ..crosspost import inventory
    if not youtube.connected(db):
        raise HTTPException(400, "Connect YouTube first")
    recent = bool(body and body.recent_only)
    if inventory._age_s(inventory.load(db).get("recent_at" if recent else "full_at")) < 120:
        return {"result": {"skipped": "read less than 2 minutes ago"}, "summary": inventory.summary(db)}
    db.commit()
    try:
        r = inventory.refresh(db, recent_only=recent, force=True)
    except (xp.NotConnected, xp.PublishError, ValueError) as e:
        db.rollback()
        raise HTTPException(400, str(e)) from e
    activity.log(db, "crossposter", "YouTube channel read (owner)", "ok", source="youtube_data_api",
                 result=f"{r.get('videos')} videos")
    db.commit()
    return {"result": r, "summary": inventory.summary(db)}


@router.get("/youtube/analytics")
def youtube_analytics(refresh: bool = False, db: Session = Depends(get_db)):
    from ..crosspost import analytics
    rep = analytics.fetch(db, force=refresh) if youtube.connected(db) else {"available": False,
                                                                          "reason": "YouTube not connected"}
    rep = {k: v for k, v in rep.items() if k != "ts"}
    db.commit()
    return {"can_read": analytics.can_read(db), "analytics": rep, "ypp": analytics.ypp(db)}


@router.get("/youtube/revive")
def youtube_revive(page: int = 1, per_page: int = 20, kind: str = "all", compute: bool = True,
                   db: Session = Depends(get_db)):
    from ..crosspost import revive
    if kind not in ("all", "short", "long"):
        raise HTTPException(400, "kind must be all, short or long")
    return revive.overview(db, page, per_page, kind, compute=compute)


class ReviveApply(BaseModel):
    limit: int = 20


@router.post("/youtube/revive/apply")
def youtube_revive_apply(body: ReviveApply, db: Session = Depends(get_db)):
    """The owner pressed Apply: proposals above the confidence threshold are written by the Cross-poster's
    youtube_revive job (policy publish_approved, daily cap, history for rollback)."""
    if not youtube.connected(db):
        raise HTTPException(400, "Connect YouTube first")
    if not youtube.can_edit(db):
        raise HTTPException(400, "Reconnect YouTube once to allow editing titles (Connect YouTube)")
    limit = max(1, min(200, int(body.limit)))
    j = enqueue(db, "youtube_revive", {"manual": True, "limit": limit}, priority=4, dedupe_key="youtube_revive:owner",
                trigger="owner")
    activity.log(db, "crossposter", "Owner pressed Apply for old YouTube videos", "ok", evidence={"limit": limit})
    db.commit()
    return {"queued": True, "job_id": j.id if j else None, "limit": limit}


class ReviveRollback(BaseModel):
    video_id: str | None = None
    playlist_id: str | None = None


@router.post("/youtube/revive/rollback")
def youtube_revive_rollback(body: ReviveRollback, db: Session = Depends(get_db)):
    from ..crosspost import revive
    if not (body.video_id or body.playlist_id):
        raise HTTPException(400, "Send video_id or playlist_id")
    db.commit()
    try:
        out = revive.rollback(db, video_id=body.video_id, playlist_id=body.playlist_id)
    except revive.Refused as e:
        raise HTTPException(404, str(e)) from e
    except (xp.NotConnected, xp.PublishError) as e:
        db.rollback()
        raise HTTPException(400, str(e)) from e
    db.commit()
    return out


# --------------------------------------------------------------------------- OAuth callbacks (public, state-checked)
def _page(title: str, body: str, status: int = 200) -> HTMLResponse:
    back = f"http://127.0.0.1:{get_config().boot.port}/#/crosspost"
    return HTMLResponse(
        "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
        "<body style='font:16px -apple-system,Segoe UI,Tahoma,sans-serif;background:#0b0d14;color:#e8e9ef;"
        "display:flex;min-height:100vh;align-items:center;justify-content:center;margin:0'>"
        "<div style='max-width:520px;padding:28px;border:1px solid #2a2a33;border-radius:12px;background:#12141d'>"
        f"<h2 style='margin-top:0'>{_html.escape(title)}</h2>{body}"
        f"<p><a style='color:#ff6b81' href='{back}'>Back to AK Growth Studio · ارجع للبرنامج</a></p></div>", status)


@public.get("/youtube/callback", response_class=HTMLResponse)
def youtube_callback(code: str | None = None, state: str | None = None, error: str | None = None,
                     db: Session = Depends(get_db)):
    if error or not code:
        return _page("YouTube was not connected", f"<p>{_html.escape(error or 'No code from Google')}</p>", 400)
    try:
        ch = youtube.finish(db, code, state or "")
    except (ValueError, xp.NotConnected, xp.PublishError) as e:
        db.rollback()
        return _page("YouTube was not connected", f"<p>{_html.escape(str(e))}</p>", 400)
    activity.log(db, "crossposter", "YouTube connected", "ok", evidence={"channel": ch.get("title")})
    db.commit()
    return _page("YouTube connected · تم ربط يوتيوب",
                 f"<p>Channel: <b>{_html.escape(ch.get('title') or '')}</b></p>"
                 "<p>New Reels you post on Instagram will go to this channel when Cross-post is on.</p>")


@public.get("/tiktok/callback/", response_class=HTMLResponse)
@public.get("/tiktok/callback", response_class=HTMLResponse)
def tiktok_callback(code: str | None = None, state: str | None = None, error: str | None = None,
                    error_description: str | None = None, db: Session = Depends(get_db)):
    if error or not code:
        return _page("TikTok was not connected", f"<p>{_html.escape(error_description or error or 'No code from TikTok')}</p>", 400)
    try:
        acct = tiktok.finish(db, code, state or "")
    except (ValueError, xp.NotConnected, xp.PublishError) as e:
        db.rollback()
        return _page("TikTok was not connected", f"<p>{_html.escape(str(e))}</p>", 400)
    activity.log(db, "crossposter", "TikTok connected", "ok", evidence={"account": acct.get("display_name")})
    db.commit()
    return _page("TikTok connected · تم ربط تيك توك",
                 f"<p>Account: <b>{_html.escape(acct.get('display_name') or '')}</b></p>"
                 "<p>New Reels will be sent to your TikTok inbox; open TikTok and press Post.</p>")
