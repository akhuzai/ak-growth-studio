"""AK Growth Studio - minimal webhook relay (Option A).

Deploy this tiny app on any HTTPS host you control (e.g. a $0-5 container on Fly.io, Render,
Railway, a VPS behind Caddy). It:
  * answers Meta's webhook verification challenge,
  * verifies X-Hub-Signature-256 with your Meta App Secret,
  * keeps ONLY `comments` / `live_comments` / `mentions` events (messaging fields are dropped),
  * stores them for at most 7 days,
  * serves them to your home app over an HMAC-authenticated GET (your home app pulls; nothing
    connects into your home network, and the dashboard/media are never exposed).

Env vars: META_APP_SECRET, META_VERIFY_TOKEN, RELAY_SHARED_SECRET, RELAY_DB (optional path).
Run:  uvicorn relay_app:app --host 0.0.0.0 --port 8080
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import sqlite3
import threading
import time

from fastapi import FastAPI, HTTPException, Request, Response

APP_SECRET = os.environ.get("META_APP_SECRET", "")
VERIFY_TOKEN = os.environ.get("META_VERIFY_TOKEN", "")
SHARED_SECRET = os.environ.get("RELAY_SHARED_SECRET", "")
DB_PATH = os.environ.get("RELAY_DB", "relay.db")
ALLOWED_FIELDS = {"comments", "live_comments", "mentions"}
RETENTION_S = 7 * 24 * 3600
MAX_BODY = 256 * 1024

app = FastAPI(title="AKGS webhook relay", docs_url=None, redoc_url=None, openapi_url=None)
_lock = threading.Lock()


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute("CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, received REAL, "
                 "body TEXT, signature TEXT, dedupe TEXT UNIQUE)")
    return conn


def _verify_meta(raw: bytes, header: str | None) -> bool:
    if not APP_SECRET or not header or not header.startswith("sha256="):
        return False
    exp = hmac.new(APP_SECRET.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(exp, header[7:])


def _verify_client(auth: str | None, path: str) -> bool:
    if not SHARED_SECRET or not auth or not auth.startswith("AKGS "):
        return False
    try:
        parts = dict(p.split("=", 1) for p in auth[5:].split(","))
        ts = int(parts["ts"])
    except (ValueError, KeyError):
        return False
    if abs(time.time() - ts) > 300:  # replay window
        return False
    exp = hmac.new(SHARED_SECRET.encode(), f"{ts}:{path}".encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(exp, parts.get("sig", ""))


@app.get("/webhook")
def verify(request: Request):
    q = request.query_params
    if q.get("hub.mode") == "subscribe" and VERIFY_TOKEN and hmac.compare_digest(q.get("hub.verify_token", ""), VERIFY_TOKEN):
        return Response(q.get("hub.challenge", ""), media_type="text/plain")
    raise HTTPException(403)


@app.post("/webhook")
async def receive(request: Request):
    raw = await request.body()
    if len(raw) > MAX_BODY or not _verify_meta(raw, request.headers.get("x-hub-signature-256")):
        raise HTTPException(403)
    payload = json.loads(raw)
    fields = {ch.get("field") for e in payload.get("entry", []) for ch in e.get("changes", []) or []}
    has_messaging = any(e.get("messaging") for e in payload.get("entry", []))
    if has_messaging or not fields or not fields <= ALLOWED_FIELDS:
        return {"ok": True, "stored": False}  # acknowledged, discarded
    dedupe = hashlib.sha256(raw).hexdigest()
    with _lock:
        conn = db()
        try:
            conn.execute("INSERT OR IGNORE INTO events (received, body, signature, dedupe) VALUES (?,?,?,?)",
                         (time.time(), raw.decode(), request.headers.get("x-hub-signature-256"), dedupe))
            conn.execute("DELETE FROM events WHERE received < ?", (time.time() - RETENTION_S,))
            conn.commit()
        finally:
            conn.close()
    return {"ok": True, "stored": True}


@app.get("/events")
def events(request: Request, after: int = 0):
    path = f"/events?after={after}"
    if not _verify_client(request.headers.get("authorization"), path):
        raise HTTPException(401)
    conn = db()
    try:
        rows = conn.execute("SELECT id, body, signature FROM events WHERE id > ? ORDER BY id LIMIT 200", (after,)).fetchall()
    finally:
        conn.close()
    return {"events": [{"id": r[0], "body": r[1], "signature": r[2]} for r in rows]}


@app.get("/health")
def health():
    return {"ok": True, "configured": bool(APP_SECRET and VERIFY_TOKEN and SHARED_SECRET)}
