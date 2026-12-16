"""The studio ("company") board: employees, videos in production, the approval card."""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import activity, company, settings
from ..jobs.core import enqueue
from ..models import ActivityLog, EditPreview, LocalAsset, Production, PublishItem, WatchedFolder, utcnow
from .deps import Auth, client_ip, get_db, iso, row

router = APIRouter(prefix="/api/company", dependencies=[Auth])

STAGE_TO_EMPLOYEE = {"queued": "producer", "analyzing": "video_director", "editing": "editor",
                     "writing": "caption_specialist", "collabs": "partnerships", "scheduling": "publishing_strategist",
                     "ready": "producer", "approved": "publishing_strategist"}


def _prod(db: Session, p: Production, full: bool = False) -> dict:
    a = db.get(LocalAsset, p.asset_id)
    d = row(p, ["id", "asset_id", "stage", "best_preview_id", "summary", "error", "created_at", "updated_at",
                "suggested_time", "time_note", "publish_item_id"])
    d["filename"] = a.filename if a else None
    d["thumb"] = f"/api/files/asset/{a.id}" if a and a.thumb_path else None
    d["probe"] = {k: (a.probe or {}).get(k) for k in ("width", "height", "fps", "duration", "vcodec", "bit_rate", "size")} if a else {}
    d["last_step"] = (p.steps or [{}])[-1]
    d["progress"] = company.progress(p)
    if full:
        d["steps"] = p.steps or []
        d["options"] = [{**o, "url": f"/api/files/preview/{o['preview_id']}" if o.get("preview_id") else
                         (f"/api/files/proxy/{a.id}" if a and a.proxy_path else None)} for o in (p.options or [])]
        d["captions"] = p.captions or []
        d["collaborators"] = p.collaborators or []
        d["user_tags"] = p.user_tags or []
        if p.publish_item_id:
            it = db.get(PublishItem, p.publish_item_id)
            d["publish"] = row(it, ["status", "scheduled_for", "error", "published_ig_media_id"]) if it else None
    return d


@router.get("")
def board(db: Session = Depends(get_db)):
    company.sync_published(db)  # a failed/finished upload shows up here at once, not only after the next publish job
    db.commit()
    prods = db.query(Production).order_by(Production.id.desc()).limit(60).all()
    since = utcnow() - timedelta(days=1)
    busy = {STAGE_TO_EMPLOYEE[p.stage] for p in prods if p.stage in STAGE_TO_EMPLOYEE and p.stage not in ("ready", "approved")}
    team = []
    for e in company.EMPLOYEES:
        done = sum(1 for p in prods for s in (p.steps or []) if s.get("employee") == e["key"] and s.get("at", "") >= since.isoformat())
        team.append({**e, "working": e["key"] in busy, "steps_24h": done})
    inbox_id = settings.get(db, "company.inbox_folder_id")
    inbox = db.get(WatchedFolder, inbox_id) if inbox_id else None
    return {"team": team, "productions": [_prod(db, p) for p in prods],
            "counts": {s: sum(1 for p in prods if p.stage == s) for s in company.STAGES + ["failed", "rejected"]},
            "auto": bool(settings.get(db, "company.auto_produce")),
            "inbox": {"path": inbox.path, "available": inbox.available} if inbox and inbox.enabled else None,
            "publishing_mode": settings.get(db, "publishing.mode"),
            "caption_footer": settings.get(db, "company.caption_footer"),
            "extra_hashtags": settings.get(db, "company.extra_hashtags")}


@router.get("/productions/{pid}")
def production(pid: int, db: Session = Depends(get_db)):
    p = db.get(Production, pid)
    if not p:
        raise HTTPException(404)
    return _prod(db, p, full=True)


class ProduceIn(BaseModel):
    asset_id: int


@router.post("/produce")
def produce(body: ProduceIn, db: Session = Depends(get_db)):
    a = db.get(LocalAsset, body.asset_id)
    if not a or a.kind != "video":
        raise HTTPException(404, "video not found")
    p = company.create(db, a, by="owner")
    return {"id": p.id, "stage": p.stage}


@router.post("/inbox")
def make_inbox(db: Session = Depends(get_db)):
    """Create the studio inbox folder (Movies/AK Studio on Mac, Videos/AK Studio on Windows) and watch it."""
    home = Path.home()
    base = home / "Movies" if (home / "Movies").exists() else home / "Videos" if (home / "Videos").exists() else home
    path = base / "AK Studio"
    path.mkdir(parents=True, exist_ok=True)
    f = db.query(WatchedFolder).filter_by(path=str(path)).first()
    if not f:
        f = WatchedFolder(path=str(path), label="AK Studio inbox", recursive=False, is_publish_folder=True)
        db.add(f)
        db.flush()
    f.enabled = True
    settings.set_(db, "company.inbox_folder_id", f.id)
    enqueue(db, "folder_scan", {"folder_id": f.id}, priority=6, dedupe_key=f"fscan:{f.id}", trigger="owner")
    from ..media.service import watcher
    watcher.start([(x.id, x.path) for x in db.query(WatchedFolder).filter_by(enabled=True)])
    activity.log(db, "studio_producer", "Studio inbox ready", "ok", result=str(path))
    return {"path": str(path)}


class ApproveIn(BaseModel):
    preview_id: int | None = None
    caption: str = Field(min_length=1, max_length=2200)
    collaborators: list[str] = []
    user_tags: list[str] = []
    scheduled_for: str | None = None  # Bahrain local "YYYY-MM-DDTHH:MM"; empty = now
    trial: bool = False
    cover_s: float | None = None      # cover frame, seconds into the chosen version
    enable_publishing: bool = False   # the owner ticked "upload only with my approval" (approved_queue mode)


@router.post("/productions/{pid}/approve")
def approve(pid: int, body: ApproveIn, request: Request, db: Session = Depends(get_db)):
    p = db.get(Production, pid)
    if not p:
        raise HTTPException(404)
    if settings.get(db, "publishing.mode") == "prepare_only":
        if not body.enable_publishing:
            raise HTTPException(409, "publishing_off")
        settings.set_(db, "publishing.mode", "approved_queue")  # still: nothing uploads without an approval like this
    when = None
    if body.scheduled_for:
        try:
            when = datetime.fromisoformat(body.scheduled_for) - timedelta(hours=3)
        except ValueError:
            raise HTTPException(400, "bad time")
    try:
        item = company.approve(db, p, preview_id=body.preview_id, caption=body.caption,
                               collaborators=body.collaborators, user_tags=body.user_tags, scheduled_for=when,
                               trial=body.trial, cover_s=body.cover_s)
    except ValueError as e:
        raise HTTPException(400, str(e))
    from ..security.core import audit
    audit(db, "publish_approved", client_ip(request), item=item.id, production=p.id)
    return {"publish_item_id": item.id, "scheduled_for": iso(item.scheduled_for)}


@router.post("/productions/{pid}/reject")
def reject(pid: int, db: Session = Depends(get_db)):
    p = db.get(Production, pid)
    if not p:
        raise HTTPException(404)
    if p.stage in ("approved", "published"):
        raise HTTPException(400, "already approved")
    p.stage = "rejected"
    company._step(p, "producer", "Skipped by you", "done")
    return {"ok": True}


@router.post("/productions/{pid}/retry")
def retry(pid: int, db: Session = Depends(get_db)):
    p = db.get(Production, pid)
    if not p:
        raise HTTPException(404)
    if p.stage in ("failed", "rejected"):
        p.stage, p.error = "queued", None
    elif p.stage == "ready":
        p.stage = "editing"  # make the cuts and captions again
    company._step(p, "producer", "Started again by you", "running")
    enqueue(db, "company_produce", {"production_id": p.id}, priority=4, dedupe_key=f"produce:{p.id}", trigger="owner")
    return {"ok": True}
