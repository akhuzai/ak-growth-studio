"""Instagram comment webhooks (Option A relay / direct) with signature verification,
deduplication and replay protection. Messaging fields are rejected unconditionally.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time

import httpx
from sqlalchemy.orm import Session

from .. import activity, settings
from ..comments import engine as cengine
from ..models import Media, WebhookEvent
from ..policy import ALLOWED_WEBHOOK_FIELDS, FORBIDDEN_WEBHOOK_FIELDS
from ..security.core import secret_store

MAX_EVENT_AGE_S = 7 * 24 * 3600


def verify_signature(app_secret: str, raw_body: bytes, header: str | None) -> bool:
    if not header or not header.startswith("sha256=") or not app_secret:
        return False
    expected = hmac.new(app_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.split("=", 1)[1].strip())


def verify_challenge(params: dict, verify_token: str) -> str | None:
    if params.get("hub.mode") == "subscribe" and verify_token and \
            hmac.compare_digest(params.get("hub.verify_token", ""), verify_token):
        return params.get("hub.challenge")
    return None


def handle_payload(db: Session, payload: dict, via: str) -> dict:
    """Process a verified webhook payload. Returns counts."""
    stats = {"accepted": 0, "duplicates": 0, "ignored": 0, "rejected_messaging": 0}
    if payload.get("object") not in ("instagram", "page"):
        stats["ignored"] += 1
        return stats
    for entry in payload.get("entry", []) or []:
        if entry.get("messaging"):  # messaging events have this shape - never processed
            stats["rejected_messaging"] += 1
            continue
        etime = entry.get("time")
        if isinstance(etime, (int, float)) and etime > 10_000_000_000:
            etime = etime / 1000
        if isinstance(etime, (int, float)) and time.time() - etime > MAX_EVENT_AGE_S:
            stats["ignored"] += 1  # replay protection
            continue
        for ch in entry.get("changes", []) or []:
            field = ch.get("field")
            value = ch.get("value") or {}
            if field in FORBIDDEN_WEBHOOK_FIELDS or field not in ALLOWED_WEBHOOK_FIELDS:
                stats["rejected_messaging" if field in FORBIDDEN_WEBHOOK_FIELDS else "ignored"] += 1
                continue
            cid = str(value.get("id") or "")
            if not cid:
                stats["ignored"] += 1
                continue
            key = f"{field}:{cid}"
            if db.query(WebhookEvent.id).filter_by(event_key=key).first():
                stats["duplicates"] += 1
                continue
            db.add(WebhookEvent(event_key=key, field=field, payload=value, via=via))
            db.flush()
            if field in ("comments", "live_comments"):
                ig_media_id = str((value.get("media") or {}).get("id") or "")
                media = db.query(Media).filter_by(ig_media_id=ig_media_id).first() if ig_media_id else None
                if not media:
                    # Not ours / not yet synced: trigger sync, comment will arrive via polling reconciliation.
                    from ..jobs.core import enqueue
                    enqueue(db, "ig_incremental_sync", {}, priority=7, dedupe_key="sched:incremental_sync")
                    stats["ignored"] += 1
                    continue
                data = {"id": cid, "text": value.get("text"), "parent_id": value.get("parent_id"),
                        "from": value.get("from") or {}, "username": (value.get("from") or {}).get("username"),
                        "timestamp": None}
                c, is_new = cengine.ingest(db, data, media=media, via=via, historical=False)
                if is_new and c.process_state == "new":
                    from ..ig.sync import _enqueue_process
                    _enqueue_process(db, c)
                stats["accepted"] += 1
    return stats


# --------------------------------------------------------------------------- relay client (Option A)
def relay_auth_header(secret: str, ts: int, path: str) -> str:
    sig = hmac.new(secret.encode(), f"{ts}:{path}".encode(), hashlib.sha256).hexdigest()
    return f"AKGS ts={ts},sig={sig}"


def pull_relay(db: Session, transport: httpx.BaseTransport | None = None) -> dict:
    """Outbound-only pull from the minimal relay; no inbound connection to the home network."""
    url = (settings.get(db, "ig.relay_url") or "").rstrip("/")
    secret = secret_store.get(db, "relay:shared_secret")
    if not url or not secret:
        return {"skipped": "relay not configured"}
    after = int(settings.get(db, "relay.cursor", 0) or 0)
    path = f"/events?after={after}"
    ts = int(time.time())
    with httpx.Client(transport=transport, timeout=20) as http:
        r = http.get(url + path, headers={"Authorization": relay_auth_header(secret, ts, path)})
    if r.status_code != 200:
        raise RuntimeError(f"relay returned HTTP {r.status_code}")
    body = r.json()
    total = {"accepted": 0, "duplicates": 0, "ignored": 0, "rejected_messaging": 0}
    last = after
    for ev in body.get("events", []):
        raw = ev["body"].encode()
        # Defence in depth: the relay already verified Meta's signature; we verify again.
        app_secret = secret_store.get(db, "ig:app_secret") or ""
        if not verify_signature(app_secret, raw, ev.get("signature")):
            activity.log(db, "security_policy", "Relay event with invalid Meta signature dropped", "warn")
            last = max(last, int(ev["id"]))
            continue
        res = handle_payload(db, json.loads(raw), via="relay")
        for k in total:
            total[k] += res.get(k, 0)
        last = max(last, int(ev["id"]))
    settings.set_(db, "relay.cursor", last)
    return total
