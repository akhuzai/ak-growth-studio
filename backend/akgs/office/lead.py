"""The company starts its own day. Every two hours, night included, code looks for what the account needs and puts the right employee on it; the
local AI then looks for one thing nobody has seen. All of it only prepares: he finds finished work and decides."""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from .. import activity, settings
from ..ai import router as ai
from ..intel import perf
from ..models import Comment, Job, PublishItem, utcnow
from . import brain, memory, results, tools
from .models import Outcome, Proposal, Report, ensure

K_AI = "office.lead_ai_at"


def _tried(db: Session, kind: str, hours: float) -> bool:
    """Started a short while ago: do not ask for the same work again and again."""
    return db.query(Job.id).filter(Job.kind == kind, Job.created_at > utcnow() - timedelta(hours=hours)).first() is not None


def needs(db: Session) -> list[dict]:
    """[{key, why, tool, args}] - every need has a number behind it."""
    from ..crosspost import youtube
    from ..studio import daily, factory
    now, out = utcnow(), []
    w, line = len(daily.waiting()), db.query(PublishItem).filter(PublishItem.status == "pending", PublishItem.scheduled_for > now).count()
    if w < daily.KEEP and not _tried(db, "studio_daily", 6):
        out.append({"key": "daily", "why": f"جاهز {w} ريلز بس من أصل {daily.KEEP} للأسبوع", "tool": "run_job", "args": {"kind": "studio_daily"}})
    y = len(factory.waiting())
    if youtube.connected(db) and y < 3 and not _tried(db, "studio_rescue", 8):
        out.append({"key": "youtube", "why": f"ينتظرك {y} فيديو يوتيوب بس", "tool": "run_job", "args": {"kind": "studio_rescue"}})
    for m in sorted((m for m in perf.reels(db) if m.timestamp), key=lambda m: m.timestamp)[-6:]:
        if now - timedelta(hours=96) < m.timestamp < now - timedelta(hours=20):
            o = db.query(Outcome).filter_by(ref=f"instagram:{m.id}").first()
            if o and o.ratio >= 1.8:
                out.append({"key": f"hot:{m.id}", "why": f"\"{o.title[:40]}\" ماشي {o.ratio} مرة المعتاد، نستغل موجته", "tool": "make_edit", "args": {"id": m.id, "for": "youtube"}, "once": True})
    day = db.query(Comment).filter(Comment.received_at > now - timedelta(days=1), Comment.origin == "live").count()
    week = db.query(Comment).filter(Comment.received_at > now - timedelta(days=8), Comment.received_at <= now - timedelta(days=1), Comment.origin == "live").count() / 7
    if day > 50 and day > 2.5 * max(1, week) and not _tried(db, "audience_requests", 12):
        out.append({"key": "comments", "why": f"{day} كومنت في يوم، والمعتاد {week:.0f}: نشوف شنو يطلبون", "tool": "run_job", "args": {"kind": "audience_requests"}})
    if db.query(Proposal).filter(Proposal.kind == "idea", Proposal.status.in_(("new", "pending"))).count() < 3 and not _tried(db, "office_ideas", 10):
        out.append({"key": "ideas", "why": "أفكار التصوير الجاهزة أقل من 3", "tool": "run_job", "args": {"kind": "office_ideas"}})
    if not line and w and settings.get(db, "office.nag_day") != (now + timedelta(hours=3)).date().isoformat() and (now + timedelta(hours=3)).hour >= 10:
        settings.set_(db, "office.nag_day", (now + timedelta(hours=3)).date().isoformat())
        activity.notify(db, "no_reel", "ما في ريل موافق عليه للانستا", f"{w} جاهزين، وافق على واحد وينزل بوقته", level="action", dedupe_key=f"no_reel:{now.date()}")
    return out


def round_(db: Session) -> dict:
    ensure(db)
    done = dict(settings.get(db, "office.lead_once") or {})
    c, acts = tools.Ctx(db, "central_ai"), []
    for n in needs(db):
        if n.get("once") and n["key"] in done:
            continue
        r = tools.run(c, n["tool"], n["args"])
        ok = isinstance(r, dict) and r.get("started")
        if n.get("once") and ok:
            done[n["key"]] = utcnow().isoformat()
        if ok:
            acts.append({"do": "started", "who": r["employee"], "why": n["why"]})
    settings.set_(db, "office.lead_once", dict(list(done.items())[-200:]))
    out = {"started": len(acts), "cost": 0.0}
    last = settings.get(db, K_AI) or ""
    if ai.available(db, "strategy") and last < (utcnow() - timedelta(hours=5)).isoformat():
        try:
            team = results.heard(db, "central_ai", 10)
            r = brain.think(db, "Nobody asked you anything: this is your own round. Look at the real data with two or three tools and find ONE thing that helps Ali and that nobody has prepared yet: "
                            "a falling or rising number and its cause, an old strong Reel worth a new edit, an audience wish, a post that exploded elsewhere and fits his footage. Then finish it: start an edit, or put one "
                            "proposal in his inbox with the numbers in the text. An edit you started needs no proposal of its own: it reaches his approvals when it is ready. Never mix two Reels up: the car and the numbers must belong to the same Reel. If nothing is worth his time, do nothing. "
                            f"Already started today: {json.dumps([a['why'] for a in acts], ensure_ascii=False)}. What colleagues found: {json.dumps(team, ensure_ascii=False)}. "
                            "Final `say`: one short Bahraini Arabic sentence about what you found and what you prepared.",
                            agent="central_ai", purpose="strategy", allowed=tools.READING + ("propose", "make_edit", "make_compilation", "tell_team"), steps=5, max_tokens=1000)
            x = r["ctx"]
            settings.set_(db, K_AI, utcnow().isoformat())
            out.update(proposals=len(x.made), jobs=len(x.jobs), found=1 if x.made or x.jobs else 0, cost=r["cost"])
            if x.made or x.jobs:
                acts.append({"do": "found", "who": "central_ai", "why": r["say"][:300]})
        except ai.AIUnavailable as e:
            out["thinking"] = str(e)[:150]
    if acts:
        db.add(Report(kind="lead", text=f"{len(acts)} شغلة بديناها بروحنا", data={"actions": acts}))
        activity.log(db, "central_ai", "Started work by itself", "ok", result="; ".join(a["why"] for a in acts)[:400])
    return out


# --------------------------------------------------------------------------- what works for real, and what is still a trial
def _runs(db: Session, *kinds: str):
    js = db.query(Job).filter(Job.kind.in_(kinds), Job.finished_at.isnot(None)).order_by(Job.id.desc()).limit(40).all()
    return [j for j in js if j.status in ("done", "failed")]


def proof(db: Session) -> list[dict]:
    """Each ability with its last real success on this computer. No success in real use = still a trial, whatever the tests say."""
    from ..ai import local
    from ..models import ChatMessage, CommentAction, ModelUsage
    from .director import output
    from .models import Decision, Memory

    def jobs(*kinds):
        js = _runs(db, *kinds)
        good = next((j for j in js if j.status == "done" and output(j.result)), None)
        bad = len(js) >= 3 and all(j.status == "failed" for j in js[:3])
        return good.finished_at if good else None, bad

    def row(q):
        x = q.first()
        return (x[0] if x else None), False
    L = ModelUsage
    items = [
        ("المونتاج اليومي للانستا", *jobs("studio_daily")), ("مونتاج يوتيوب", *jobs("studio_rescue", "studio_recut", "studio_queue")),
        ("نشر اللي توافق عليه على الانستا", *row(db.query(PublishItem.scheduled_for).filter(PublishItem.status == "published").order_by(PublishItem.id.desc()))),
        ("رد الكومنتات", *row(db.query(CommentAction.executed_at).filter(CommentAction.action == "reply", CommentAction.status == "done").order_by(CommentAction.id.desc()))),
        ("تحليل أسباب النجاح", *jobs("office_library")), ("تقييم كل فيديو بعد نزوله", *row(db.query(Outcome.at).order_by(Outcome.at.desc()))),
        ("تجارب التريل", *jobs("studio_trials")), ("عناوين يوتيوب بلغات ثانية", *jobs("youtube_languages")), ("متابعة السوق والمنافسين", *jobs("office_market")), ("الشغل من غير ما تطلب", *row(db.query(Report.at).filter(Report.kind == "lead").order_by(Report.id.desc()))),
        ("التعلم من قراراتك", *row(db.query(Decision.at).order_by(Decision.id.desc()))), ("التعلم من كلامك", *row(db.query(Memory.updated_at).filter(Memory.source == "chat").order_by(Memory.updated_at.desc()))),
        ("الذكاء المحلي", *row(db.query(L.ts).filter(L.provider == "ollama", L.ok.is_(True)).order_by(L.id.desc()))),
        ("المساعد يجاوبك ويستخدم الأدوات", next((m.ts for m in db.query(ChatMessage).filter_by(role="assistant").order_by(ChatMessage.id.desc()).limit(50) if (m.grounding or {}).get("calls")), None), False),
        ("البحث في الذاكرة بالمعنى", *jobs("office_index")), ("تقرير آخر اليوم", *row(db.query(Report.at).filter(Report.kind == "day").order_by(Report.id.desc()))),
    ]
    st = settings.get(db, local.K_STATE) or {}
    return [{"name": n, "state": "broken" if bad else "works" if at else "trial", "last": at.isoformat() + "Z" if at else None,
             "note": st.get("error") if n == "الذكاء المحلي" and not at else None} for n, at, bad in items]


def center(db: Session) -> dict:
    """Everything the first page shows: what needs him, what was done since he last looked, what is next, what changed."""
    from ..ai import local
    from . import inbox
    ensure(db)
    now = utcnow()
    seen = settings.get(db, "office.seen_at") or (now - timedelta(hours=12)).isoformat()
    box = inbox.view(db)
    acts = [{"at": r.at.isoformat() + "Z", **a} for r in db.query(Report).filter(Report.kind.in_(("lead", "round")), Report.at >= max(datetime.fromisoformat(seen.rstrip("Z")), now - timedelta(days=3))).order_by(Report.id.desc()).limit(80)
            for a in (r.data or {}).get("actions", [])]
    from .models import Memory
    learned = [{"text": m.statement, "source": m.source} for m in db.query(Memory).filter(Memory.active.is_(True), Memory.updated_at >= now - timedelta(days=3), Memory.source != "owner").order_by(Memory.updated_at.desc()).limit(6)]
    up = [{"title": (p.caption or "").split("\n")[0], "at": p.scheduled_for.isoformat() + "Z", "where": "instagram"} for p in
          db.query(PublishItem).filter(PublishItem.status == "pending", PublishItem.scheduled_for > now - timedelta(hours=1)).order_by(PublishItem.scheduled_for).limit(6)]
    st = settings.get(db, results.K_STRATEGY) or {}
    day = db.query(Report).filter_by(kind="day").order_by(Report.id.desc()).first()
    return {"since": seen if seen.endswith("Z") else seen + "Z", "waiting": box["counts"], "first": [i for i in box["items"] if i["kind"] != "link"][:4], "did": acts[:12], "learned": learned, "next": up,
            "results": [{"title": o.title, "ratio": o.ratio, "url": o.url, "causes": o.causes, "where": o.ref.split(":")[0], "views": o.views, "age_h": o.age_h}
                        for o in db.query(Outcome).order_by(Outcome.posted_at.desc()).limit(6)],
            "strategy": {"version": st.get("version", 0), "last": (st.get("history") or [None])[0]}, "report": {"at": day.at.isoformat() + "Z", "text": day.text} if day else None,
            "ai": {"model": settings.get(db, local.K_MODEL), "now": dict(local._busy) or None, "spent_today": ai.budget_status(db)["spent_today"]},
            "numbers": tools.numbers(tools.Ctx(db, "central_ai"), 7), "rules": len(memory.recall(db, "", 400))}
