"""Activity log + notifications. Only real, recorded operations are ever written here."""
from __future__ import annotations

import time
from contextlib import contextmanager
from datetime import timedelta
from typing import Any, Iterator

from sqlalchemy.orm import Session

from .models import ActivityLog, Notification, utcnow

LEVELS = {"info": 0, "action": 1, "warning": 2, "critical": 3}


def log(db: Session, agent: str, task: str, status: str = "ok", *, source: str | None = None,
        result: str | None = None, error: str | None = None, duration_ms: int | None = None,
        cost_usd: float = 0.0, job_id: int | None = None, retry: str | None = None,
        evidence: dict | None = None, external_write: bool = False) -> ActivityLog:
    row = ActivityLog(agent=agent, task=task[:200], status=status, source=source, result=result,
                      error=(error[:2000] if error else None), duration_ms=duration_ms, cost_usd=cost_usd,
                      job_id=job_id, retry=retry, evidence=evidence, external_write=external_write)
    db.add(row)
    db.flush()
    return row


@contextmanager
def timed(db: Session, agent: str, task: str, **kw) -> Iterator[dict[str, Any]]:
    """Context manager that logs duration + outcome. Callers fill ctx['result'] / ctx['status']."""
    ctx: dict[str, Any] = {"status": "ok", "result": None, "evidence": None, "cost_usd": 0.0}
    t0 = time.perf_counter()
    try:
        yield ctx
    except Exception as e:
        log(db, agent, task, "failed", error=f"{type(e).__name__}: {e}",
            duration_ms=int((time.perf_counter() - t0) * 1000), **kw)
        raise
    else:
        log(db, agent, task, ctx["status"], result=ctx["result"], evidence=ctx["evidence"],
            cost_usd=ctx["cost_usd"], duration_ms=int((time.perf_counter() - t0) * 1000), **kw)


def notify(db: Session, kind: str, title: str, body: str | None = None, *, level: str = "info",
           ref: dict | None = None, dedupe_key: str | None = None, dedupe_hours: int = 24) -> Notification | None:
    """Create a notification unless an identical one was raised recently (keeps noise down)."""
    if dedupe_key:
        since = utcnow() - timedelta(hours=dedupe_hours)
        exists = db.query(Notification).filter(Notification.dedupe_key == dedupe_key,
                                               Notification.ts >= since).first()
        if exists:
            return None
    n = Notification(kind=kind, title=title[:300], body=body, level=level, ref=ref, dedupe_key=dedupe_key)
    db.add(n)
    db.flush()
    return n
