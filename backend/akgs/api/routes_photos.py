"""Photo posts waiting for his approval (/api/photos). Owner-only, like the studio routes. Approving only queues the upload."""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import settings
from ..ig.publish import PROGRESS
from ..models import PublishItem
from ..studio import photos
from .deps import Auth, get_db

router = APIRouter(prefix="/api/photos", dependencies=[Auth])


def _row(p: dict, db: Session) -> dict:
    out = {k: p.get(k) for k in ("id", "title", "caption", "place", "sizes", "order", "status", "note", "error", "goes_up_at", "published_at", "url", "rev", "created_at")}
    item = db.get(PublishItem, p.get("publish_item_id") or 0) if p["status"] == "approved" else None
    out["uploading"] = PROGRESS.get(item.id) or ({"pct": 0, "step": ""} if item.status in ("uploading", "processing") else None) if item else None
    return out


def _do(f, *a, **k) -> dict:
    try:
        return f(*a, **k)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("")
def page(db: Session = Depends(get_db)):
    problems = photos.scan()
    photos.refresh(db)
    return {"posts": [_row(p, db) for p in photos.posts()], "problems": problems, "free": photos.free_day(db).isoformat(timespec="minutes"),
            "autopilot": bool(settings.get(db, "autopilot.enabled")), "mode": settings.get(db, "publishing.mode")}


@router.get("/{pid}/{n}")
def picture(pid: str, n: int, small: bool = False):
    try:
        f = photos.picture(pid, n, small)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    if not f.is_file():
        raise HTTPException(404, "the file is gone")
    return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


class Approve(BaseModel):
    caption: str = Field(max_length=2200)
    order: list[int] = Field(max_length=photos.MAX)
    at: str | None = Field(default=None, max_length=25)          # Bahrain time, as the page shows it; empty = the next free day


@router.post("/{pid}/approve")
def approve(pid: str, b: Approve, db: Session = Depends(get_db)):
    at = None
    if b.at:
        try:
            at = datetime.fromisoformat(b.at).replace(tzinfo=None) - timedelta(hours=3)
        except ValueError as e:
            raise HTTPException(400, "unknown time") from e
    return _row(_do(photos.approve, db, pid, caption=b.caption, order=b.order, at=at), db)


@router.post("/{pid}/unapprove")
def unapprove(pid: str, db: Session = Depends(get_db)):
    return _row(_do(photos.take_back, db, pid), db)


class Reject(BaseModel):
    note: str | None = Field(default=None, max_length=500)


@router.post("/{pid}/reject")
def reject(pid: str, b: Reject, db: Session = Depends(get_db)):
    return _row(_do(photos.reject, db, pid, b.note), db)
