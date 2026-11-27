"""Database engine/session management.

SQLite in WAL mode, with busy_timeout so background workers and the API can share it.
Real and Demo data live in separate files (see Config.db_path) and are never mixed.
"""
from __future__ import annotations

import json
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import URL
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from .config import get_config

_lock = threading.RLock()
_engines: dict[str, Engine] = {}
_factories: dict[str, sessionmaker] = {}


def _json_default(o):
    try:
        import numpy as np
        if isinstance(o, np.generic):
            return o.item()
        if isinstance(o, np.ndarray):
            return o.tolist()
    except ImportError:  # pragma: no cover
        pass
    if isinstance(o, (set, frozenset)):
        return sorted(o)
    if hasattr(o, "isoformat"):
        return o.isoformat()
    raise TypeError(f"Object of type {type(o).__name__} is not JSON serializable")


def _dumps(o) -> str:
    return json.dumps(o, default=_json_default, ensure_ascii=False)


def _make_engine(path: Path) -> Engine:
    engine = create_engine(
        URL.create("sqlite", database=str(path)),  # no URL parsing: paths may contain % or spaces
        json_serializer=_dumps,
        connect_args={"check_same_thread": False, "timeout": 30},
        pool_pre_ping=True,
    )

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn, _rec):  # pragma: no cover - trivial
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA busy_timeout=30000")
        cur.close()

    return engine


def engine_for(mode: str | None = None) -> Engine:
    cfg = get_config()
    mode = mode or cfg.boot.data_mode
    with _lock:
        if mode not in _engines:
            _engines[mode] = _make_engine(cfg.db_path(mode))
            _factories[mode] = sessionmaker(bind=_engines[mode], expire_on_commit=False)
        return _engines[mode]


def current_mode() -> str:
    return get_config().boot.data_mode


def SessionLocal(mode: str | None = None) -> Session:
    engine_for(mode)
    return _factories[mode or current_mode()]()


@contextmanager
def session_scope(mode: str | None = None) -> Iterator[Session]:
    """Transactional scope with retry on 'database is locked'."""
    s = SessionLocal(mode)
    try:
        yield s
        for attempt in range(5):
            try:
                s.commit()
                break
            except OperationalError as e:  # pragma: no cover - contention path
                if "locked" not in str(e).lower() or attempt == 4:
                    raise
                time.sleep(0.2 * (2 ** attempt))
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def dispose_all() -> None:
    with _lock:
        for e in _engines.values():
            e.dispose()
        _engines.clear()
        _factories.clear()


def init_db(mode: str | None = None) -> None:
    """Create/upgrade schema via Alembic migrations."""
    from .migrate import upgrade_to_head
    upgrade_to_head(engine_for(mode))
