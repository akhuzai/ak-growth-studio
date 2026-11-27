"""Official OAuth flows. The app never asks for or stores the Instagram password.

Recommended: Instagram API with **Facebook Login** - required for comment likes
(instagram_manage_engagement), the Audio API, and Business Discovery.
Alternative: Instagram API with **Instagram Login** - simpler setup (no Facebook Page), but
comment likes / audio / business discovery are reported Unavailable in the capability matrix.
"""
from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlencode

import httpx

from ..models import utcnow
from ..policy import assert_scopes_allowed

FB_SCOPES = [
    "instagram_basic",
    "instagram_manage_comments",
    "instagram_manage_insights",
    "instagram_content_publish",
    "instagram_manage_engagement",  # Like Media and Comments API (2026-04-22)
    "pages_show_list",
    "pages_read_engagement",
    "business_management",
]
IG_SCOPES = [
    "instagram_business_basic",
    "instagram_business_manage_comments",
    "instagram_business_manage_insights",
    "instagram_business_content_publish",
]
assert_scopes_allowed(FB_SCOPES)
assert_scopes_allowed(IG_SCOPES)


@dataclass
class TokenResult:
    access_token: str
    expires_at: datetime | None
    ig_user_id: str
    username: str | None
    page_id: str | None
    granted: list[str]
    declined: list[str]
    login_type: str


def new_state() -> str:
    return secrets.token_urlsafe(24)


def authorize_url(login_type: str, app_id: str, redirect_uri: str, state: str, version: str) -> str:
    if login_type == "facebook":
        q = {"client_id": app_id, "redirect_uri": redirect_uri, "state": state, "response_type": "code",
             "scope": ",".join(FB_SCOPES)}
        return f"https://www.facebook.com/{version}/dialog/oauth?{urlencode(q)}"
    q = {"client_id": app_id, "redirect_uri": redirect_uri, "state": state, "response_type": "code",
         "scope": ",".join(IG_SCOPES), "enable_fb_login": "0", "force_authentication": "0"}
    return f"https://www.instagram.com/oauth/authorize?{urlencode(q)}"


def _check(resp: httpx.Response) -> dict:
    try:
        body = resp.json()
    except ValueError:
        raise RuntimeError(f"OAuth endpoint returned non-JSON (HTTP {resp.status_code})")
    if resp.status_code >= 400 or "error" in body or "error_message" in body:
        err = body.get("error")
        msg = err.get("message") if isinstance(err, dict) else body.get("error_message") or str(err)
        raise RuntimeError(f"OAuth error: {msg}")
    return body


def exchange_code(login_type: str, app_id: str, app_secret: str, redirect_uri: str, code: str, version: str,
                  transport: httpx.BaseTransport | None = None) -> TokenResult:
    with httpx.Client(transport=transport, timeout=30) as http:
        if login_type == "facebook":
            base = f"https://graph.facebook.com/{version}"
            short = _check(http.get(f"{base}/oauth/access_token", params={
                "client_id": app_id, "client_secret": app_secret, "redirect_uri": redirect_uri, "code": code}))
            long = _check(http.get(f"{base}/oauth/access_token", params={
                "grant_type": "fb_exchange_token", "client_id": app_id, "client_secret": app_secret,
                "fb_exchange_token": short["access_token"]}))
            user_token = long["access_token"]
            perms = _check(http.get(f"{base}/me/permissions", headers={"Authorization": f"Bearer {user_token}"}))
            granted = [p["permission"] for p in perms.get("data", []) if p.get("status") == "granted"]
            declined = [p["permission"] for p in perms.get("data", []) if p.get("status") != "granted"]
            assert_scopes_allowed(granted)
            pages = _check(http.get(f"{base}/me/accounts", params={
                "fields": "id,name,access_token,instagram_business_account{id,username}"},
                headers={"Authorization": f"Bearer {user_token}"}))
            page = next((p for p in pages.get("data", []) if p.get("instagram_business_account")), None)
            if not page:
                raise RuntimeError("No Facebook Page with a linked Instagram professional account was found. "
                                   "Link @account to a Page in Instagram settings > Account Center.")
            iga = page["instagram_business_account"]
            # A Page token derived from a long-lived user token does not expire (until revoked/password change).
            return TokenResult(access_token=page["access_token"], expires_at=None, ig_user_id=iga["id"],
                               username=iga.get("username"), page_id=page["id"], granted=granted,
                               declined=declined, login_type="facebook")
        # Instagram Login
        short = _check(http.post("https://api.instagram.com/oauth/access_token", data={
            "client_id": app_id, "client_secret": app_secret, "grant_type": "authorization_code",
            "redirect_uri": redirect_uri, "code": code}))
        if "data" in short and isinstance(short["data"], list):
            short = short["data"][0]
        long = _check(http.get("https://graph.instagram.com/access_token", params={
            "grant_type": "ig_exchange_token", "client_secret": app_secret, "access_token": short["access_token"]}))
        granted = [s.strip() for s in str(short.get("permissions", "")).split(",") if s.strip()] or list(IG_SCOPES)
        assert_scopes_allowed(granted)
        me = _check(http.get(f"https://graph.instagram.com/{version}/me", params={"fields": "user_id,username"},
                             headers={"Authorization": f"Bearer {long['access_token']}"}))
        return TokenResult(access_token=long["access_token"],
                           expires_at=utcnow() + timedelta(seconds=int(long.get("expires_in", 5184000))),
                           ig_user_id=str(me.get("user_id") or short.get("user_id")), username=me.get("username"),
                           page_id=None, granted=granted, declined=[], login_type="instagram")


def refresh_instagram_token(token: str, transport: httpx.BaseTransport | None = None) -> tuple[str, datetime]:
    """Instagram Login long-lived tokens (60 days) can be refreshed once at least 24h old."""
    with httpx.Client(transport=transport, timeout=30) as http:
        body = _check(http.get("https://graph.instagram.com/refresh_access_token",
                               params={"grant_type": "ig_refresh_token", "access_token": token}))
    return body["access_token"], utcnow() + timedelta(seconds=int(body.get("expires_in", 5184000)))
