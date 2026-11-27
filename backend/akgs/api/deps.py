"""Shared API dependencies: DB session, authentication, CSRF, serialization."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Iterator

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import AuthSession
from ..security.core import CSRF_HEADER, SESSION_COOKIE, resolve_session

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def current_session(request: Request, db: Session = Depends(get_db)) -> AuthSession:
    token = request.cookies.get(SESSION_COOKIE)
    auth = request.headers.get("authorization", "")
    if not token and auth.lower().startswith("bearer "):
        token = auth[7:]
    s = resolve_session(db, token, client_ip(request))
    if not s:
        raise HTTPException(401, "Not signed in")
    if request.method not in SAFE_METHODS:
        # Cookie sessions require the CSRF header (double-submit bound to the session).
        if request.cookies.get(SESSION_COOKIE) and request.headers.get(CSRF_HEADER) != s.csrf_token:
            raise HTTPException(403, "CSRF token missing or invalid")
    return s


Auth = Depends(current_session)


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat() + "Z" if dt else None


def row(obj: Any, fields: list[str]) -> dict:
    out = {}
    for f in fields:
        v = getattr(obj, f, None)
        out[f] = iso(v) if isinstance(v, datetime) else v
    return out


def page_params(limit: int = 50, offset: int = 0) -> tuple[int, int]:
    return max(1, min(200, limit)), max(0, offset)
