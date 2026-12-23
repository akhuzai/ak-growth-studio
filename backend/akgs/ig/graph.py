"""Official Instagram Graph API client (Instagram API with Facebook Login or Instagram Login).

* Every request is checked by akgs.policy.assert_graph_path_allowed (DM/messaging/follow paths
  are impossible to call).
* Exponential backoff with jitter for transient failures; Meta throttling codes honoured.
* Rate-limit usage headers (X-App-Usage, X-Business-Use-Case-Usage) are parsed and exposed so
  the scheduler can slow polling before limits are hit.
* The HTTP transport is injectable so tests run against mocked Meta responses.
"""
from __future__ import annotations

import json
import random
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Iterator

import httpx

from ..policy import assert_graph_path_allowed

FACEBOOK_GRAPH = "https://graph.facebook.com"
INSTAGRAM_GRAPH = "https://graph.instagram.com"
DEFAULT_VERSION = "v26.0"

# Meta error codes (Graph API error handling reference)
THROTTLE_CODES = {4, 17, 32, 613, 80001, 80002, 80006}
TOKEN_CODES = {190, 102, 463, 467}
PERMISSION_CODES = set(range(200, 300)) | {10, 3}
TRANSIENT_CODES = {1, 2, -1}


class GraphError(Exception):
    def __init__(self, message: str, *, status: int = 0, code: int | None = None, subcode: int | None = None,
                 fbtrace: str | None = None, kind: str = "error", body: Any = None):
        super().__init__(message)
        self.status, self.code, self.subcode, self.fbtrace, self.kind, self.body = status, code, subcode, fbtrace, kind, body

    def __repr__(self) -> str:  # pragma: no cover
        return f"GraphError({self.kind}, code={self.code}, status={self.status}, {self.args[0]!r})"


@dataclass
class UsageState:
    app_usage: dict = field(default_factory=dict)
    buc_usage: dict = field(default_factory=dict)
    max_pct: float = 0.0
    throttled_until: float = 0.0
    last_update: float = 0.0
    calls: int = 0

    def pressure(self) -> float:
        """0..1 - how close we are to Meta's limits."""
        if time.time() < self.throttled_until:
            return 1.0
        return min(1.0, self.max_pct / 100.0)


_usage = UsageState()
_usage_lock = threading.Lock()


def usage_state() -> UsageState:
    return _usage


def _update_usage(headers: httpx.Headers) -> None:
    pcts: list[float] = []
    with _usage_lock:
        for h, attr in (("x-app-usage", "app_usage"), ("x-business-use-case-usage", "buc_usage")):
            raw = headers.get(h)
            if not raw:
                continue
            try:
                data = json.loads(raw)
            except ValueError:
                continue
            setattr(_usage, attr, data)
            if attr == "app_usage":
                pcts += [float(v) for v in data.values() if isinstance(v, (int, float))]
            else:
                for entries in data.values():
                    for e in entries if isinstance(entries, list) else []:
                        pcts += [float(e.get(k, 0)) for k in ("call_count", "total_cputime", "total_time")]
                        eta = e.get("estimated_time_to_regain_access") or 0
                        if eta:
                            _usage.throttled_until = max(_usage.throttled_until, time.time() + 60 * float(eta))
        if pcts:
            _usage.max_pct = max(pcts)
        _usage.last_update = time.time()
        _usage.calls += 1


def classify_error(status: int, body: Any) -> GraphError:
    err = (body or {}).get("error", {}) if isinstance(body, dict) else {}
    code = err.get("code")
    sub = err.get("error_subcode")
    msg = err.get("message") or ""
    if not msg and isinstance(body, dict):  # upload host (rupload) and some errors use other shapes
        dbg = body.get("debug_info") if isinstance(body.get("debug_info"), dict) else {}
        msg = (err.get("error_user_msg") or dbg.get("message") or dbg.get("type") or body.get("message")
               or body.get("raw") or "")
        msg = str(msg).strip()[:300]
    msg = f"HTTP {status}: {msg}" if msg and "HTTP" not in msg[:5] and not err.get("message") else (msg or f"HTTP {status}")
    kind = "error"
    if code in TOKEN_CODES or status == 401:
        kind = "token"
    elif code in THROTTLE_CODES or status == 429:
        kind = "throttled"
    elif code in PERMISSION_CODES or status == 403:
        kind = "permission"
    elif code == 100:
        kind = "unsupported"  # invalid parameter / unsupported request / missing field
    elif status >= 500 or code in TRANSIENT_CODES or err.get("is_transient"):
        kind = "transient"
    return GraphError(msg, status=status, code=code, subcode=sub, fbtrace=err.get("fbtrace_id"), kind=kind, body=body)


class GraphClient:
    def __init__(self, access_token: str, *, login_type: str = "facebook", version: str = DEFAULT_VERSION,
                 transport: httpx.BaseTransport | None = None, max_retries: int = 4, timeout: float = 30.0,
                 sleep=time.sleep):
        if login_type not in ("facebook", "instagram"):
            raise ValueError("login_type must be facebook or instagram")
        self.token = access_token
        self.login_type = login_type
        self.version = version
        self.base = f"{FACEBOOK_GRAPH if login_type == 'facebook' else INSTAGRAM_GRAPH}/{version}"
        self.max_retries = max_retries
        self._sleep = sleep
        self.http = httpx.Client(transport=transport, timeout=timeout,
                                 headers={"User-Agent": "AKGrowthStudio/2.0"})

    def close(self) -> None:
        self.http.close()

    # ------------------------------------------------------------------ core
    def request(self, method: str, path: str, params: dict | None = None, data: dict | None = None,
                *, base: str | None = None, headers: dict | None = None, content: Any = None,
                timeout: float | httpx.Timeout | None = None, max_retries: int | None = None) -> Any:
        params = dict(params or {})
        assert_graph_path_allowed(method, path, {**params, **(data or {})})
        url = path if path.startswith("http") else f"{base or self.base}/{path.lstrip('/')}"
        # Token sent as a bearer header, not in the URL, so it never lands in logs.
        hdrs = {"Authorization": f"Bearer {self.token}", **(headers or {})}
        attempt = 0
        retries = self.max_retries if max_retries is None else max_retries
        extra = {} if timeout is None else {"timeout": timeout}
        while True:
            attempt += 1
            try:
                resp = self.http.request(method, url, params=params, data=data, headers=hdrs,
                                         content=content() if callable(content) else content, **extra)
            except (httpx.TransportError, httpx.TimeoutException) as e:
                if attempt > retries:
                    raise GraphError(f"Network error: {e}", kind="network") from e
                self._backoff(attempt)
                continue
            _update_usage(resp.headers)
            try:
                body = resp.json()
            except ValueError:
                body = {"raw": resp.text[:500]}
            if resp.status_code < 400 and not (isinstance(body, dict) and "error" in body):
                return body
            err = classify_error(resp.status_code, body)
            if err.kind in ("transient", "throttled") and attempt <= retries:
                if err.kind == "throttled":
                    with _usage_lock:
                        _usage.throttled_until = max(_usage.throttled_until, time.time() + 60)
                self._backoff(attempt, throttled=err.kind == "throttled")
                continue
            raise err

    def _backoff(self, attempt: int, throttled: bool = False) -> None:
        base = 5.0 if throttled else 1.0
        delay = min(120.0, base * (2 ** (attempt - 1))) * (0.5 + random.random() / 2)
        self._sleep(delay)

    def get(self, path: str, **params) -> Any:
        return self.request("GET", path, params=params)

    def post(self, path: str, **data) -> Any:
        return self.request("POST", path, data={k: (json.dumps(v) if isinstance(v, (dict, list)) else v)
                                                for k, v in data.items() if v is not None})

    def delete(self, path: str, **params) -> Any:
        return self.request("DELETE", path, params=params)

    def paginate(self, path: str, *, limit_pages: int | None = None, after: str | None = None,
                 **params) -> Iterator[tuple[list[dict], str | None]]:
        """Yield (items, next_cursor) per page. Resumable via `after`."""
        if after:
            params["after"] = after
        pages = 0
        url: str | None = path
        while url:
            body = self.request("GET", url, params=params if pages == 0 or not url.startswith("http") else None)
            items = body.get("data", []) if isinstance(body, dict) else []
            paging = body.get("paging", {}) if isinstance(body, dict) else {}
            cursor = (paging.get("cursors") or {}).get("after")
            nxt = paging.get("next")
            yield items, (cursor if nxt else None)
            pages += 1
            if not nxt or (limit_pages and pages >= limit_pages):
                break
            # Follow cursor via params on the original path (keeps the token out of URLs).
            url = path
            params = {**params, "after": cursor}

    # ------------------------------------------------------------------ typed helpers
    MEDIA_FIELDS = ("id,caption,media_type,media_product_type,permalink,shortcode,timestamp,"
                    "thumbnail_url,media_url,like_count,comments_count,is_shared_to_feed,"
                    "children{id,media_type,media_url,thumbnail_url}")

    # `account_type` exists only on the Instagram-Login user node (graph.instagram.com). On the IG User node
    # reached through Facebook Login (graph.facebook.com) Meta rejects it with "(#100) Tried accessing
    # nonexisting field (account_type)", which broke the account snapshot and incremental sync.
    PROFILE_FIELDS = "id,username,name,profile_picture_url,followers_count,follows_count,media_count"

    def me(self, ig_user_id: str) -> dict:
        fields = self.PROFILE_FIELDS + (",account_type" if self.login_type == "instagram" else "")
        return self.get(ig_user_id, fields=fields)

    def list_media(self, ig_user_id: str, after: str | None = None, page_size: int = 50):
        return self.paginate(f"{ig_user_id}/media", fields=self.MEDIA_FIELDS, limit=page_size, after=after)

    def get_media(self, media_id: str, fields: str | None = None) -> dict:
        return self.get(media_id, fields=fields or self.MEDIA_FIELDS)

    def list_stories(self, ig_user_id: str):
        return self.paginate(f"{ig_user_id}/stories", fields="id,media_type,media_url,thumbnail_url,timestamp,permalink")

    def list_comments(self, media_id: str, after: str | None = None):
        return self.paginate(f"{media_id}/comments",
                             fields="id,text,timestamp,username,like_count,hidden,parent_id,"
                                    "from{id,username},replies{id,text,timestamp,username,like_count,from{id,username},parent_id}",
                             limit=50, after=after)

    def get_comment(self, comment_id: str) -> dict:
        return self.get(comment_id, fields="id,text,timestamp,username,hidden,parent_id,media{id},from{id,username}")

    def reply_to_comment(self, comment_id: str, message: str) -> dict:
        # Public reply. (Private replies are a separate, prohibited endpoint.)
        return self.post(f"{comment_id}/replies", message=message)

    def hide_comment(self, comment_id: str, hide: bool = True) -> dict:
        return self.post(comment_id, hide="true" if hide else "false")

    def like_comment(self, ig_user_id: str, comment_id: str, style: str = "user_likes") -> dict:
        """Like a public comment (Like Media and Comments API, 2026-04-22, permission
        instagram_manage_engagement, Facebook Login). The exact path shape is verified on the
        first live call; see API_CAPABILITIES.md."""
        if style == "user_likes":
            return self.post(f"{ig_user_id}/likes", comment_id=comment_id)
        return self.post(f"{comment_id}/likes")

    def unlike_comment(self, ig_user_id: str, comment_id: str, style: str = "user_likes") -> dict:
        if style == "user_likes":
            return self.request("DELETE", f"{ig_user_id}/likes", params={"comment_id": comment_id})
        return self.request("DELETE", f"{comment_id}/likes")

    def media_insights(self, media_id: str, metrics: list[str]) -> dict:
        return self.get(f"{media_id}/insights", metric=",".join(metrics))

    def user_insights(self, ig_user_id: str, metrics: list[str], period: str = "day", **extra) -> dict:
        return self.get(f"{ig_user_id}/insights", metric=",".join(metrics), period=period, **extra)

    def business_discovery(self, ig_user_id: str, username: str) -> dict:
        safe = "".join(c for c in username if c.isalnum() or c in "._")[:30]
        return self.get(ig_user_id, fields=(
            f"business_discovery.username({safe}){{username,name,followers_count,media_count,biography,website,"
            "media.limit(25){id,caption,media_type,media_product_type,like_count,comments_count,timestamp,permalink}}"))

    def publishing_limit(self, ig_user_id: str) -> dict:
        return self.get(f"{ig_user_id}/content_publishing_limit", fields="quota_usage,config")

    def debug_token(self, app_token: str) -> dict:
        return self.request("GET", "debug_token", params={"input_token": self.token, "access_token": app_token})

    def search_audio(self, ig_user_id: str, audio_type: str = "original_sound", q: str | None = None) -> dict:
        # Meta: "Missing required parameter ig_user_id" without it (live probe 2026-12-04)
        params = {"audio_type": audio_type, "ig_user_id": ig_user_id}
        if q:
            params["q"] = q
        return self.get("ig_audio", **params)
