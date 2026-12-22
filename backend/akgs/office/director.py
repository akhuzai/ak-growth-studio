"""The executive director. Every half hour it looks at what each employee really produced (not how many jobs ran), repairs what it may
repair, gives idle time to useful work, and closes proven gaps by hiring or by giving an employee what it lacked. Every action is a row
in office_reports with the reason, so it can be checked."""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from sqlalchemy.orm import Session

from .. import activity, settings
from ..agents import AGENTS
from ..models import ActivityLog, Competitor, Job, Schedule, utcnow
from . import tools
from .models import Employee, Report, ensure

NOT_OUTPUT = {"sources", "waiting", "line", "left", "cached", "cost", "total", "sample", "n", "stuck", "decisions", "reels", "following", "expired", "blocked", "refused"}
# reads and in-app work only: a failed upload, like or reply is never repeated by the director
RETRY_OK = {"ig_incremental_sync", "ig_media_refresh", "ig_historical_sync", "ig_account_snapshot", "metrics_sweep", "comment_reconcile", "studio_analyze", "studio_daily",
            "studio_recut", "studio_rescue", "competitors_refresh", "trends_refresh", "office_market", "office_library", "office_ideas", "office_partners", "office_learn",
            "youtube_analytics", "youtube_inventory", "content_dna", "video_doctor", "audience_requests", "backup", "analyze_published_media"}
ON_CALL = {"video_director": "ينتظر فيديو خام جديد", "studio_producer": "ينتظر فيديو خام جديد", "photo_analyst": "ينتظر صور", "caption_specialist": "ينتظر فيديو خام جديد",
           "auto_recognition": "يشتغل لما ينزل ريل جديد", "central_ai": "ينتظر كلامك أو مهمة منك", "operations": "ينتظر اقتراحات جديدة",
           "memory_keeper": "ينتظر قراراتك", "staff": "ينتظر موعد الجولة الجاية", "publishing_strategist": "ينتظر فيديو توافق عليه", "crossposter": "ينتظر ريل جديد تنزله"}
# their work is to look; finding nothing wrong is the good result
GUARDS = {"account_health", "security_policy", "cost_optimizer", "system_recovery", "chief_executive", "quality_assurance", "chief_of_staff"}


def output(result) -> int:
    """Countable things in a job's result: made, added, analysed ... Bookkeeping numbers do not count."""
    if not isinstance(result, dict):
        return 0
    n = 0
    for k, v in result.items():
        if k in NOT_OUTPUT or isinstance(v, bool):
            continue
        if isinstance(v, (int, float)) and v > 0:
            n += int(v) or 1
        elif isinstance(v, dict):
            n += output(v)
        elif isinstance(v, str) and k in ("path", "url", "day", "video_id", "sent"):
            n += 1
    return n


def scorecard(db: Session) -> list[dict]:
    ensure(db)
    now = utcnow()
    day, six, week = now - timedelta(days=1), now - timedelta(hours=6), now - timedelta(days=7)
    s: dict[str, dict] = defaultdict(lambda: {"done": 0, "out": 0, "week": 0, "failed": 0, "failed6": 0, "runs": 0, "last": None, "err": None})
    for j in db.query(Job.agent, Job.status, Job.result, Job.finished_at, Job.error).filter(Job.finished_at >= week):
        a = s[j.agent]
        o = output(j.result) if j.status == "done" else 0
        a["runs"] += 1
        a["week"] += o
        if o and (a["last"] is None or j.finished_at > a["last"]):
            a["last"] = j.finished_at
        if j.finished_at >= day:
            a["done"] += j.status == "done"
            a["out"] += o
            if j.status == "failed":
                a["failed"] += 1
                a["err"] = (j.error or "")[:160]
                a["failed6"] += j.finished_at >= six
    logged = {x for (x,) in db.query(ActivityLog.agent).filter(ActivityLog.ts >= day, ActivityLog.status == "ok").distinct()}
    from .results import impact
    worth, out = impact(db), []
    for k, sp in AGENTS.items():
        a = s[k]
        if a["failed6"] >= 3 and a["failed6"] * 2 >= a["done"]:
            st, note = "failing", a["err"]
        elif a["out"] or (a["done"] and k in logged):
            st, note = "working", None
        elif k in GUARDS and a["done"]:
            st, note = "guarding", f"فحص {a['done']} مرة في 24 ساعة"
        elif k in ON_CALL:
            st, note = "on_call", ON_CALL[k]
        elif a["runs"] >= 2 and not a["week"]:
            st, note = "no_result", "يشتغل بس ما طلع بنتيجة هالأسبوع"
        elif a["runs"]:
            st, note = "quiet", "ما في شي جديد اليوم"
        else:
            st, note = "new", "للحين ما بدأ"
        out.append({"key": k, "title": sp.title, "does": sp.responsibilities, "quality": (worth.get(k) or {}).get("quality"), "quality_why": (worth.get(k) or {}).get("why"),
                    "ok_rate": round(100 * a["done"] / (a["done"] + a["failed"])) if a["done"] + a["failed"] else None, "status": st, "note": note, "output_24h": a["out"], "output_7d": a["week"],
                    "done_24h": a["done"], "failed_24h": a["failed"], "last_output": a["last"].isoformat() + "Z" if a["last"] else None})
    return out


# --------------------------------------------------------------------------- gaps -> hires
GAPS = [
    # (key, is it a real gap right now?, title, mission, tools, hours, reason shown to him)
    ("story", lambda db: _no_stories(db), "مخطط السلاسل",
     "Find one Reel concept of his that clearly beat his usual (why_reels_win, find_reels, reel) and turn it into a series of three connected videos he can film: "
     "a title for the series, and for each part the car type, the angle and the English first line. Bring it as one idea proposal with the numbers behind it.",
     ["why_reels_win", "find_reels", "reel", "comments", "search_memory", "propose"], 72, "ما في أحد يحول الريل الناجح إلى سلسلة", {"metric": "approved", "target": 3}),
    ("rival", lambda db: any((c.data or {}).get("outliers") for c in db.query(Competitor)), "محلل المنافسين",
     "Look at the exploded posts of similar accounts (market). Pick the one whose idea fits his footage, find his own closest Reel (find_reels), and either start a new edit "
     "from his Reel or propose how to film his own version. Never copy the other video. Say which post inspired it and how many times above normal it was.",
     ["market", "find_reels", "reel", "search_memory", "propose", "make_edit", "make_compilation"], 48, "المنافسين عندهم بوستات تنفجر ومحد يترجمها لشغلك", {"metric": "approved", "target": 4}),
    ("youtube", lambda db: _youtube_weak(db), "مسؤول نمو يوتيوب",
     "His YouTube channel gets far fewer views than Instagram from the same footage. Each round: check numbers and what his strong Reels have in common, then start one new edit for "
     "YouTube from a strong Reel (make_edit for youtube) or one compilation, or remember one measured lesson. Do not start more than one edit per round.",
     ["numbers", "why_reels_win", "market", "find_reels", "make_edit", "make_compilation", "remember"], 24, "يوتيوب ياخذ مشاهدات أقل بوايد من الانستا", {"metric": "edits_ready", "target": 12}),
]


def _no_stories(db: Session) -> bool:
    return any(x["clear"] and x["ratio"] >= 1.3 for x in (settings.get(db, "office.why") or {}).get("found", []))


def _youtube_weak(db: Session) -> bool:
    from ..crosspost import youtube
    return youtube.connected(db)


def close_gaps(db: Session) -> list[dict]:
    acts, seen = [], dict(settings.get(db, "office.gaps") or {})
    for key, real, title, mission, ts, hours, why, goal in GAPS:
        if key in seen or not real(db):
            continue
        e = tools.hire(db, title, mission, ts, hours, why, goal)
        if e is None:
            continue
        seen[key] = utcnow().isoformat(timespec="seconds")
        acts.append({"do": "hired", "who": title, "why": why})
    settings.set_(db, "office.gaps", seen)
    from .results import METRICS, measure
    goals = {g[2]: g[7] for g in GAPS}
    for e in db.query(Employee).filter(Employee.status == "active", Employee.goal.is_(None)):
        e.goal = goals.get(e.title)                                  # hired before goals existed
    # a goal is judged after 30 days: far below it means the job is not worth the time
    for e in db.query(Employee).filter(Employee.status == "active", Employee.created_at < utcnow() - timedelta(days=30)):
        got, want = measure(db, e), (e.goal or {}).get("target") or 0
        if want and got < 0.3 * want:
            e.status = "dismissed"
            acts.append({"do": "dismissed", "who": e.title, "why": f"هدفه {want} {METRICS.get(e.goal['metric'], '')}، وحقق {got:g}"})
    # let go: ten rounds, nothing useful
    for e in db.query(Employee).filter(Employee.status == "active", Employee.runs >= 10):
        if e.useful / e.runs < 0.15:
            e.status = "dismissed"
            acts.append({"do": "dismissed", "who": e.title, "why": f"{e.useful} نتيجة مفيدة من {e.runs} جولة"})
    return acts


# --------------------------------------------------------------------------- the round
def _requeue(db: Session, kind: str, payload: dict, key: str, prio: int = 3) -> bool:
    from ..jobs.core import enqueue
    return enqueue(db, kind, payload, priority=prio, dedupe_key=key, trigger="event") is not None


def round_(db: Session) -> dict:
    ensure(db)
    from ..jobs.core import DEFAULT_SCHEDULES, recover
    now, acts = utcnow(), []
    cards = scorecard(db)
    # 1. repair: interrupted jobs, then one more try for reads that failed for a passing reason
    n = recover(db)
    if n:
        acts.append({"do": "recovered", "who": "system_recovery", "why": f"{n} مهمة انقطعت ورجعت تشتغل"})
    healed = dict(settings.get(db, "office.healed") or {})
    healed = {k: v for k, v in healed.items() if v > (now - timedelta(days=2)).isoformat()}
    for j in db.query(Job).filter(Job.status == "failed", Job.finished_at >= now - timedelta(hours=12), Job.kind.in_(RETRY_OK)).order_by(Job.id.desc()).limit(20):
        k = f"{j.kind}:{sorted((j.payload or {}).items())}"[:150]
        if k in healed or any(w in (j.error or "") for w in ("does not exist", "PROHIBITED", "not a rescue candidate")):
            continue
        healed[k] = now.isoformat()
        if _requeue(db, j.kind, dict(j.payload or {}), f"heal:{j.id}"):
            acts.append({"do": "retried", "who": j.agent, "why": f"{j.kind}: {(j.error or '')[:90]}"})
    settings.set_(db, "office.healed", healed)
    # 2. schedules that fell far behind
    interval = {name: sec for name, _k, sec, _p in DEFAULT_SCHEDULES}
    for s in db.query(Schedule).filter(Schedule.enabled.is_(True), Schedule.next_run_at > now):
        want = interval.get(s.name)
        if want and s.next_run_at > now + timedelta(seconds=max(want, s.interval_seconds) * 2):
            s.next_run_at = now
            acts.append({"do": "rescheduled", "who": s.job_kind, "why": "موعده كان متأخر بوايد"})
    # 3. move capacity: the video analyst works faster while there is a backlog, slower when it is done
    from ..studio import service
    left = len(service._todo(db))
    sch = db.query(Schedule).filter_by(name="studio_analyze").first()
    if sch is not None:
        want = 10 * 60 if left > 40 else 30 * 60
        if sch.interval_seconds != want:
            sch.interval_seconds, sch.next_run_at = want, min(sch.next_run_at, now + timedelta(seconds=want))
            acts.append({"do": "reassigned", "who": "editor", "why": f"باقي {left} فيديو بدون تحليل: كل {want // 60} دقيقة"})
    # 4. nobody idles while there is useful work
    waiting = db.query(Job.id).filter(Job.status == "queued", Job.run_after <= now).count()
    if waiting < 3:
        if left and _requeue(db, "studio_analyze", {}, "sched:studio_analyze", 2):
            acts.append({"do": "assigned", "who": "editor", "why": f"الجهاز فاضي وباقي {left} فيديو للتحليل"})
        if not settings.get(db, "office.why") and _requeue(db, "office_library", {}, "sched:office_library"):
            acts.append({"do": "assigned", "who": "success_analyst", "why": "للحين محد حلل ليش الريلز تنجح"})
    # 5. employees without what they need
    if not db.query(Competitor.id).first() and _requeue(db, "office_market", {}, "sched:office_market", 4):
        acts.append({"do": "assigned", "who": "market_scout", "why": "محلل المنافسين ما عنده ولا حساب يراقبه"})
    acts += close_gaps(db)
    failing = [c["title"] for c in cards if c["status"] == "failing"]
    if failing:
        activity.notify(db, "office_failing", f"{len(failing)} موظف متعثر", "، ".join(failing), level="warning", dedupe_key="office_failing:" + ",".join(failing)[:150])
    count = defaultdict(int)
    for c in cards:
        count[c["status"]] += 1
    db.add(Report(kind="round", text=f"{len(acts)} تدخل", data={"actions": acts, "team": dict(count), "failing": failing}))
    for a in acts:
        activity.log(db, "chief_executive", f"{a['do']}: {a['who']}", "ok", result=a["why"])
    old = [r.id for r in db.query(Report.id).filter(Report.kind == "round").order_by(Report.id.desc()).offset(500)]
    if old:
        db.query(Report).filter(Report.id.in_(old)).delete(synchronize_session=False)
    return {"actions": len(acts), "team": dict(count)}
