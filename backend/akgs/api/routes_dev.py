"""Developer page backend: propose / approve / revert hot patches (see akgs/hotpatch.py).

Proposing is harmless (nothing runs). Approve / reject / revert are owner actions: signed-in session, CSRF, from this computer
or from a phone that the owner allowed on this computer first (22 Dec 2026: "from the phone I need full access"). New code can
still only be proposed on this computer, and only this computer can allow a phone or switch developer mode.
"""
from __future__ import annotations

import hashlib

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import hotpatch, settings
from ..models import AuthSession, Device
from ..security.core import audit
from .deps import Auth, client_ip, get_db

router = APIRouter(prefix="/api/dev", dependencies=[Auth])


def _local(request: Request) -> None:
    if client_ip(request) not in ("127.0.0.1", "::1"):
        raise HTTPException(403, "This page works from the computer that runs the app only")
    if request.headers.get("x-forwarded-for"):
        raise HTTPException(403, "Not allowed through a proxy")


K_PHONES = "dev.phones"              # device ids; written only by /phones below, never through the settings API


def _owner_device(request: Request, db: Session, s: AuthSession) -> None:
    if client_ip(request) in ("127.0.0.1", "::1") and not request.headers.get("x-forwarded-for"):
        return
    if request.headers.get("x-forwarded-for"):
        raise HTTPException(403, "Not allowed through a proxy")
    if s.device_id not in (settings.get(db, K_PHONES) or []):
        raise HTTPException(403, "This phone is not allowed yet. On the computer, open App updates and allow it once.")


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
def status(request: Request, sess: AuthSession = Auth, db: Session = Depends(get_db)):
    _owner_device(request, db, sess)
    s = hotpatch.load_state()
    here = client_ip(request) in ("127.0.0.1", "::1")
    ok = settings.get(db, K_PHONES) or []
    phones = [{"id": d.id, "name": d.name, "agent": (d.user_agent or "")[:120], "ip": d.last_ip, "last_seen": d.last_seen.isoformat() + "Z", "allowed": d.id in ok}
              for d in db.query(Device).filter(Device.revoked.is_(False)).order_by(Device.last_seen.desc()) if d.last_ip not in ("127.0.0.1", "::1", None)][:12] if here else []
    return {"here": here, "phones": phones, "base_version": hotpatch.__version__, "version": hotpatch.effective_version(), "level": s["level"],
            "enabled": s["enabled"], "unconfirmed": s["unconfirmed"], "active": hotpatch.all_active(),
            "pending": hotpatch.pending(), "history": s["history"][-30:]}


@router.post("/enable")
def enable(body: EnableIn, request: Request, db: Session = Depends(get_db)):
    _local(request)
    s = hotpatch.load_state()
    s["enabled"] = body.enabled
    hotpatch.save_state(s)
    audit(db, "dev_mode_changed", client_ip(request), "warning", enabled=body.enabled)
    return {"enabled": body.enabled}


class PhoneIn(BaseModel):
    device_id: int
    allowed: bool


@router.post("/phones")
def phones(body: PhoneIn, request: Request, db: Session = Depends(get_db)):
    """Allow one signed-in phone to approve updates, or take it back. Only on this computer."""
    _local(request)
    d = db.get(Device, body.device_id)
    if d is None or d.revoked:
        raise HTTPException(404, "no such device")
    ids = {i for i in settings.get(db, K_PHONES) or [] if i != d.id} | ({d.id} if body.allowed else set())
    settings.set_(db, K_PHONES, sorted(ids))
    audit(db, "dev_phone_changed", client_ip(request), "warning", device=d.name, allowed=body.allowed)
    return {"allowed": sorted(ids)}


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


class UiIn(BaseModel):
    name: str
    note: str = ""
    sha256: str | None = None


@router.post("/propose-ui")
def propose_ui(body: UiIn, request: Request, db: Session = Depends(get_db)):
    """Fetch a built UI bundle from the project's GitHub repo and list it for approval. Nothing is activated here."""
    _local(request)
    _enabled()
    try:
        data = hotpatch.fetch_ui(body.name)
        if body.sha256 and hashlib.sha256(data).hexdigest() != body.sha256.lower():
            raise ValueError("the downloaded bundle does not match the expected checksum")
        r = hotpatch.propose_ui(data, body.name, body.note)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:  # noqa: BLE001 - network problems
        raise HTTPException(502, f"could not download the UI bundle: {e}") from e
    audit(db, "dev_patch_proposed", client_ip(request), "warning", path=r["path"], note=r["note"])
    return {k: v for k, v in r.items() if k != "content"}


@router.get("/recovery", response_class=HTMLResponse)
def recovery(request: Request):
    """Plain page that works even when a new UI bundle is broken: shows the state and can revert it."""
    _local(request)
    return HTMLResponse("""<!doctype html><meta charset=utf-8><title>Recovery</title><body style="font:16px system-ui;max-width:560px;margin:40px auto">
<h2>AK Growth Studio - recovery</h2><p id=s>loading...</p>
<button id=b style="padding:10px 16px;font-size:16px">Remove the UI change and restart</button> <a href="/">Open the app</a>
<script>
(async()=>{const st=await (await fetch('/api/dev/status')).json();
document.getElementById('s').textContent='Version '+st.version+' - active changes: '+(st.active.join(', ')||'none');
document.getElementById('b').onclick=async()=>{const c=(await (await fetch('/api/auth/state')).json()).csrf;
const r=await fetch('/api/dev/revert',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':c},body:JSON.stringify({path:'ui/bundle'})});
document.getElementById('s').textContent=r.ok?'Done. The app restarts in a few seconds.':'Failed: '+await r.text();};})();
</script></body>""")


@router.post("/approve/{pid}")
def approve(pid: str, request: Request, sess: AuthSession = Auth, db: Session = Depends(get_db)):
    _owner_device(request, db, sess)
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
def approve_all(request: Request, sess: AuthSession = Auth, db: Session = Depends(get_db)):
    """One approval for every waiting proposal, then a single restart."""
    _owner_device(request, db, sess)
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
def reject(pid: str, request: Request, sess: AuthSession = Auth, db: Session = Depends(get_db)):
    _owner_device(request, db, sess)
    hotpatch.reject(pid)
    audit(db, "dev_patch_rejected", client_ip(request), "info", id=pid)
    return {"ok": True}


@router.post("/revert")
def revert(body: PathIn, request: Request, sess: AuthSession = Auth, db: Session = Depends(get_db)):
    _owner_device(request, db, sess)
    _enabled()
    try:
        r = hotpatch.revert(body.path)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    audit(db, "dev_patch_reverted", client_ip(request), "warning", path=body.path or "all")
    db.commit()
    hotpatch.restart_soon()
    return {**r, "restarting": True}
