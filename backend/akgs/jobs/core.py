"""Persistent job queue + scheduler + worker pool (SQLite-backed, crash-safe).

* Jobs persist in the `jobs` table; workers claim them with a lease. On start, expired leases
  are recovered (System Recovery Agent) instead of being lost or double-run.
* Dedupe keys prevent duplicate work (e.g. one analysis per asset version).
* Priority queue: an urgent worker only takes priority >= 8 (comment processing/actions) so
  comment handling never waits behind heavy video analysis.
* Schedules fire recurring jobs; a schedule missed while the host was off is enqueued once on
  start (reconciliation), never back-filled with fabricated runs.
"""
from __future__ import annotations

import logging
import threading
import time
import traceback
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Callable

from sqlalchemy import or_, update
from sqlalchemy.orm import Session

from .. import activity, policy
from ..agents import AgentSpec, agent_for_kind
from ..db import session_scope
from ..models import Job, Schedule, utcnow

log = logging.getLogger("akgs.jobs")

URGENT_PRIORITY = 8
LEASE_SECONDS = 900


class Retry(Exception):
    """Raise from a handler to retry later without counting as a hard failure."""

    def __init__(self, msg: str, delay_s: float = 60):
        super().__init__(msg)
        self.delay_s = delay_s


class Blocked(Exception):
    """Handler cannot run now (budget/policy/capability). Re-queued later, no retry consumed."""

    def __init__(self, msg: str, until_s: float = 3600):
        super().__init__(msg)
        self.until_s = until_s


class Cancelled(Exception):
    pass


@dataclass
class JobContext:
    job_id: int
    kind: str
    agent: AgentSpec
    payload: dict
    db: Session
    _cost: float = 0.0

    def require(self, action: str, *, owner_approved: bool = False) -> None:
        if action not in self.agent.actions:
            raise policy.PolicyViolation(f"Agent '{self.agent.key}' is not allowed to perform '{action}'")
        policy.require(self.db, action, owner_approved=owner_approved)

    def allowed(self, action: str) -> bool:
        if action not in self.agent.actions:
            return False
        return policy.evaluate(self.db, action).allowed

    def check_cancel(self) -> None:
        """Honour owner cancellation. Reads through a separate read-only session (WAL allows this
        while the handler holds its write transaction) so pending changes are never discarded."""
        from ..db import SessionLocal
        s = SessionLocal()
        try:
            flag = s.query(Job.cancel_requested).filter(Job.id == self.job_id).scalar()
        finally:
            s.close()
        if flag:
            raise Cancelled("Cancelled by owner")

    def add_cost(self, usd: float) -> None:
        self._cost += usd

    def log(self, task: str, status: str = "ok", **kw) -> None:
        activity.log(self.db, self.agent.key, task, status, job_id=self.job_id, **kw)


Handler = Callable[[JobContext], Any]
HANDLERS: dict[str, Handler] = {}


def handler(kind: str):
    def deco(fn: Handler) -> Handler:
        agent_for_kind(kind)  # validates ownership at import time
        HANDLERS[kind] = fn
        return fn
    return deco


# --------------------------------------------------------------------------- enqueue
def enqueue(db: Session, kind: str, payload: dict | None = None, *, priority: int = 5,
            dedupe_key: str | None = None, run_after=None, trigger: str = "event",
            max_attempts: int = 4) -> Job | None:
    agent = agent_for_kind(kind)
    if dedupe_key:
        existing = db.query(Job).filter(Job.dedupe_key == dedupe_key,
                                        Job.status.in_(("queued", "running", "blocked"))).first()
        if existing:
            if existing.status == "queued":
                if priority > existing.priority:
                    existing.priority = priority
                wanted = run_after or utcnow()
                if existing.run_after > wanted:  # e.g. account just connected -> run blocked sync now
                    existing.run_after = wanted
            return None
    j = Job(kind=kind, agent=agent.key, payload=payload or {}, priority=priority, dedupe_key=dedupe_key,
            run_after=run_after or utcnow(), trigger=trigger, max_attempts=max_attempts)
    db.add(j)
    db.flush()
    return j


def cancel(db: Session, job_id: int) -> bool:
    j = db.get(Job, job_id)
    if not j or j.status in ("done", "failed", "cancelled"):
        return False
    if j.status in ("queued", "blocked"):
        j.status, j.finished_at, j.error = "cancelled", utcnow(), "Cancelled by owner"
    else:
        j.cancel_requested = True
    return True


# --------------------------------------------------------------------------- recovery
def recover(db: Session, at_startup: bool = False) -> int:
    """Requeue jobs whose worker died. At start-up every 'running' job belongs to the previous (dead) process,
    lease or not - waiting for its lease (20 min) blocked the like/reply executor after each update."""
    now = utcnow()
    q = db.query(Job).filter(Job.status == "running")
    if not at_startup:
        q = q.filter(or_(Job.lease_until.is_(None), Job.lease_until < now))
    stale = q.all()
    for j in stale:
        j.status = "queued" if j.attempts < j.max_attempts else "failed"
        j.lease_until = None
        j.error = (j.error or "") + " | recovered after interrupted run"
        activity.log(db, "system_recovery", f"Recovered interrupted job #{j.id} ({j.kind})",
                     "ok" if j.status == "queued" else "failed", job_id=j.id,
                     retry=f"attempt {j.attempts}/{j.max_attempts}")
    return len(stale)


def reconcile_schedules(db: Session) -> int:
    """Enqueue at most one run for each schedule that was missed while the host was offline."""
    n = 0
    now = utcnow()
    for s in db.query(Schedule).filter(Schedule.enabled.is_(True), Schedule.next_run_at <= now).all():
        if enqueue(db, s.job_kind, dict(s.payload or {}), priority=s.priority, dedupe_key=f"sched:{s.name}",
                   trigger="schedule"):
            n += 1
        s.last_enqueued_at = now
        s.next_run_at = now + timedelta(seconds=s.interval_seconds)
    return n


DEFAULT_SCHEDULES = [
    # name, kind, interval seconds, priority
    ("incremental_sync", "ig_incremental_sync", 10 * 60, 6),
    ("account_snapshot", "ig_account_snapshot", 6 * 3600, 5),
    ("stories_sync", "ig_stories_sync", 4 * 3600, 4),
    ("historical_sync", "ig_historical_sync", 30 * 60, 3),
    ("media_refresh", "ig_media_refresh", 30 * 60, 3),  # daily pass over all posts, a few pages per run
    ("comment_sync", "comment_sync", 60, 8),  # every minute (owner request, 2.0.5)
    ("comment_reconcile", "comment_reconcile", 30 * 60, 7),
    ("action_executor", "comment_action_execute", 30, 9),
    ("metrics_sweep", "metrics_sweep", 15 * 60, 5),
    ("viral_radar", "viral_radar", 30 * 60, 5),
    ("video_doctor", "video_doctor", 2 * 3600, 4),
    ("folder_scan", "folder_scan", 5 * 60, 4),
    ("publish_next", "publish_next", 3 * 3600, 3),
    ("posting_times", "posting_times", 24 * 3600, 3),
    ("content_dna", "content_dna", 24 * 3600, 3),
    ("audience_requests", "audience_requests", 6 * 3600, 3),
    ("fatigue_check", "fatigue_check", 24 * 3600, 2),
    ("conversion_analysis", "conversion_analysis", 24 * 3600, 2),
    ("daily_brief", "daily_brief", 3 * 3600, 4),
    ("strategy_review", "strategy_review", 7 * 24 * 3600, 3),
    ("experiments_review", "experiments_review", 24 * 3600, 2),
    ("ideas_generate", "ideas_generate", 12 * 3600, 2),
    ("trends_refresh", "trends_refresh", 12 * 3600, 2),
    ("competitors_refresh", "competitors_refresh", 24 * 3600, 2),
    ("sponsor_scan", "sponsor_scan", 12 * 3600, 2),
    ("health_check", "health_check", 30 * 60, 6),
    ("token_refresh", "token_refresh", 24 * 3600, 6),
    ("cost_review", "cost_review", 3600, 4),
    ("policy_audit", "policy_audit", 24 * 3600, 3),
    ("backup", "backup", 24 * 3600, 3),
    ("retention", "retention", 24 * 3600, 1),
    ("voice_learn", "voice_learn", 24 * 3600, 2),
    ("brain_pulse", "brain_pulse", 10 * 60, 5),  # v3: what is happening across all posts, pile-on warnings
    ("crosspost_scan", "crosspost_scan", 10 * 60, 4),  # 2.0.46: new Reels -> YouTube / TikTok
    ("youtube_inventory", "youtube_inventory", 24 * 3600, 3),  # 2.0.47: read every video on the channel
    ("youtube_analytics", "youtube_analytics", 3 * 3600, 3),   # 2.0.47: watch hours / Shorts views / snapshots
    ("youtube_languages", "youtube_languages", 12 * 3600, 2),
    ("youtube_revive", "youtube_revive", 24 * 3600, 2),        # 2.0.47: better text + playlists for old videos
    ("brain_learn", "brain_learn", 24 * 3600, 3),  # v3: outcomes -> lessons for approval, like speed recovery
    ("plan_generate", "plan_generate", 24 * 3600, 2),
    ("studio_analyze", "studio_analyze", 30 * 60, 2),  # video editor: a few Reels per run, cached ones skipped
    ("studio_recut", "studio_recut", 12 * 3600, 2),    # video editor: new Shorts drafts while fewer than 8 wait
    ("studio_rescue", "studio_rescue", 6 * 3600, 2),   # video editor: new edits of Reels whose Short got no views (max 4/day)
    ("studio_queue", "studio_queue", 10 * 60, 4),      # YouTube edits go up at the next free time
    ("studio_trials", "studio_trials", 3600, 3),       # one Reel, several openings, as Trial Reels
    ("studio_daily", "studio_daily", 3 * 3600, 3),     # one Reel a day for Instagram, waiting for his approval
    # the office (office/): director, memory, research, proposals, hired specialists
    ("ai_local", "ai_local", 5 * 60, 5),
    ("office_index", "office_index", 10 * 60, 3),
    ("office_direct", "office_direct", 30 * 60, 6),
    ("office_missions", "office_missions", 2 * 60, 7),
    ("office_review", "office_review", 10 * 60, 5),
    ("office_learn", "office_learn", 6 * 3600, 3),
    ("office_lead", "office_lead", 2 * 3600, 4),
    ("office_results", "office_results", 3 * 3600, 3),
    ("office_library", "office_library", 24 * 3600, 3),
    ("office_market", "office_market", 24 * 3600, 3),
    ("office_ideas", "office_ideas", 12 * 3600, 3),
    ("office_partners", "office_partners", 24 * 3600, 2),
    ("partners_scan", "partners_scan", 3 * 3600, 2),     # partnerships: read company websites, write letters for his approval
    ("partners_mail", "partners_mail", 30 * 60, 3),      # answers of companies he wrote to
    ("office_staff", "office_staff", 60 * 60, 3),
    ("office_day", "office_day", 30 * 60, 4),          # does its work once, after 21:00 Bahrain
    ("monthly_report", "report_generate", 30 * 24 * 3600, 1),
]


# Older defaults moved to new ones; a row still on the old default is updated once.
_OLD_DEFAULT_INTERVALS = {"comment_sync": 2 * 60, "studio_recut": 24 * 3600, "studio_rescue": 24 * 3600}


def ensure_schedules(db: Session) -> None:
    for name, kind, interval, prio in DEFAULT_SCHEDULES:
        existing = db.query(Schedule).filter_by(name=name).first()
        if existing and _OLD_DEFAULT_INTERVALS.get(name) == existing.interval_seconds:
            existing.interval_seconds = interval
        if not existing:
            first = utcnow() + timedelta(seconds=interval) if name in ("monthly_report", "strategy_review") else utcnow()
            db.add(Schedule(name=name, job_kind=kind, interval_seconds=interval, priority=prio, next_run_at=first,
                            payload={"report": "monthly"} if name == "monthly_report" else {}))
    db.flush()


# --------------------------------------------------------------------------- execution
def claim(db: Session, min_priority: int = 0) -> Job | None:
    now = utcnow()
    candidates = (db.query(Job.id).filter(Job.status == "queued", Job.run_after <= now, Job.priority >= min_priority)
                  .order_by(Job.priority.desc(), Job.id.asc()).limit(5).all())
    for (jid,) in candidates:
        kind = db.query(Job.kind).filter(Job.id == jid).scalar()
        lease = max(LEASE_SECONDS, 2 * agent_for_kind(kind).max_runtime_s)
        res = db.execute(update(Job).where(Job.id == jid, Job.status == "queued").values(
            status="running", lease_until=now + timedelta(seconds=lease), started_at=now,
            attempts=Job.attempts + 1))
        if res.rowcount == 1:
            db.commit()
            return db.get(Job, jid)
    return None


def run_job(job_id: int) -> str:
    """Execute one claimed job in its own transaction. Returns final status."""
    with session_scope() as db:
        j = db.get(Job, job_id)
        kind, payload = j.kind, dict(j.payload or {})
        agent = agent_for_kind(kind)
        if agent.key != j.agent:
            j.status, j.error = "failed", "Agent/kind mismatch (refused)"
            return "failed"
    fn = HANDLERS.get(kind)
    t0 = time.perf_counter()
    status, err, result, delay = "done", None, None, 0.0
    cost = 0.0
    try:
        if fn is None:
            raise RuntimeError(f"No handler registered for {kind}")
        with session_scope() as db:
            ctx = JobContext(job_id, kind, agent, payload, db)
            result = fn(ctx)
            cost = ctx._cost
    except Cancelled as e:
        status, err = "cancelled", str(e)
    except Blocked as e:
        status, err, delay = "blocked", str(e), e.until_s
    except Retry as e:
        status, err, delay = "retry", str(e), e.delay_s
    except policy.ProhibitedAction as e:
        status, err = "failed", f"PROHIBITED: {e}"
    except policy.PolicyViolation as e:
        status, err = "blocked", f"Policy: {e}"
        delay = 1800
    except Exception as e:  # noqa: BLE001
        status, err = "retry", f"{type(e).__name__}: {e}"
        log.warning("job %s (%s) failed: %s", job_id, kind, traceback.format_exc())
        delay = -1
    with session_scope() as db:
        j = db.get(Job, job_id)
        j.lease_until = None
        j.cost_usd = (j.cost_usd or 0) + cost
        elapsed = int((time.perf_counter() - t0) * 1000)
        if status == "retry":
            if j.attempts >= j.max_attempts:
                j.status, j.error, j.finished_at = "failed", err, utcnow()
                activity.log(db, agent.key, f"{kind} failed permanently", "failed", error=err, job_id=j.id,
                             duration_ms=elapsed, retry=f"{j.attempts}/{j.max_attempts} exhausted")
            else:
                backoff = delay if delay > 0 else min(3600, 30 * (2 ** (j.attempts - 1)))
                j.status, j.error, j.run_after = "queued", err, utcnow() + timedelta(seconds=backoff)
                activity.log(db, agent.key, f"{kind} will retry", "warn", error=err, job_id=j.id,
                             duration_ms=elapsed, retry=f"attempt {j.attempts}/{j.max_attempts}, next in {int(backoff)}s")
            return j.status
        if status == "blocked":
            j.status, j.error = "queued", err
            j.attempts = max(0, j.attempts - 1)  # blocked runs don't consume retries
            j.run_after = utcnow() + timedelta(seconds=delay)
            # a planned pause (e.g. "waiting for idle hours") is not a problem: note it once per 6 h, not per post
            from ..models import ActivityLog
            if not db.query(ActivityLog.id).filter(ActivityLog.task == f"{kind} paused", ActivityLog.error == err,
                                                   ActivityLog.ts >= utcnow() - timedelta(hours=6)).first():
                activity.log(db, agent.key, f"{kind} paused", "info", error=err, job_id=j.id, duration_ms=elapsed)
            return "blocked"
        j.status, j.error, j.finished_at = status, err, utcnow()
        if isinstance(result, dict):
            j.result = result
        if status == "failed":
            activity.log(db, agent.key, f"{kind} refused", "failed", error=err, job_id=j.id)
        return status


class Scheduler:
    def __init__(self, workers: int = 2, tick_s: float = 2.0):
        self.workers = max(1, workers)
        self.tick_s = tick_s
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self.started_at: float | None = None

    def start(self) -> None:
        with session_scope() as db:
            ensure_schedules(db)
            n = recover(db, at_startup=True)
            m = reconcile_schedules(db)
            activity.log(db, "system_recovery", "Scheduler started", "ok",
                         result=f"recovered {n} interrupted job(s); {m} missed schedule(s) enqueued once")
        self._stop.clear()
        self.started_at = time.time()
        specs = [("urgent", URGENT_PRIORITY)] + [(f"w{i}", 0) for i in range(self.workers)]
        for name, minp in specs:
            t = threading.Thread(target=self._worker, args=(minp,), name=f"akgs-{name}", daemon=True)
            t.start()
            self._threads.append(t)
        t = threading.Thread(target=self._ticker, name="akgs-ticker", daemon=True)
        t.start()
        self._threads.append(t)

    def stop(self, timeout: float = 10) -> None:
        self._stop.set()
        for t in self._threads:
            t.join(timeout=timeout)
        self._threads.clear()

    @property
    def running(self) -> bool:
        return any(t.is_alive() for t in self._threads)

    def _ticker(self) -> None:
        while not self._stop.is_set():
            try:
                with session_scope() as db:
                    reconcile_schedules(db)
                    # lease renewal is implicit (long jobs get LEASE_SECONDS); recover dead workers
                    recover(db)
            except Exception:  # noqa: BLE001
                log.exception("ticker error")
            self._stop.wait(self.tick_s * 2.5)

    def _worker(self, min_priority: int) -> None:
        while not self._stop.is_set():
            try:
                with session_scope() as db:
                    j = claim(db, min_priority)
                    jid = j.id if j else None
                if jid is None:
                    self._stop.wait(self.tick_s)
                    continue
                run_job(jid)
            except Exception:  # noqa: BLE001
                log.exception("worker error")
                self._stop.wait(self.tick_s)


def drain(max_jobs: int = 100, min_priority: int = 0) -> int:
    """Run queued jobs synchronously (tests / CLI `akgs run-once`)."""
    n = 0
    while n < max_jobs:
        with session_scope() as db:
            j = claim(db, min_priority)
            jid = j.id if j else None
        if jid is None:
            break
        run_job(jid)
        n += 1
    return n
