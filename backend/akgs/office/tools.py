"""What the central AI (and the employees it hires) can really do. Reading is free. Making prepares work inside the app.
Nothing here publishes, messages, spends, signs or changes an account setting: those become a proposal the owner decides."""
from __future__ import annotations

import json
import re
from datetime import timedelta
from typing import Callable

from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import settings
from ..ai import router as ai
from ..intel import perf
from ..models import ActivityLog, CalendarItem, Comment, Job, Media, PublishItem, Sponsor, utcnow
from . import memory
from .models import Employee, Memory, Proposal

BAHRAIN = timedelta(hours=3)
# work an AI may start: it only reads, analyses or prepares inside the app
SAFE_JOBS = {"ig_incremental_sync": "يحدّث البوستات من انستقرام", "comment_sync": "يقرا الكومنتات الجديدة", "studio_analyze": "يحلل دفعة فيديوهات",
             "studio_daily": "يجهز ريلز الانستا الجاية", "studio_recut": "يصنع شورتس من أقوى اللحظات", "studio_rescue": "يعيد مونتاج ريل ضعيف على يوتيوب",
             "office_market": "يبحث في المنافسين والترندات", "competitors_refresh": "يحدّث أرقام المنافسين", "trends_refresh": "يقرا الأخبار",
             "office_library": "يحلل ليش الريلز تنجح", "office_ideas": "يطلع أفكار تصوير", "office_partners": "يجهز عروض رعاية", "partners_scan": "يدور شركات للشراكة ويكتب رسايلها", "video_doctor": "يشخص الريلز",
             "audience_requests": "يجمع طلبات الجمهور", "health_check": "يفحص صحة النظام", "youtube_analytics": "يحدّث أرقام يوتيوب", "report_generate": "يطلع تقرير الشهر",
             "studio_trials": "يجهز نفس الريل بافتتاحيات مختلفة كتجربة تريل",
             "youtube_languages": "يترجم عناوين يوتيوب ويحطها لموافقته"}
KINDS = ("idea", "collab", "setting", "hire", "rule")


class Ctx:
    def __init__(self, db: Session, agent: str, *, owner_spoke: bool = False):
        self.db, self.agent, self.owner_spoke = db, agent, owner_spoke
        self.jobs: list[dict] = []
        self.made: list[int] = []            # proposals
        self.saved = 0                       # memory lines
        self.called: set[str] = set()
        self.seen: list[str] = []            # what the tools answered in this run: the only source for numbers


TOOLS: dict[str, tuple[str, Callable]] = {}


def tool(doc: str):
    def deco(fn):
        TOOLS[fn.__name__] = (doc, fn)
        return fn
    return deco


def _public(x) -> str:
    return ai.untrusted(json.dumps(x, ensure_ascii=False, default=str), 3500)


def _reel(db: Session, m: Media, views: float | None = None) -> dict:
    return {"id": m.id, "date": m.timestamp.date().isoformat() if m.timestamp else None, "caption": (m.caption or "").split("\n")[0][:80],
            "views": int(views if views is not None else perf.latest(db, m.id, "views") or 0) or "N/A", "link": m.permalink}


# --------------------------------------------------------------------------- reading
@tool("numbers {days:int} - followers, views, uploads, likes and replies of the period, YouTube totals")
def numbers(c: Ctx, days: int = 7):
    db, since = c.db, utcnow() - timedelta(days=max(1, min(int(days), 365)))
    from ..ig.account import active_account
    from ..models import CommentAction
    a = active_account(db)
    ms = db.query(Media).filter(Media.is_story.is_(False), Media.timestamp >= since).all()
    v = [(perf.latest(db, m.id, "views") or 0, m) for m in ms]
    acts = dict(db.query(CommentAction.action, func.count()).filter(CommentAction.status == "done", CommentAction.executed_at >= since).group_by(CommentAction.action).all())
    from ..crosspost import youtube
    yt = {k: v for k, v in (youtube.stats(db) if youtube.connected(db) else {}).items() if k in ("subscribers", "views", "videos")}
    return {"followers": a.followers_count if a else "N/A", "posts": len(ms), "views_of_those_posts": int(sum(x for x, _m in v)),
            "best": [_reel(db, m, x) for x, m in sorted(v, key=lambda t: -t[0])[:3]], "likes_given": acts.get("like", 0), "replies": acts.get("reply", 0),
            "new_comments": db.query(Comment).filter(Comment.received_at >= since, Comment.origin == "live").count(), "youtube": yt or "N/A"}


@tool("find_reels {query:str, sort:'views'|'new', limit:int} - his Reels whose caption, car or tag contains the words")
def find_reels(c: Ctx, query: str = "", sort: str = "views", limit: int = 8):
    from ..studio import score
    from ..studio.daily import brand_of
    words = [w for w in query.lower().split() if w]
    rows = []
    makes = {b for w in words if (b := brand_of(w))}
    for m in c.db.query(Media).filter(Media.is_story.is_(False), Media.media_type == "VIDEO"):
        car = (score.car_of(c.db, m) or {}).get("label") or ""
        make = brand_of(re.sub(r"#\w+", "", (m.caption or "").split("\n")[0])) or brand_of(car)
        if makes and make and make not in makes:                       # a hashtag of another make does not change which car it is
            continue
        hay = f"{m.caption or ''} {car}".lower()
        if all(w in hay for w in words):
            rows.append((perf.latest(c.db, m.id, "views") or 0, m))
    rows.sort(key=(lambda t: -(t[1].timestamp.timestamp() if t[1].timestamp else 0)) if sort == "new" else (lambda t: -t[0]))
    return _public({"found": len(rows), "reels": [_reel(c.db, m, v) for v, m in rows[:max(1, min(int(limit), 15))]]})


@tool("reel {id:int} - why one Reel got its views: rates against his usual, reasons, advice")
def reel(c: Ctx, id: int):  # noqa: A002
    from ..intel import doctor
    m = c.db.get(Media, int(id))
    if m is None:
        return {"error": "no such Reel"}
    d = doctor.diagnose(c.db, m, doctor.baselines(c.db, perf.reels(c.db)))
    return _public({**_reel(c.db, m), **{k: d.get(k) for k in ("verdict", "views_vs_usual", "reasons", "good", "actions", "rates", "usual")}})


@tool("why_reels_win {} - measured patterns: which traits go with more or fewer views in his whole library")
def why_reels_win(c: Ctx):
    r = settings.get(c.db, "office.why") or {}
    return {**{k: r.get(k) for k in ("at", "reels", "method")}, "found": (r.get("found") or [])[:14]} if r else {"error": "not measured yet; run_job office_library"}


@tool("market {} - followed accounts, their posts that exploded, popular car videos on YouTube, news")
def market(c: Ctx):
    from .research import market_view
    return _public(market_view(c.db))


@tool("comments {query:str, limit:int} - recent public comments of the audience")
def comments(c: Ctx, query: str = "", limit: int = 15):
    q = c.db.query(Comment).filter(Comment.from_owner.is_(False))
    if query:
        q = q.filter(Comment.text.ilike(f"%{query[:60]}%"))
    return _public([(x.text or "")[:140] for x in q.order_by(Comment.id.desc()).limit(max(1, min(int(limit), 30)))])


@tool("team {} - each employee: status, real output, failures, what the director did")
def team(c: Ctx):
    from .director import scorecard
    return [{k: s[k] for k in ("title", "status", "output_24h", "failed_24h", "note")} for s in scorecard(c.db)]


@tool("problems {} - failed jobs of the last day, account health, errors")
def problems(c: Ctx):
    since = utcnow() - timedelta(days=1)
    bad = c.db.query(Job).filter(Job.status == "failed", Job.finished_at >= since).order_by(Job.id.desc()).limit(10)
    return {"failed_jobs": [{"kind": j.kind, "error": (j.error or "")[:160]} for j in bad], "health": (settings.get(c.db, "health.last") or {}).get("verified_problems"),
            "autopilot": settings.get(c.db, "autopilot.enabled"), "warnings": [f"{a.task}: {(a.error or a.result or '')[:120]}" for a in
            c.db.query(ActivityLog).filter(ActivityLog.ts >= since, ActivityLog.status.in_(("failed", "warn"))).order_by(ActivityLog.id.desc()).limit(8)]}


@tool("inbox {} - everything waiting for his decision, and what goes up next")
def inbox(c: Ctx):
    from . import inbox as box
    v = box.view(c.db)
    up = [{"title": (p.caption or "").split("\n")[0], "at_bahrain": (p.scheduled_for + BAHRAIN).strftime("%Y-%m-%d %H:%M")} for p in
          c.db.query(PublishItem).filter(PublishItem.status == "pending", PublishItem.scheduled_for.isnot(None)).order_by(PublishItem.scheduled_for).limit(8)]
    return {"waiting": [{k: i.get(k) for k in ("id", "kind", "title")} for i in v["items"]][:25], "going_up_on_instagram": up}


@tool("costs {} - AI spending today and this month against his limits")
def costs(c: Ctx):
    b = ai.budget_status(c.db)
    return {k: b[k] for k in ("spent_today", "daily_budget", "spent_month", "monthly_budget")}


@tool("business {} - sponsors, prospects and offers")
def business(c: Ctx):
    return {"sponsors": [{"brand": s.brand, "status": s.status} for s in c.db.query(Sponsor)],
            "offers": [{"id": p.id, "title": p.title, "status": p.status, "numbers": p.evidence} for p in c.db.query(Proposal).filter_by(kind="collab")]}


@tool("partnerships {} - companies found for product partnerships, their scores, letters waiting for him, answers")
def partnerships(c: Ctx):
    from ..partners import engine
    return _public(engine.overview(c.db))


@tool("write_to_company {name:str} - prepare a partnership letter to one found company; he approves it before it is sent")
def write_to_company(c: Ctx, name: str):
    from ..partners import engine
    engine.prepare(c.db)
    x = engine.find(c.db, name)
    if x is None:
        return {"error": "this company is not in the list; he can add it with its website on the Partners page"}
    if x.stage not in ("found", "later"):
        return {"error": f"stage is '{x.stage}'"}
    lt = engine.write_first(c.db, x)
    return {"ready": True, "subject": lt.subject, "note": "waits on the Partners page"} if lt else {"error": "there is a letter already"}


@tool("search_memory {query:str} - what the company knows about him")
def search_memory(c: Ctx, query: str = ""):
    return [{"id": m.id, "topic": m.topic, "text": m.statement, "from": m.source} for m in memory.recall(c.db, query, 25)]


@tool("search_knowledge {query:str} - search by meaning in all earlier conversations, decisions, proposals and Reels")
def search_knowledge(c: Ctx, query: str = ""):
    from . import knowledge
    return _public([{"what": h["kind"], "text": h["text"][:300]} for h in knowledge.search(c.db, query, 8)])


# --------------------------------------------------------------------------- making (inside the app only)
def _job(c: Ctx, kind: str, payload: dict, title: str) -> dict:
    from ..jobs.core import enqueue
    from ..agents import KIND_TO_AGENT
    j = enqueue(c.db, kind, payload, priority=6, dedupe_key=f"office:{kind}:{json.dumps(payload, sort_keys=True)}"[:200], trigger="owner" if c.owner_spoke else "event")
    if j is None:
        return {"already_running": True, "kind": kind}
    c.jobs.append({"job_id": j.id, "kind": kind, "agent": KIND_TO_AGENT[kind], "title": title, "status": "queued", "result": None})
    return {"started": True, "job": j.id, "employee": KIND_TO_AGENT[kind], "note": "runs in the background; the result comes back here by itself"}


@tool("make_edit {id:int, for:'instagram'|'youtube'} - a new edit of one Reel; it lands in his approvals when it passes the checks")
def make_edit(c: Ctx, id: int, **kw):  # noqa: A002
    m = c.db.get(Media, int(id))
    if m is None or m.media_type != "VIDEO" or m.is_story:
        return {"error": "no such Reel"}
    line = (m.caption or "").split("\n")[0][:50]
    if kw.get("for") == "youtube":
        return _job(c, "studio_rescue", {"media_id": m.id, "asked_by": c.agent}, f"مونتاج يوتيوب: {line}")
    if not c.owner_spoke:                                         # 24 Dec 2026: what he already posted is not offered again, unless he asks for it himself
        return {"error": "the owner does not want Reels he already posted offered again on Instagram"}
    return _job(c, "studio_daily", {"media_id": m.id, "asked_by": c.agent}, f"مونتاج انستا: {line}")


@tool("make_compilation {series:'engine_sound'|'launches'|'flames'|'car', car:str} - a Short from the best moments of several Reels")
def make_compilation(c: Ctx, series: str, car: str | None = None):
    if car and series != "car":
        return {"error": f"for one car use series 'car'; or find_reels '{car}' and make_edit with the best one"}
    if series not in ("engine_sound", "launches", "flames", "car") or (series == "car" and not car):
        return {"error": "unknown series"}
    return _job(c, "studio_recut", {"series": series, "car": car if series == "car" else None}, f"تجميعة: {car or series}")


@tool("run_job {kind:str} - put an employee to work now; kinds: " + ", ".join(SAFE_JOBS))
def run_job(c: Ctx, kind: str):
    if kind not in SAFE_JOBS:
        return {"error": f"not allowed; use one of {sorted(SAFE_JOBS)}"}
    return _job(c, kind, {}, SAFE_JOBS[kind])


@tool("remember {topic:" + "|".join(memory.TOPICS) + ", text:str} - keep one lasting fact about him or his work, in Arabic")
def remember(c: Ctx, topic: str, text: str):
    m = memory.remember(c.db, topic, text, source="chat" if c.owner_spoke else "review")
    c.saved += bool(m)
    return {"saved": bool(m), "id": m.id if m else None}


@tool("tell_team {to:str, text:str} - one proven finding for a colleague ('all' or an employee), in Arabic, with its number")
def tell_team(c: Ctx, text: str, to: str = "all"):
    from . import results
    m = results.tell(c.db, c.agent, to, text)
    c.saved += bool(m)
    return {"told": bool(m)}


@tool("forget {id:int} - drop one memory line; only when he asks")
def forget(c: Ctx, id: int):  # noqa: A002
    m = c.db.get(Memory, int(id))
    if m is None or not c.owner_spoke:
        return {"error": "not possible"}
    m.active, m.updated_at = False, utcnow()
    return {"forgotten": m.statement}


@tool("propose {kind:idea|collab|setting|hire|rule, title:str, text:str, payload:object} - put a finished decision in his inbox. "
      "setting payload {action}: a switch name; hire payload {mission, tools:[..], every_hours, goal:{metric:approved|edits_ready|lessons|youtube_ratio, target:number per 30 days}}; collab text is the ready message")
def propose(c: Ctx, kind: str, title: str, text: str, payload: dict | None = None):
    from . import research
    if c.agent != "owner" and re.search(r"\bID\b|\(\s*\d{2,4}\s*\)", f"{title} {text}"):
        return {"error": "no internal ids: name the Reel by its caption and link"}
    known = re.sub(r"[,٬]", "", " ".join(c.seen))
    made_up = [n for n in re.findall(r"\d[\d,.]*\d|\d", re.sub(r"https?://\S+", "", text)) if len(re.sub(r"\D", "", n)) >= 3 and re.sub(r"[,.]", "", n) not in known.replace(".", "")]
    if made_up:
        return {"error": f"these numbers came from no tool in this round: {made_up[:4]}. Look them up or leave them out"}
    if kind == "idea" and len(text) < 60:
        return {"error": "too thin: say what to film or do, and which number proves it is worth it"}
    payload = payload if isinstance(payload, dict) else {}
    if kind not in KINDS:
        return {"error": f"kind must be one of {KINDS}"}
    if kind == "setting":
        from ..intel.chat import ACTIONS
        if payload.get("action") not in ACTIONS:
            return {"error": f"action must be one of {sorted(ACTIONS)}"}
    if kind == "hire":
        bad = check_hire(payload)
        if bad:
            return {"error": bad}
    key = f"ai:{kind}:{memory._norm(title)}"[:200]
    p = research.propose(c.db, kind, c.agent, title, text, key=key, payload=payload)
    if p is None:
        return {"error": "the same proposal already exists or was decided before"}
    c.made.append(p.id)
    return {"id": p.id, "note": "reviewed first, then it appears in his approvals"}


@tool("plan {title:str, date:'YYYY-MM-DD', notes:str} - write a shoot or a task in his calendar")
def plan(c: Ctx, title: str, date: str, notes: str = ""):
    from datetime import datetime
    d = datetime.strptime(date, "%Y-%m-%d")
    it = CalendarItem(title=title[:300], kind="shoot", stage="TO SHOOT", date=d, notes=notes[:2000], created_by="ai")
    c.db.add(it)
    c.db.flush()
    return {"calendar_id": it.id}


READING = ("numbers", "find_reels", "reel", "why_reels_win", "market", "comments", "team", "problems", "inbox", "costs", "business", "partnerships", "search_memory", "search_knowledge")
STAFF_TOOLS = READING + ("tell_team", "propose", "remember", "make_edit", "make_compilation", "run_job")
MAX_STAFF = 6


def check_hire(p: dict) -> str | None:
    if len(str(p.get("mission") or "")) < 30:
        return "say the mission in at least one full sentence"
    ts = p.get("tools")
    if not isinstance(ts, list) or not ts or any(t not in STAFF_TOOLS for t in ts):
        return f"tools must be a list from {STAFF_TOOLS}"
    from .results import METRICS
    g = p.get("goal") or {}
    if g.get("metric") not in METRICS or not isinstance(g.get("target"), (int, float)) or not 0 < g["target"] <= 100:
        return f"goal must be {{metric, target}} with metric from {tuple(METRICS)}"
    if not 6 <= int(p.get("every_hours") or 0) <= 168:
        return "every_hours must be 6 to 168"
    return None


def hire(db: Session, title: str, mission: str, tools: list[str], every_hours: int, why: str, goal: dict | None = None) -> Employee | None:
    if db.query(Employee.id).filter(Employee.status == "active").count() >= MAX_STAFF:
        return None
    e = db.query(Employee).filter_by(title=title[:80]).first()
    if e is not None and e.status == "active":
        return None
    e = e or Employee(title=title[:80])
    e.mission, e.tools, e.every_hours, e.why, e.status, e.next_run_at = mission[:1500], list(tools), int(every_hours), why[:500], "active", utcnow()
    e.runs = e.useful = 0
    e.goal, e.created_at = goal, utcnow()
    db.add(e)
    db.flush()
    return e


def run(c: Ctx, name: str, args: str | dict, allowed: tuple[str, ...] | None = None):
    """One call. A wrong call comes back as an answer the model can correct, never as a crash."""
    if name not in TOOLS or (allowed is not None and name not in allowed):
        return {"error": f"no tool '{name}'"}
    try:
        a = args if isinstance(args, dict) else json.loads(args or "{}")
        if not isinstance(a, dict):
            raise ValueError("args must be an object")
        sig = f"{name}:{json.dumps(a, sort_keys=True, ensure_ascii=False)}"
        if sig in c.called:
            return {"error": "you already did exactly this; use its result above, do the next thing or finish"}
        with c.db.begin_nested():
            out = TOOLS[name][1](c, **a)
        if not (isinstance(out, dict) and out.get("error")):
            c.called.add(sig)
        c.seen.append(out if isinstance(out, str) else json.dumps(out, ensure_ascii=False, default=str))
        return out
    except (TypeError, ValueError, KeyError) as e:
        return {"error": f"{type(e).__name__}: {str(e)[:200]}"}
