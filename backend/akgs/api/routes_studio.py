"""Video editor API (/api/studio): analysis status, the searchable moments library, recut drafts, publish/discard.
Owner-only (session + CSRF), like the cross-post routes. Publishing only queues the editor's studio_publish job."""
from __future__ import annotations

import shutil
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import activity, settings
from ..jobs.core import enqueue
from ..models import Media
from ..studio import daily, edits, factory, plate, recut, rescue, service
from ..security.core import PathNotAllowed, safe_resolve
from .deps import Auth, get_db

router = APIRouter(prefix="/api/studio", dependencies=[Auth])


def _public(side: dict) -> dict:
    out = {k: side.get(k) for k in ("id", "series", "car", "created_at", "updated_at", "width", "height", "duration",
                                     "sources", "estimate", "estimate_note", "title", "description", "tags", "status",
                                     "qc", "video_id", "url", "published_at", "error", "media_id", "original", "difference", "loop",
                                     "approved_at", "goes_up_at",
                                     "caption", "collaborators", "user_tags", "target", "place", "invite_by_hand", "plate")}
    if plate.busy(side):
        out["plate"] = {**side["plate"], "pct": round(100 * plate.PROGRESS.get(side["id"], 0))}
    out["file_name"] = (side.get("file") or "").rsplit("/", 1)[-1] or None
    return out


@router.get("/status")
def status(db: Session = Depends(get_db)):
    return service.status(db)


@router.get("/moments")
def moments(series: str | None = None, car: str | None = None, kind: str | None = None, min_score: int = 0,
            limit: int = 50, db: Session = Depends(get_db)):
    rows = recut.library(db)
    if series:
        if series not in recut.SERIES:
            raise HTTPException(400, f"unknown series '{series}'")
        rows = [r for r in rows if r["kind"] in recut.SERIES[series]["kinds"]]
    if kind:
        rows = [r for r in rows if r["kind"] == kind]
    if car:
        rows = [r for r in rows if car.lower() in (r["car"] or "").lower()]
    rows = [r for r in rows if r["score"] >= min_score][:max(1, min(500, limit))]
    keep = ("key", "media_id", "asset_id", "start", "end", "peak", "kind", "score", "components", "car", "car_source",
            "caption", "permalink", "views", "video_score")
    cars = sorted({r["car"] for r in recut.library(db) if r["car"]}) if not car else None
    return {"items": [{k: r.get(k) for k in keep} for r in rows], "cars": cars,
            "note": "estimate from measured signals and your past results - not a promise of views"}


@router.get("/recuts")
def recuts():
    return {"items": [_public(s) for s in recut.all_recuts()]}


class MakeBody(BaseModel):
    series: str
    car: str | None = None


@router.post("/recuts/make")
def make(body: MakeBody, db: Session = Depends(get_db)):
    if body.series not in recut.SERIES:
        raise HTTPException(400, f"unknown series '{body.series}'")
    if body.series == "car" and not (body.car or "").strip():
        raise HTTPException(400, "choose a car")
    enqueue(db, "studio_recut", {"series": body.series, "car": (body.car or "").strip() or None}, priority=4,
            dedupe_key=f"studio_recut:{body.series}:{(body.car or '').lower()}", trigger="owner")
    activity.log(db, "editor", "Owner asked for a new recut", "ok", evidence={"series": body.series, "car": body.car})
    return {"queued": True}


@router.get("/rescue")
def rescue_list(limit: int = 50, db: Session = Depends(get_db)):
    out = rescue.overview(db, max(1, min(500, limit)))
    out["drafts"] = [_public(s) for s in rescue.drafts()]
    return out


class RescueBody(BaseModel):
    media_id: int | None = None


@router.post("/rescue/make")
def rescue_make(body: RescueBody | None = None, db: Session = Depends(get_db)):
    mid = body.media_id if body else None
    if not rescue.room_today():
        raise HTTPException(400, "Enough new edits are waiting or were made today")
    if mid is not None and not any(c["media_id"] == mid for c in rescue.candidates(db, include_refused=True)["items"]):
        raise HTTPException(400, "This Reel is not a rescue candidate")
    enqueue(db, "studio_rescue", {"media_id": mid} if mid is not None else {}, priority=4,
            dedupe_key=f"studio_rescue:{mid or 'next'}", trigger="owner")
    activity.log(db, "editor", "Owner asked for a rescue edit", "ok", evidence={"media_id": mid})
    return {"queued": True}


@router.get("/recuts/{rid}/file")
def recut_file(rid: str):
    """The finished draft itself, to watch it before publishing."""
    try:
        p = safe_resolve(recut.load(rid).get("file") or "", [recut.recuts_dir()])
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    except PathNotAllowed as e:
        raise HTTPException(403) from e
    if not p.is_file():
        raise HTTPException(404, "the file is gone")
    return FileResponse(p, media_type="video/mp4", headers={"Cache-Control": "private, max-age=3600"})


@router.post("/reels/{media_id}/save")
def save_reel(media_id: int, db: Session = Depends(get_db)):
    """Owner asked for one of his own Reels as a file: a copy from the official API goes to Movies/AK Reels.
    Never overwrites and never publishes; that folder is not watched, so it is not imported again."""
    from ..crosspost import core as xp
    m = db.get(Media, media_id)
    if m is None or not xp.is_reel(m):
        raise HTTPException(404, "no such Reel")
    try:
        path, source, note = xp.source_file(db, m)
    except (xp.NoFile, xp.PublishError) as e:
        raise HTTPException(400, str(e)) from e
    home = Path.home()
    base = next((home / n for n in ("Movies", "Videos") if (home / n).is_dir()), home) / "AK Reels"
    base.mkdir(parents=True, exist_ok=True)
    out = base / f"reel_{m.id}{path.suffix.lower() or '.mp4'}"
    if not out.exists():
        tmp = out.with_suffix(".part")
        shutil.copyfile(path, tmp)
        tmp.replace(out)
    activity.log(db, "editor", "Reel saved to the owner's Movies folder", "ok", evidence={"media_id": m.id, "source": source})
    return {"path": str(out), "source": source, "note": note, "size": out.stat().st_size}


class EditBody(BaseModel):
    commit: str
    name: str
    sha256: str
    title: str
    description: str
    tags: list[str] = []


@router.post("/edits/import")
def import_edit(body: EditBody, db: Session = Depends(get_db)):
    """Add a finished edit from the project's own repo to the Editor page (never publishes)."""
    try:
        return _public(edits.add(db, **body.model_dump()))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except httpx.HTTPError as e:
        raise HTTPException(502, f"download failed: {e}") from e


@router.get("/desk")
def desk(db: Session = Depends(get_db)):
    out = factory.desk(db)
    return {**out, **{k: [_public(s) for s in out[k]] for k in ("daily", "daily_line", "waiting", "line", "published")}}


class DailyBody(BaseModel):
    caption: str
    collaborators: list[str] = []
    user_tags: list[str] = []


@router.post("/daily/refresh")
def refresh_daily(db: Session = Depends(get_db)):
    """Prepare the next daily Reels and look up the people again now (never publishes)."""
    enqueue(db, "studio_daily", {}, priority=4, dedupe_key="studio_daily:owner", trigger="owner")
    return {"queued": True}


class OrderBody(BaseModel):
    ids: list[str]


@router.post("/daily/arrange")
def arrange_daily(body: OrderBody, db: Session = Depends(get_db)):
    """New days, in this order, for Reels he already approved."""
    try:
        return [_public(s) for s in daily.arrange(db, body.ids)]
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/daily/{rid}/approve")
def approve_daily(rid: str, body: DailyBody, db: Session = Depends(get_db)):
    """The owner's approval of one Instagram Reel, with this caption and these people."""
    try:
        return _public(daily.approve(db, rid, **body.model_dump()))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


class PeopleBody(BaseModel):
    collaborators: list[str] = []
    user_tags: list[str] = []
    place: str | None = None
    car: str | None = None


@router.post("/daily/{rid}/people")
def people_daily(rid: str, body: PeopleBody, db: Session = Depends(get_db)):
    """Other tags, Collab partners and place on a Reel he already approved. Approves nothing."""
    try:
        return _public(daily.people(db, rid, **body.model_dump()))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/daily/{rid}/unapprove")
def unapprove_daily(rid: str, db: Session = Depends(get_db)):
    try:
        return _public(daily.take_back(db, rid))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/recuts/{rid}/plate")
def hide_plate(rid: str, db: Session = Depends(get_db)):
    """His button: blur the car's number plate all through this video, before he decides on it."""
    try:
        return _public(plate.ask(db, rid))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/recuts/{rid}/plate/undo")
def show_plate(rid: str):
    try:
        return _public(plate.undo(rid))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/recuts/{rid}/approve")
def approve(rid: str, db: Session = Depends(get_db)):
    """The owner's approval: it goes up by itself at the next free time."""
    try:
        return _public(factory.approve(db, rid))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/recuts/{rid}/unapprove")
def unapprove(rid: str, db: Session = Depends(get_db)):
    try:
        return _public(factory.unapprove(db, rid))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/recuts/{rid}/publish")
def publish(rid: str, db: Session = Depends(get_db)):
    from ..crosspost import youtube
    if not youtube.connected(db):
        raise HTTPException(400, "Connect YouTube first (Cross-post page)")
    try:
        out = recut.request_publish(db, rid, owner=True)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    activity.log(db, "editor", "Owner pressed Publish on a recut", "ok", evidence={"recut": rid})
    return out


class DiscardBody(BaseModel):
    reason: str | None = None


@router.post("/recuts/{rid}/discard")
def discard(rid: str, body: DiscardBody | None = None, db: Session = Depends(get_db)):
    """His "no", also after he approved it: the video never comes back (its footage counts as used) and the next one is made at once.
    The reason is what the editors learn from."""
    from ..office import memory
    try:
        side = recut.load(rid)
        if side.get("series") == daily.SERIES and side.get("publish_item_id"):
            daily.take_back(db, rid)
        side = recut.discard(rid)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    memory.decide(db, "video", rid, "rejected", features=memory.features_of(side), note=body.reason if body else None)
    enqueue(db, "health_check", {}, priority=6, dedupe_key="health_check:owner", trigger="owner")      # its failed upload is no problem any more
    if side.get("series") == daily.SERIES:
        enqueue(db, "studio_daily", {}, priority=6, dedupe_key="studio_daily:owner", trigger="owner")
    return _public(side)


@router.post("/settings")
def save_settings(body: dict, db: Session = Depends(get_db)):
    for k, v in (body or {}).items():
        if k == "auto_publish_recuts":
            settings.set_(db, recut.K_AUTO, bool(v))
        elif k == "recuts_per_day":
            if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 10:
                raise HTTPException(400, "Recuts per day must be 0 to 10")
            settings.set_(db, recut.K_PER_DAY, v)
        else:
            raise HTTPException(400, f"Unknown studio setting '{k}'")
    if body:
        activity.log(db, "editor", "Video editor settings changed by the owner", "ok", evidence=body)
    return service.status(db)
