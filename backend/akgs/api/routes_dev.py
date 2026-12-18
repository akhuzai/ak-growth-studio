"""Developer page backend: propose / approve / revert hot patches (see akgs/hotpatch.py).

Proposing is harmless (nothing runs). Approve / revert / enable are owner actions: signed-in session, CSRF,
and only from this computer (never from the phone or the LAN).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import hotpatch
from ..security.core import audit
from .deps import Auth, client_ip, get_db

router = APIRouter(prefix="/api/dev", dependencies=[Auth])


def _local(request: Request) -> None:
    if client_ip(request) not in ("127.0.0.1", "::1"):
        raise HTTPException(403, "This page works from the computer that runs the app only")
    if request.headers.get("x-forwarded-for"):
        raise HTTPException(403, "Not allowed through a proxy")


def _enabled() -> None:
    if not hotpatch.load_state().get("enabled"):
        raise HTTPException(403, "Developer mode is off. Turn it on first (owner only).")


class FileIn(BaseModel):
    path: str
    content: str
    note: str = ""


class PathIn(BaseModel):
    path: str | None = None


class EnableIn(BaseModel):
    enabled: bool


@router.get("/status")
def status(request: Request):
    _local(request)
    s = hotpatch.load_state()
    return {"base_version": hotpatch.__version__, "version": hotpatch.effective_version(), "level": s["level"],
            "enabled": s["enabled"], "unconfirmed": s["unconfirmed"], "active": hotpatch.active_files(),
            "pending": hotpatch.pending(), "history": s["history"][-30:]}


@router.post("/enable")
def enable(body: EnableIn, request: Request, db: Session = Depends(get_db)):
    _local(request)
    s = hotpatch.load_state()
    s["enabled"] = body.enabled
    hotpatch.save_state(s)
    audit(db, "dev_mode_changed", client_ip(request), "warning", enabled=body.enabled)
    return {"enabled": body.enabled}


@router.get("/files")
def files(request: Request):
    _local(request)
    _enabled()
    return hotpatch.tree()


@router.get("/file")
def read_file(path: str, request: Request):
    _local(request)
    _enabled()
    try:
        p = hotpatch._norm(path)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"path": p, "content": hotpatch.current_text(p), "protected": hotpatch.is_protected(p)}


@router.post("/propose")
def propose(body: FileIn, request: Request, db: Session = Depends(get_db)):
    _local(request)
    _enabled()
    try:
        r = hotpatch.propose(body.path, body.content, body.note)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    audit(db, "dev_patch_proposed", client_ip(request), "warning", path=r["path"], note=r["note"])
    return r


@router.post("/approve/{pid}")
def approve(pid: str, request: Request, db: Session = Depends(get_db)):
    _local(request)
    _enabled()
    try:
        r = hotpatch.approve(pid)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    audit(db, "dev_patch_approved", client_ip(request), "warning", **r)
    db.commit()
    hotpatch.restart_soon()
    return {**r, "restarting": True}


@router.post("/approve-all")
def approve_all(request: Request, db: Session = Depends(get_db)):
    """One approval for every waiting proposal, then a single restart."""
    _local(request)
    _enabled()
    done = []
    for pr in hotpatch.pending():
        try:
            r = hotpatch.approve(pr["id"])
        except ValueError as e:
            raise HTTPException(400, f"{pr.get('path')}: {e}") from e
        audit(db, "dev_patch_approved", client_ip(request), "warning", **r)
        done.append(r["path"])
    if not done:
        raise HTTPException(400, "nothing is waiting")
    db.commit()
    hotpatch.restart_soon()
    return {"approved": done, "restarting": True}


@router.post("/reject/{pid}")
def reject(pid: str, request: Request, db: Session = Depends(get_db)):
    _local(request)
    hotpatch.reject(pid)
    audit(db, "dev_patch_rejected", client_ip(request), "info", id=pid)
    return {"ok": True}


@router.post("/revert")
def revert(body: PathIn, request: Request, db: Session = Depends(get_db)):
    _local(request)
    _enabled()
    try:
        r = hotpatch.revert(body.path)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    audit(db, "dev_patch_reverted", client_ip(request), "warning", path=body.path or "all")
    db.commit()
    hotpatch.restart_soon()
    return {**r, "restarting": True}
