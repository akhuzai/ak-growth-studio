"""Connected account access + the live capability matrix."""
from __future__ import annotations

from datetime import timedelta

import httpx
from sqlalchemy.orm import Session

from .. import settings
from ..models import Capability, IGAccount, utcnow
from ..security.core import secret_store
from .graph import GraphClient, GraphError, usage_state

# Pluggable transport (tests inject httpx.MockTransport here).
TRANSPORT: httpx.BaseTransport | None = None

STATUSES = ("supported", "authorized", "unavailable", "requires_permission", "requires_app_review",
            "rate_limited", "requires_reconnection", "not_connected", "unverified")

# key -> (label, required scopes for facebook login, required for instagram login, facebook-only?)
CAPS: dict[str, tuple[str, list[str], list[str], bool, str]] = {
    "account_info": ("Account information", ["instagram_basic"], ["instagram_business_basic"], False, "Standard"),
    "media": ("Media retrieval", ["instagram_basic"], ["instagram_business_basic"], False, "Standard"),
    "insights": ("Insights", ["instagram_manage_insights"], ["instagram_business_manage_insights"], False, "Advanced access + App Review for production"),
    "comments_read": ("Public comments (read)", ["instagram_manage_comments"], ["instagram_business_manage_comments"], False, "Advanced access"),
    "comments_reply": ("Public comment replies", ["instagram_manage_comments"], ["instagram_business_manage_comments"], False, "Advanced access + App Review"),
    "comments_hide": ("Hide comments (moderation)", ["instagram_manage_comments"], ["instagram_business_manage_comments"], False, "Advanced access"),
    "comment_likes": ("Like public comments", ["instagram_manage_engagement"], [], True, "New permission (2026-04-22) - App Review"),
    "publishing": ("Content publishing", ["instagram_content_publish"], ["instagram_business_content_publish"], False, "App Review"),
    "trial_reels": ("Trial Reels publishing (trial_params)", ["instagram_content_publish"], ["instagram_business_content_publish"], False, "App Review"),
    "partnership_label": ("Paid partnership label at publish", ["instagram_content_publish"], ["instagram_business_content_publish"], False, "June 2026"),
    "ai_disclosure": ("AI-generated content disclosure", ["instagram_content_publish"], ["instagram_business_content_publish"], False, "is_ai_generated"),
    "audio_api": ("Instagram Audio API", ["instagram_basic"], [], True, "June 2026 - Facebook Login only"),
    "business_discovery": ("Business Discovery (competitors)", ["instagram_basic", "pages_read_engagement"], [], True, "Facebook Login only"),
    "collab_media": ("Collaborative media", ["instagram_basic"], ["instagram_business_basic"], False, "Read collab posts in media list"),
    "stories": ("Stories + story metrics", ["instagram_basic", "instagram_manage_insights"], ["instagram_business_basic", "instagram_business_manage_insights"], False, "Stories only available for 24h"),
    "webhooks_comments": ("Comment webhooks", ["instagram_manage_comments"], ["instagram_business_manage_comments"], False, "Requires public HTTPS relay (Option A)"),
    "direct_messages": ("Direct Messages", [], [], False, "PERMANENTLY EXCLUDED"),
}


def active_account(db: Session) -> IGAccount | None:
    return db.query(IGAccount).filter(IGAccount.status != "disconnected").order_by(IGAccount.id.desc()).first()


def client_for(db: Session, acct: IGAccount | None = None) -> GraphClient:
    acct = acct or active_account(db)
    if not acct:
        raise GraphError("No Instagram account connected", kind="not_connected")
    if acct.status == "needs_reconnect":
        raise GraphError("Instagram authorization expired - reconnect required", kind="token")
    token = secret_store.get(db, acct.token_secret_name)
    if not token:
        raise GraphError("Stored token missing - reconnect required", kind="token")
    return GraphClient(token, login_type=acct.login_type, version=settings.get(db, "ig.graph_version"),
                       transport=TRANSPORT)


def set_cap(db: Session, key: str, status: str, detail: str | None = None) -> None:
    row = db.get(Capability, key)
    if row is None:
        db.add(Capability(key=key, status=status, detail=detail))
    else:
        row.status, row.detail, row.checked_at = status, detail, utcnow()
    db.flush()


def refresh_capabilities(db: Session) -> list[dict]:
    """Derive the capability matrix from granted scopes, login type, probe results and quota."""
    acct = active_account(db)
    pressure = usage_state().pressure()
    for key, (label, fb_scopes, ig_scopes, fb_only, note) in CAPS.items():
        existing = db.get(Capability, key)
        probed_unavailable = existing is not None and existing.status in ("unavailable", "requires_app_review") \
            and existing.detail and existing.detail.startswith("probe:")
        if key == "direct_messages":
            set_cap(db, key, "unavailable", "Permanently excluded by design. No messaging permission is ever requested.")
            continue
        if not acct:
            set_cap(db, key, "not_connected", note)
            continue
        if acct.status == "needs_reconnect":
            set_cap(db, key, "requires_reconnection", "Authorization expired or was revoked")
            continue
        if fb_only and acct.login_type != "facebook":
            set_cap(db, key, "unavailable", f"Requires Instagram API with Facebook Login ({note})")
            continue
        needed = fb_scopes if acct.login_type == "facebook" else ig_scopes
        missing = [s for s in needed if s not in (acct.granted_scopes or [])]
        if missing:
            set_cap(db, key, "requires_permission", "Missing: " + ", ".join(missing) + f" ({note})")
            continue
        if probed_unavailable:
            continue  # keep the result of the real API probe
        if pressure >= 0.95:
            set_cap(db, key, "rate_limited", "Meta usage near/over limit - actions paused automatically")
            continue
        if key == "comment_likes" and settings.get(db, "ig.like_endpoint_style") and not (existing and existing.status == "authorized"):
            set_cap(db, key, "unverified", "Permission granted; endpoint verified on first live like")
            continue
        set_cap(db, key, "authorized", note)
    db.flush()
    return [{"key": c.key, "label": CAPS.get(c.key, (c.key,))[0], "status": c.status, "detail": c.detail,
             "checked_at": c.checked_at.isoformat() + "Z"} for c in db.query(Capability).all()]


def cap_ok(db: Session, key: str) -> bool:
    row = db.get(Capability, key)
    return bool(row and row.status in ("authorized", "unverified"))


def mark_token_failure(db: Session, acct: IGAccount, err: GraphError) -> None:
    if err.kind == "token":
        acct.status = "needs_reconnect"
        from ..activity import notify
        notify(db, "token_expired", "Instagram needs to be reconnected",
               "Authorization expired or was revoked. Open Setup > Instagram to reconnect.",
               level="action", dedupe_key="token_expired")


def token_expiring_soon(acct: IGAccount, days: int = 7) -> bool:
    return bool(acct.token_expires_at and acct.token_expires_at - utcnow() < timedelta(days=days))
