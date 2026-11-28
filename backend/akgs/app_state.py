"""Process-wide background services (scheduler, folder watcher, mDNS)."""
from __future__ import annotations

import time

from .config import get_config


class AppState:
    def __init__(self):
        self.scheduler = None
        self.started_at: float | None = None

    def start_background(self) -> None:
        from . import jobs  # noqa: F401
        from .db import session_scope
        from .jobs import handlers  # noqa: F401  (registers handlers)
        from .jobs.core import Scheduler
        from .media.service import watcher
        from .models import WatchedFolder
        from .comments.voice import ensure_seed
        cfg = get_config()
        with session_scope() as db:
            ensure_seed(db)
            from . import activity, settings as st
            fixed = st.repair(db)
            # 2.0.6 switched liking off for good after one like on a deleted comment failed: undo that
            from .models import Capability
            cap = db.get(Capability, "comment_likes")
            if cap and cap.status == "unavailable" and "could not be loaded" in (cap.detail or ""):
                cap.status, cap.detail = "unverified", "re-enabled: the earlier failure was a deleted comment"
                fixed.append("comment_likes capability re-enabled")
            if fixed:
                activity.log(db, "chief_of_staff", "Settings outside their allowed range were reset", "warn",
                             result="; ".join(fixed))
            folders = [(f.id, f.path) for f in db.query(WatchedFolder).filter_by(enabled=True)]
        self.scheduler = Scheduler(workers=cfg.boot.workers)
        self.scheduler.start()
        watcher.start(folders)
        self.started_at = self.started_at or time.time()

    def stop_background(self) -> None:
        from .db import dispose_all
        from .media.service import watcher
        if self.scheduler:
            self.scheduler.stop()
            self.scheduler = None
        watcher.stop()
        dispose_all()


state = AppState()
