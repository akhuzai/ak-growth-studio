"""Authentication, devices, first-run setup, Instagram OAuth."""
from __future__ import annotations

import hashlib
import secrets as pysecrets
import threading
import time
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import activity, network, policy, settings
from ..config import get_config
from ..ig import account as igacct
from ..ig import oauth
from ..jobs.core import enqueue
from ..models import AuthSession, Device, IGAccount, Owner, utcnow
from ..security.core import (SESSION_COOKIE, SESSION_TTL, audit, create_session, hash_password, rate_limiter,
                             revoke_device, revoke_session, secret_store, verify_password)
from .deps import Auth, client_ip, get_db, iso, row

router = APIRouter(prefix="/api")


class SetupIn(BaseModel):
    password: str = Field(min_length=10, max_length=200)
    device_name: str = Field(default="Host computer", max_length=120)


class LoginIn(BaseModel):
    password: str = Field(max_length=200)
    device_name: str = Field(default="Browser", max_length=120)


def _set_cookie(resp: Response, request: Request, token: str) -> None:
    resp.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="strict", secure=request.url.scheme == "https",
                    max_age=int(SESSION_TTL.total_seconds()), path="/")


@router.get("/auth/state")
def auth_state(request: Request, db: Session = Depends(get_db)):
    from ..security.core import resolve_session
    s = resolve_session(db, request.cookies.get(SESSION_COOKIE), client_ip(request))
    from ..config import app_name, edition
    return {"has_owner": db.query(Owner).count() > 0, "logged_in": bool(s), "csrf": s.csrf_token if s else None,
            "app_name": app_name(), "edition": edition(),
            "setup_completed": bool(settings.get(db, "setup.completed")), "mode": get_config().boot.data_mode}


@router.post("/auth/setup")
def first_run(body: SetupIn, request: Request, response: Response, db: Session = Depends(get_db)):
    if db.query(Owner).count():
        raise HTTPException(409, "Owner password already set")
    db.add(Owner(password_hash=hash_password(body.password)))
    token, csrf, _dev = create_session(db, body.device_name, request.headers.get("user-agent"), client_ip(request))
    audit(db, "owner_created", client_ip(request))
    _set_cookie(response, request, token)
    return {"ok": True, "csrf": csrf}


# Many wrong passwords from any address (e.g. several devices on a shared Wi-Fi) lock password sign-in for a while.
GLOBAL_FAIL_LIMIT, GLOBAL_FAIL_WINDOW, LOCK_MINUTES = 20, timedelta(minutes=15), 15


def _login_locked(db: Session) -> bool:
    until = settings.get(db, "security.login_locked_until")
    return bool(until and datetime.fromisoformat(until) > utcnow())


def _note_failed_login(db: Session, ip: str) -> None:
    from ..models import SecurityEvent
    n = db.query(SecurityEvent).filter(SecurityEvent.kind == "login_failed",
                                       SecurityEvent.ts >= utcnow() - GLOBAL_FAIL_WINDOW).count()
    if n >= GLOBAL_FAIL_LIMIT:
        settings.set_(db, "security.login_locked_until", (utcnow() + timedelta(minutes=LOCK_MINUTES)).isoformat())
        from .. import activity
        activity.notify(db, "security_lockout", "Many wrong passwords - sign-in locked for 15 minutes",
                        f"{n} failed sign-ins in 15 minutes (last from {ip}). If this wasn't you, change the password "
                        "in Security.", level="action", dedupe_key="security_lockout", dedupe_hours=1)


def _new_device_alert(db: Session, dev, ip: str | None, how: str) -> None:
    from .. import activity
    activity.notify(db, "new_device", f"New device {how}: {dev.name}",
                    f"Address {ip or '?'}. Not you? Open Security > Devices and revoke it, then change the password.",
                    level="action", dedupe_key=f"newdev:{dev.id}")


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = client_ip(request) or "?"
    if not rate_limiter.allow(f"login:{ip}", 8, 300):
        audit(db, "login_rate_limited", ip, "warning")
        raise HTTPException(429, "Too many attempts - wait 5 minutes")
    if _login_locked(db):
        raise HTTPException(429, "Sign-in is locked for 15 minutes after many wrong passwords")
    owner = db.query(Owner).first()
    if not owner or not verify_password(body.password, owner.password_hash):
        audit(db, "login_failed", ip, "warning")
        _note_failed_login(db, ip)
        db.commit()
        raise HTTPException(401, "Wrong password")
    token, csrf, dev = create_session(db, body.device_name, request.headers.get("user-agent"), ip)
    audit(db, "login_ok", ip, device_id=dev.id)
    _new_device_alert(db, dev, ip, "signed in with the password")
    _set_cookie(response, request, token)
    return {"ok": True, "csrf": csrf}


# --------------------------------------------------------------------------- phone sign-in by QR code
# The computer (already signed in) shows a one-time QR code. Scanning it on a phone on the same Wi-Fi
# signs that phone in without typing the app password. Codes expire after 10 minutes, work once, are
# kept only in memory (hashed) and are accepted only from private/LAN addresses.
PAIR_TTL_S = 600
_pair_codes: dict[str, float] = {}
_pair_lock = threading.Lock()


def _pair_hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


class PairIn(BaseModel):
    token: str = Field(min_length=16, max_length=100)
    device_name: str = Field(default="Phone", max_length=120)


@router.post("/auth/pair")
def pair_start(request: Request, s: AuthSession = Auth, db: Session = Depends(get_db)):
    code = pysecrets.token_urlsafe(24)
    now = time.monotonic()
    with _pair_lock:
        for k in [k for k, exp in _pair_codes.items() if exp < now]:
            del _pair_codes[k]
        _pair_codes[_pair_hash(code)] = now + PAIR_TTL_S
    links = [f"{u}/#/pair/{code}" for u in network.access_urls()]
    audit(db, "pair_code_created", client_ip(request), device_id=s.device_id)
    return {"url": links[0] if links else None, "urls": links, "expires_in": PAIR_TTL_S,
            "qr_svg": network.qr_svg(links[0]) if links else None}


@router.post("/auth/pair/redeem")
def pair_redeem(body: PairIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = client_ip(request) or "?"
    if not rate_limiter.allow(f"pair:{ip}", 10, 300):
        raise HTTPException(429, "Too many attempts - wait 5 minutes")
    if not network.is_private_client(client_ip(request)):
        audit(db, "pair_rejected_public_ip", ip, "warning")
        db.commit()
        raise HTTPException(403, "QR sign-in works only on your home Wi-Fi")
    with _pair_lock:
        exp = _pair_codes.pop(_pair_hash(body.token), None)
    if exp is None or exp < time.monotonic():
        audit(db, "pair_failed", ip, "warning")
        db.commit()
        raise HTTPException(400, "This QR code has expired or was already used. Show a new one on the computer.")
    if not db.query(Owner).count():
        raise HTTPException(409, "Create the app password on the computer first")
    token, csrf, dev = create_session(db, body.device_name, request.headers.get("user-agent"), ip)
    audit(db, "device_paired", ip, device_id=dev.id)
    _new_device_alert(db, dev, ip, "signed in with a QR code")
    _set_cookie(response, request, token)
    return {"ok": True, "csrf": csrf}


@router.post("/auth/logout")
def logout(request: Request, response: Response, s: AuthSession = Auth, db: Session = Depends(get_db)):
    revoke_session(db, request.cookies.get(SESSION_COOKIE) or "")
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


class PasswordIn(BaseModel):
    current: str
    new: str = Field(min_length=10, max_length=200)


@router.post("/auth/password")
def change_password(body: PasswordIn, request: Request, s: AuthSession = Auth, db: Session = Depends(get_db)):
    owner = db.query(Owner).first()
    if not verify_password(body.current, owner.password_hash):
        raise HTTPException(401, "Current password is wrong")
    owner.password_hash = hash_password(body.new)
    owner.password_changed_at = utcnow()
    # revoke every other session
    db.query(AuthSession).filter(AuthSession.id != s.id).update({"revoked": True})
    audit(db, "password_changed", client_ip(request), "warning")
    return {"ok": True}


@router.get("/devices")
def devices(s: AuthSession = Auth, db: Session = Depends(get_db)):
    return [{**row(d, ["id", "name", "user_agent", "first_ip", "last_ip", "created_at", "last_seen", "revoked"]),
             "current": d.id == s.device_id} for d in db.query(Device).order_by(Device.last_seen.desc())]


@router.delete("/devices/{device_id}")
def remove_device(device_id: int, request: Request, s: AuthSession = Auth, db: Session = Depends(get_db)):
    revoke_device(db, device_id)
    audit(db, "device_revoked", client_ip(request), device_id=device_id)
    return {"ok": True}


# --------------------------------------------------------------------------- setup
def _redirect_uri(db: Session) -> str:
    """The OAuth redirect URI actually sent to Meta.

    The local server speaks plain http, and Meta allows http://localhost redirects automatically while the
    Meta app is in Development mode (no need to add them to "Valid OAuth Redirect URIs"). So that is the
    default. A saved https://127.0.0.1 / LAN-IP value (the old default, or one saved from a phone) cannot be
    reached over plain http, so it falls back to localhost too. Any other saved value is used as is.
    """
    from urllib.parse import urlparse
    boot = get_config().boot
    default = f"http://localhost:{boot.port}/api/ig/oauth/callback"
    saved = (settings.get(db, "ig.redirect_uri") or "").strip()
    if not saved:
        return default
    host = urlparse(saved).hostname or ""
    if saved.startswith("https://") and not boot.https_enabled and (host == "localhost" or network.is_private_client(host)):
        return default
    return saved


class MetaAppIn(BaseModel):
    app_id: str = Field(min_length=3, max_length=64)
    app_secret: str | None = Field(default=None, max_length=256)
    login_type: str = "facebook"
    redirect_uri: str = Field(default="", max_length=300)
    webhook_verify_token: str | None = Field(default=None, max_length=128)


@router.get("/setup/status")
def setup_status(s: AuthSession = Auth, db: Session = Depends(get_db)):
    acct = igacct.active_account(db)
    from ..ai.router import resolve_route
    from ..models import WatchedFolder
    return {
        "owner_password": True,
        "meta_app": bool(settings.get(db, "ig.app_id")) and secret_store.has(db, "ig:app_secret"),
        "login_type": settings.get(db, "ig.login_type"), "redirect_uri": _redirect_uri(db),
        "app_id": settings.get(db, "ig.app_id") or "", "app_secret_saved": secret_store.has(db, "ig:app_secret"),
        "oauth_error": None if (acct and acct.status == "connected") else settings.get(db, "oauth.last_error"),
        "instagram": acct and {**row(acct, ["username", "ig_user_id", "login_type", "status", "connected_at", "token_expires_at"]),
                               "granted_scopes": acct.granted_scopes, "declined_scopes": acct.declined_scopes},
        "ai_configured": any(resolve_route(db, p) for p in ("comment_reply", "strategy", "caption")),
        "folders": db.query(WatchedFolder).count(),
        "prohibited_confirmed": bool(settings.get(db, "setup.prohibited_actions_confirmed")),
        "autonomous_comments": bool(settings.get(db, "comments.autonomous")),
        "autopilot": bool(settings.get(db, "autopilot.enabled")),
        "budget": {"daily": settings.get(db, "ai.daily_budget_usd"), "monthly": settings.get(db, "ai.monthly_budget_usd")},
        "completed": bool(settings.get(db, "setup.completed")),
        "scopes_requested": oauth.FB_SCOPES if settings.get(db, "ig.login_type") == "facebook" else oauth.IG_SCOPES,
        "prohibited": [a.label for a in policy.ACTIONS.values() if a.tier is policy.Tier.PROHIBITED],
    }


@router.post("/setup/meta-app")
def save_meta_app(body: MetaAppIn, request: Request, s: AuthSession = Auth, db: Session = Depends(get_db)):
    if body.login_type not in ("facebook", "instagram"):
        raise HTTPException(400, "login_type must be facebook or instagram")
    app_id = body.app_id.strip()
    if not app_id.isdigit():
        raise HTTPException(400, "The App ID is a number (Meta app → App settings → Basic)")
    if body.redirect_uri.strip() and not body.redirect_uri.strip().startswith(("https://", "http://localhost", "http://127.0.0.1")):
        raise HTTPException(400, "Meta requires an https redirect URI (or localhost)")
    if not body.app_secret and not secret_store.has(db, "ig:app_secret"):
        raise HTTPException(400, "Paste the App Secret too (Meta app → App settings → Basic → Show)")
    settings.set_(db, "ig.app_id", app_id)
    settings.set_(db, "ig.login_type", body.login_type)
    settings.set_(db, "ig.redirect_uri", body.redirect_uri.strip())
    if body.app_secret:
        secret_store.put(db, "ig:app_secret", body.app_secret.strip())
    if body.webhook_verify_token:
        secret_store.put(db, "ig:verify_token", body.webhook_verify_token.strip())
    audit(db, "meta_app_configured", client_ip(request))
    return {"ok": True}


@router.get("/ig/oauth/start")
def oauth_start(s: AuthSession = Auth, db: Session = Depends(get_db)):
    app_id = settings.get(db, "ig.app_id")
    if not app_id or not secret_store.has(db, "ig:app_secret"):
        raise HTTPException(400, "Configure your Meta app first")
    state = oauth.new_state()
    settings.set_(db, "oauth.pending_state", {"state": state, "exp": (utcnow() + timedelta(minutes=15)).isoformat()})
    return {"url": oauth.authorize_url(settings.get(db, "ig.login_type"), app_id, _redirect_uri(db),
                                       state, settings.get(db, "ig.graph_version")), "state": state}


def _finish_oauth(db: Session, code: str, state: str, ip: str | None) -> IGAccount:
    pend = settings.get(db, "oauth.pending_state") or {}
    from datetime import datetime
    if not pend or not pysecrets.compare_digest(pend.get("state", ""), state or "") or \
            datetime.fromisoformat(pend["exp"]) < utcnow():
        audit(db, "oauth_state_mismatch", ip, "warning")
        raise HTTPException(400, "OAuth state invalid or expired - start again")
    settings.set_(db, "oauth.pending_state", None)
    try:
        tr = oauth.exchange_code(settings.get(db, "ig.login_type"), settings.get(db, "ig.app_id"),
                                 secret_store.get(db, "ig:app_secret"), _redirect_uri(db), code,
                                 settings.get(db, "ig.graph_version"), transport=igacct.TRANSPORT)
    except policy.ProhibitedAction as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise HTTPException(400, str(e))
    acct = db.query(IGAccount).filter_by(ig_user_id=tr.ig_user_id).first()
    if not acct:
        acct = IGAccount(ig_user_id=tr.ig_user_id, login_type=tr.login_type, token_secret_name=f"ig:token:{tr.ig_user_id}")
        db.add(acct)
    acct.username, acct.page_id, acct.login_type = tr.username, tr.page_id, tr.login_type
    acct.granted_scopes, acct.declined_scopes, acct.token_expires_at = tr.granted, tr.declined, tr.expires_at
    acct.status, acct.connected_at = "connected", utcnow()
    secret_store.put(db, acct.token_secret_name, tr.access_token)
    db.flush()
    igacct.refresh_capabilities(db)
    audit(db, "instagram_connected", ip, username=tr.username, login_type=tr.login_type)
    settings.set_(db, "oauth.last_error", None)
    activity.log(db, "account_auditor", f"Instagram account connected (@{tr.username})", "ok", source="oauth")
    # historical audit starts immediately
    enqueue(db, "ig_incremental_sync", {}, priority=7, dedupe_key="sched:incremental_sync", trigger="owner")
    enqueue(db, "ig_historical_sync", {}, priority=4, dedupe_key="sched:historical_sync", trigger="owner")
    enqueue(db, "ig_account_snapshot", {}, priority=5, dedupe_key="sched:account_snapshot", trigger="owner")
    return acct


@router.get("/ig/oauth/callback", response_class=HTMLResponse)
def oauth_callback(request: Request, code: str | None = None, state: str | None = None, error: str | None = None,
                   db: Session = Depends(get_db)):
    import html as _html
    back = f"http://127.0.0.1:{get_config().boot.port}/#/setup"

    def page(title: str, body: str, status: int = 200) -> HTMLResponse:
        return HTMLResponse(
            "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            "<body style='font:16px -apple-system,Segoe UI,Tahoma,sans-serif;background:#0b0d14;color:#e8e9ef;"
            "display:flex;min-height:100vh;align-items:center;justify-content:center;margin:0'>"
            f"<div style='max-width:520px;padding:28px;border:1px solid #2a2140;border-radius:16px;background:#12141d'>"
            f"<h2 style='margin-top:0'>{title}</h2>{body}"
            f"<p><a style='color:#ff6b81' href='{back}'>Back to AK Growth Studio · ارجع للبرنامج</a></p></div>", status)

    if error or not code:
        settings.set_(db, "oauth.last_error", {"at": utcnow().isoformat(), "message": f"Authorization not completed: {(error or 'no code')[:200]}"})
        msg = _html.escape((error or "no code")[:200])
        return page("Instagram was not connected · ما انربط إنستقرام", f"<p>{msg}</p><p>Try again from Setup → step 3.</p>", 400)
    try:
        acct = _finish_oauth(db, code, state or "", client_ip(request))
    except HTTPException as e:
        settings.set_(db, "oauth.last_error", {"at": utcnow().isoformat(), "message": str(e.detail)[:500]})
        db.commit()
        return page("Instagram was not connected · ما انربط إنستقرام", f"<p>{_html.escape(str(e.detail))[:400]}</p>", e.status_code)
    return page(f"Connected @{_html.escape(acct.username or '')} ✓ · تم الربط",
                "<p>You can close this tab. The app updates by itself.</p><p dir=rtl>تقدر تسكّر هذي الصفحة، البرنامج يتحدّث بنفسه.</p>"
                f"<script>setTimeout(()=>location.href='{back}',2500)</script>")


class ManualCodeIn(BaseModel):
    code: str = Field(max_length=2000)
    state: str = Field(max_length=200)


@router.post("/ig/oauth/manual")
def oauth_manual(body: ManualCodeIn, request: Request, s: AuthSession = Auth, db: Session = Depends(get_db)):
    code = body.code.strip().split("code=")[-1].split("&")[0].rstrip("#_")
    acct = _finish_oauth(db, code, body.state, client_ip(request))
    return {"ok": True, "username": acct.username}


@router.post("/ig/disconnect")
def disconnect(request: Request, s: AuthSession = Auth, db: Session = Depends(get_db)):
    acct = igacct.active_account(db)
    if acct:
        secret_store.delete(db, acct.token_secret_name)
        acct.status = "disconnected"
        audit(db, "instagram_disconnected", client_ip(request), "warning")
        igacct.refresh_capabilities(db)
    return {"ok": True}


class RelayIn(BaseModel):
    url: str = Field(pattern=r"^https://", max_length=300)
    shared_secret: str = Field(min_length=24, max_length=200)


@router.post("/setup/relay")
def setup_relay(body: RelayIn, request: Request, s: AuthSession = Auth, db: Session = Depends(get_db)):
    settings.set_(db, "ig.relay_url", body.url.rstrip("/"))
    secret_store.put(db, "relay:shared_secret", body.shared_secret)
    settings.set_(db, "ig.webhook_mode", "relay")
    audit(db, "relay_configured", client_ip(request), "warning")
    return {"ok": True}


class ConfirmIn(BaseModel):
    confirmed: bool


@router.post("/setup/confirm-prohibited")
def confirm_prohibited(body: ConfirmIn, s: AuthSession = Auth, db: Session = Depends(get_db)):
    settings.set_(db, "setup.prohibited_actions_confirmed", bool(body.confirmed))
    return {"ok": True}


@router.post("/setup/complete")
def setup_complete(request: Request, s: AuthSession = Auth, db: Session = Depends(get_db)):
    if not settings.get(db, "setup.prohibited_actions_confirmed"):
        raise HTTPException(400, "Please confirm the prohibited actions first")
    settings.set_(db, "setup.completed", True)
    for kind in ("folder_scan", "health_check", "daily_brief"):
        enqueue(db, kind, {}, priority=5, dedupe_key=f"setup:{kind}", trigger="owner")
    activity.log(db, "chief_of_staff", "Setup completed - autonomous operation started", "ok")
    return {"ok": True}
