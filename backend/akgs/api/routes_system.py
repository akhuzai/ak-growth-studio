"""System, strategy and settings endpoints."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from .. import __version__, activity, backup, hotpatch, network, policy, settings
from ..agents import AGENTS
from ..ai import router as ai
from ..ai.providers import PRICING, PROVIDERS
from ..comments import engine as cengine
from ..config import get_config
from ..db import SessionLocal
from ..models import utcnow
from ..ig import account as igacct
from ..ig import webhooks
from ..ig.graph import usage_state
from ..intel import chat as ichat
from ..intel import external, plan
from ..jobs.core import cancel as cancel_job
from ..jobs.core import enqueue
from ..media.probe import tools_available
from ..models import (ActivityLog, Capability, Competitor, DailyBrief, EventItem, Experiment, Idea, Job, Media, ModelUsage, Notification,
                      PublishItem, Schedule, SecurityEvent, Sponsor, StrategyVersion, TrendItem, utcnow)
from ..security.core import audit, secret_store
from .deps import Auth, client_ip, get_db, iso, page_params, row

router = APIRouter(prefix="/api", dependencies=[Auth])
public = APIRouter(prefix="/api")


# --------------------------------------------------------------------------- settings + autonomy
SECRET_LIKE = ("secret", "token", "key", "password")


@router.get("/settings")
def get_settings(db: Session = Depends(get_db)):
    s = settings.all_settings(db)
    return {k: v for k, v in s.items() if not k.startswith(("intel.", "oauth.", "relay.cursor", "metrics.unsupported", "health."))
            and not any(x in k.split(".")[-1] for x in SECRET_LIKE)}


@router.patch("/settings")
def patch_settings(body: dict, request: Request, db: Session = Depends(get_db)):
    for k, v in body.items():
        try:
            policy.validate_setting_write(k, v)
        except policy.ProhibitedAction as e:
            audit(db, "prohibited_setting_attempt", client_ip(request), "critical", key=k)
            db.commit()
            raise HTTPException(403, str(e))
        except policy.PolicyViolation as e:
            raise HTTPException(400, str(e))
        settings.set_(db, k, v)
    audit(db, "settings_changed", client_ip(request), keys=list(body.keys()))
    return {"ok": True}


@router.get("/policy")
def policy_matrix(db: Session = Depends(get_db)):
    return {"matrix": policy.matrix(db), "forbidden_scopes": sorted(policy.FORBIDDEN_SCOPES),
            "forbidden_webhook_fields": sorted(policy.FORBIDDEN_WEBHOOK_FIELDS),
            "dm_access": "permanently excluded - no code path, permission, setting or agent can enable it"}


class ToggleIn(BaseModel):
    enabled: bool


@router.post("/autopilot")
def autopilot(body: ToggleIn, request: Request, db: Session = Depends(get_db)):
    if body.enabled:
        if not settings.get(db, "setup.prohibited_actions_confirmed"):
            raise HTTPException(400, "Confirm the prohibited actions in Setup first")
        settings.set_(db, "autopilot.enabled", True)
        activity.log(db, "security_policy", "AUTOPILOT ON", "ok")
        n = 0
    else:
        n = cengine.emergency_stop(db)
    audit(db, "autopilot_toggled", client_ip(request), enabled=body.enabled)
    return {"enabled": body.enabled, "cancelled": n}


@router.post("/emergency-stop")
def emergency(request: Request, db: Session = Depends(get_db)):
    n = cengine.emergency_stop(db)
    audit(db, "emergency_stop", client_ip(request), "warning", cancelled=n)
    return {"cancelled": n}


# --------------------------------------------------------------------------- AI
@router.get("/ai/providers")
def providers(db: Session = Depends(get_db)):
    cfg = settings.get(db, "ai.providers") or {}
    return {"providers": [{"name": n, "enabled": bool((cfg.get(n) or {}).get("enabled")), "has_key": secret_store.has(db, f"ai:{n}"),
                           "options": {k: v for k, v in (cfg.get(n) or {}).items() if k != "enabled"},
                           "local": n == "ollama"} for n in PROVIDERS],
            "routing": settings.get(db, "ai.routing"), "pricing": {k: list(v) for k, v in PRICING.items()},
            "allow_cloud_media": settings.get(db, "ai.allow_cloud_media"), "allow_cloud_text": settings.get(db, "ai.allow_cloud_text"),
            "note": "API keys are stored encrypted on this computer and never sent to the browser. "
                    "Consumer chat subscriptions do not include API credits."}


class ProviderIn(BaseModel):
    enabled: bool
    api_key: str | None = Field(default=None, max_length=400)
    base_url: str | None = Field(default=None, max_length=300)


@router.put("/ai/providers/{name}")
def set_provider(name: str, body: ProviderIn, request: Request, db: Session = Depends(get_db)):
    if name not in PROVIDERS:
        raise HTTPException(404)
    cfg = dict(settings.get(db, "ai.providers") or {})
    entry = dict(cfg.get(name) or {})
    if body.enabled and not entry.get("enabled"):
        # enabling a new provider = sending private data to a new provider -> this explicit owner action is the approval
        audit(db, "ai_provider_enabled", client_ip(request), "warning", provider=name)
    entry["enabled"] = body.enabled
    if body.base_url is not None:
        entry["base_url"] = body.base_url
    cfg[name] = entry
    settings.set_(db, "ai.providers", cfg)
    if body.api_key:
        secret_store.put(db, f"ai:{name}", body.api_key.strip())
    return {"ok": True}


@router.post("/ai/test/{purpose}")
def test_ai(purpose: str, db: Session = Depends(get_db)):
    try:
        res = ai.call(db, agent="chief_of_staff", purpose=purpose, max_tokens=60, cache=False,
                      system="Health check.", user="Reply with ok=true.",
                      schema={"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"], "additionalProperties": False})
        return {"ok": True, "provider": res.provider, "model": res.model, "tokens": res.input_tokens + res.output_tokens}
    except ai.AIUnavailable as e:
        return {"ok": False, "error": str(e)}


@router.get("/ai/costs")
def costs(db: Session = Depends(get_db)):
    since = utcnow() - timedelta(days=30)
    by_model = db.query(ModelUsage.provider, ModelUsage.model, func.count(), func.sum(ModelUsage.input_tokens),
                        func.sum(ModelUsage.output_tokens), func.sum(ModelUsage.cost_usd), func.sum(case((ModelUsage.cached.is_(True), 1), else_=0))) \
        .filter(ModelUsage.ts >= since).group_by(ModelUsage.provider, ModelUsage.model).all()
    by_agent = db.query(ModelUsage.agent, func.count(), func.sum(ModelUsage.cost_usd)).filter(ModelUsage.ts >= since).group_by(ModelUsage.agent).all()
    by_day = db.query(func.date(ModelUsage.ts), func.sum(ModelUsage.cost_usd)).filter(ModelUsage.ts >= since).group_by(func.date(ModelUsage.ts)).all()
    return {"budget": ai.budget_status(db),
            "by_model": [{"provider": p, "model": m, "calls": c, "input_tokens": i or 0, "output_tokens": o or 0,
                          "cost_usd": round(cst or 0, 4), "cache_hits": ch or 0} for p, m, c, i, o, cst, ch in by_model],
            "by_agent": [{"agent": a, "calls": c, "cost_usd": round(cst or 0, 4)} for a, c, cst in by_agent],
            "by_day": [{"day": d, "cost_usd": round(c or 0, 4)} for d, c in by_day],
            "errors": db.query(ModelUsage).filter(ModelUsage.ok.is_(False), ModelUsage.ts >= since).count()}


# --------------------------------------------------------------------------- overview
@router.get("/today")
def today(db: Session = Depends(get_db)):
    key = plan.bahrain_today().strftime("%Y-%m-%d")
    b = db.query(DailyBrief).filter_by(day=key).first()
    if not b or (utcnow() - b.created_at) > timedelta(minutes=5):
        plan.daily_brief(db)
        db.flush()
        b = db.query(DailyBrief).filter_by(day=key).first()
    return {**b.content, "generated_at": iso(b.created_at), "generator": b.generator,
            "autopilot": settings.get(db, "autopilot.enabled"), "autonomous_comments": settings.get(db, "comments.autonomous")}


@router.get("/doctor")
def video_doctor(db: Session = Depends(get_db)):
    from ..intel import doctor
    r = doctor.review_all(db)
    for x in r["items"]:
        x["timestamp"] = iso(x["timestamp"])
    pt = settings.get(db, "intel.posting_times") or {}
    r["times_by_category"] = pt.get("by_category") or []
    return r


@router.get("/doctor/week")
def video_doctor_week(db: Session = Depends(get_db)):
    return settings.get(db, "intel.doctor_week") or {}


@router.post("/doctor/{media_id}/explain")
def video_doctor_explain(media_id: int, db: Session = Depends(get_db)):
    from ..ai.router import AIUnavailable
    from ..intel import doctor
    try:
        r = doctor.explain_with_ai(db, media_id)
    except AIUnavailable as e:
        raise HTTPException(409, f"AI not available: {e}") from e
    if r.get("timestamp"):
        r["timestamp"] = iso(r["timestamp"])
    return r


_TAGGED_CACHE: dict = {"at": 0.0, "data": None}
_TAGGED_TTL_S = 600


@router.get("/tagged")
def tagged_posts(db: Session = Depends(get_db)):
    """Public posts by other accounts that tagged the owner (official /tags edge, Facebook Login only).
    Read-only: the app never comments or likes on other people's posts."""
    from ..ig.account import active_account, client_for
    from ..ig.graph import GraphError
    acct = active_account(db)
    if not acct:
        return {"items": [], "note": "Not connected"}
    if acct.login_type != "facebook":
        return {"items": [], "note": "Instagram only lists posts that tag you for Facebook Login connections."}
    import time as _t
    # Instagram's /tags edge can take 20+ s, and the page asked for it on every open. Cache for 10 minutes.
    if _TAGGED_CACHE["data"] is not None and _t.time() - _TAGGED_CACHE["at"] < _TAGGED_TTL_S:
        return _TAGGED_CACHE["data"]
    try:
        rows = []
        for page, _ in client_for(db, acct).paginate(f"{acct.ig_user_id}/tags", limit_pages=2,
                                                     fields="id,caption,media_type,media_product_type,permalink,timestamp,username,like_count,comments_count"):
            rows.extend(page)
    except GraphError as e:
        if _TAGGED_CACHE["data"] is not None:
            return _TAGGED_CACHE["data"]  # keep showing the last good list
        return {"items": [], "note": f"Instagram did not return tagged posts: {str(e)[:200]}"}
    result = {"items": [{"id": r.get("id"), "username": r.get("username"), "caption": (r.get("caption") or "")[:200],
                       "type": r.get("media_product_type") or r.get("media_type"), "permalink": r.get("permalink"),
                       "timestamp": r.get("timestamp"), "likes": r.get("like_count"), "comments": r.get("comments_count")}
                      for r in rows], "note": None}
    _TAGGED_CACHE.update(at=_t.time(), data=result)
    return result


@router.get("/viral")
def viral(db: Session = Depends(get_db)):
    items = []
    for m in db.query(Media).filter(Media.is_story.is_(False)).order_by(Media.timestamp.desc()).limit(300):
        mom = m.momentum or {}
        if mom.get("stage"):
            items.append({"id": m.id, "caption": (m.caption or "")[:100], "permalink": m.permalink, "timestamp": iso(m.timestamp),
                          "thumb": f"/api/files/media/{m.id}" if m.thumb_path else m.thumbnail_url, **mom})
    ideas = [row(i, ["id", "title", "description", "source", "status", "related_media_id", "related_asset_ids", "created_at"])
             for i in db.query(Idea).filter(Idea.source.in_(("viral", "second_wave"))).order_by(Idea.id.desc()).limit(30)]
    return {"items": items, "ideas": ideas,
            "method": "Robust z-score of views vs your own posts at the same age (min 5 comparable posts); velocity from consecutive snapshots. No virality guarantees."}


# --------------------------------------------------------------------------- strategy
class ChatIn(BaseModel):
    q: str = Field(min_length=1, max_length=1500)


@router.post("/chat")
def chat(body: ChatIn, db: Session = Depends(get_db)):
    return ichat.ask(db, body.q)


class ChatActionIn(BaseModel):
    action: str = Field(min_length=1, max_length=40)


@router.post("/chat/action")
def chat_action(body: ChatActionIn, request: Request, db: Session = Depends(get_db)):
    """The owner pressed a button the assistant suggested."""
    if body.action not in ichat.ACTIONS:
        raise HTTPException(400, "Unknown action")
    try:
        label = ichat.apply_action(db, body.action, who="owner (chat button)")
    except (policy.PolicyViolation, policy.ProhibitedAction) as e:
        raise HTTPException(400, str(e))
    audit(db, "chat_action", client_ip(request), action=body.action)
    return {"ok": True, "done": label}


@router.get("/chat")
def chat_history(db: Session = Depends(get_db)):
    from ..models import ChatMessage
    return [row(m, ["id", "ts", "role", "text", "grounding"]) for m in db.query(ChatMessage).order_by(ChatMessage.id.desc()).limit(60)][::-1]


@router.get("/strategy")
def strategy(db: Session = Depends(get_db)):
    return [row(v, ["id", "version", "created_at", "content", "reason", "evidence", "confidence", "expected_outcome",
                    "evaluate_on", "status", "author"]) for v in db.query(StrategyVersion).order_by(StrategyVersion.version.desc()).limit(20)]


@router.post("/strategy/{version}/approve")
def approve_strategy(version: int, db: Session = Depends(get_db)):
    v = db.query(StrategyVersion).filter_by(version=version).first()
    if not v:
        raise HTTPException(404)
    for o in db.query(StrategyVersion).filter_by(status="approved"):
        o.status = "superseded"
    v.status = "approved"
    return {"ok": True}


@router.post("/strategy/review")
def strategy_review(db: Session = Depends(get_db)):
    return plan.strategy_review(db)


@router.get("/ideas")
def ideas(db: Session = Depends(get_db)):
    return [row(i, ["id", "title", "description", "source", "evidence", "status", "related_media_id", "related_asset_ids", "created_at"])
            for i in db.query(Idea).order_by(Idea.id.desc()).limit(200)]


class IdeaStatusIn(BaseModel):
    status: str = Field(pattern=r"^(new|planned|used|dismissed)$")


@router.post("/ideas/{idea_id}")
def idea_status(idea_id: int, body: IdeaStatusIn, db: Session = Depends(get_db)):
    i = db.get(Idea, idea_id)
    if i:
        i.status = body.status
    return {"ok": True}


@router.get("/trends")
def trends(db: Session = Depends(get_db)):
    return {"sources": settings.get(db, "trends.sources"), "items": [row(t, ["id", "source", "kind", "title", "url", "published_at",
                                                                             "observed_at", "summary", "data"])
                                                                     for t in db.query(TrendItem).order_by(TrendItem.observed_at.desc()).limit(200)],
            "audio_capability": (db.get(Capability, "audio_api").status if db.get(Capability, "audio_api") else "not_connected")}


@router.post("/trends/refresh")
def trends_refresh(db: Session = Depends(get_db)):
    return {"trends": external.trends_refresh(db), "events": external.events_refresh(db)}


class CompIn(BaseModel):
    username: str = Field(pattern=r"^[A-Za-z0-9._]{1,30}$")


@router.get("/competitors")
def competitors(db: Session = Depends(get_db)):
    return [row(c, ["id", "username", "added_by", "last_checked", "data", "status"]) for c in db.query(Competitor)]


@router.post("/competitors")
def add_comp(body: CompIn, db: Session = Depends(get_db)):
    if not db.query(Competitor).filter_by(username=body.username.lower()).first():
        db.add(Competitor(username=body.username.lower()))
    enqueue(db, "competitors_refresh", {}, priority=4, dedupe_key="sched:competitors_refresh", trigger="owner")
    return {"ok": True}


@router.delete("/competitors/{cid}")
def del_comp(cid: int, db: Session = Depends(get_db)):
    c = db.get(Competitor, cid)
    if c:
        db.delete(c)
    return {"ok": True}


class ExpIn(BaseModel):
    title: str = Field(max_length=300)
    hypothesis: str = Field(max_length=2000)
    variable: str = Field(max_length=60)
    target_metric: str = Field(default="views", max_length=60)
    design: str = Field(default="observational", pattern=r"^(controlled|observational)$")
    window_days: int = Field(default=7, ge=1, le=90)
    media_ids: list[int] = []
    status: str | None = Field(default=None, pattern=r"^(proposed|running|completed|abandoned)$")


@router.get("/experiments")
def experiments(db: Session = Depends(get_db)):
    return [row(e, ["id", "title", "hypothesis", "variable", "target_metric", "design", "baseline", "conditions", "window_days",
                    "status", "media_ids", "results", "limitations", "conclusion", "created_at", "started_at", "completed_at"])
            for e in db.query(Experiment).order_by(Experiment.id.desc())]


@router.post("/experiments")
def add_exp(body: ExpIn, db: Session = Depends(get_db)):
    from statistics import median
    from ..intel import perf
    vals = [v for v in (perf.performance_index(db, m)[0] for m in db.query(Media).order_by(Media.timestamp.desc()).limit(20)) if v]
    e = Experiment(title=body.title, hypothesis=body.hypothesis, variable=body.variable, target_metric=body.target_metric,
                   design=body.design, window_days=body.window_days, media_ids=body.media_ids,
                   baseline={"median": median(vals) if vals else None, "n": len(vals)})
    db.add(e)
    db.flush()
    return {"id": e.id}


@router.patch("/experiments/{eid}")
def edit_exp(eid: int, body: ExpIn, db: Session = Depends(get_db)):
    e = db.get(Experiment, eid)
    if not e:
        raise HTTPException(404)
    e.media_ids = body.media_ids
    if body.status:
        if body.status == "running" and not e.started_at:
            e.started_at = utcnow()
        e.status = body.status
    return {"ok": True}


@router.get("/events")
def events(db: Session = Depends(get_db)):
    return {"sources": settings.get(db, "events.sources"),
            "items": [row(e, ["id", "source", "title", "start", "end", "location", "url", "shooting_plan"])
                      for e in db.query(EventItem).order_by(EventItem.start.desc()).limit(100)]}


class EventIn(BaseModel):
    title: str = Field(max_length=300)
    start: str
    location: str | None = Field(default="Bahrain International Circuit", max_length=200)


@router.post("/events")
def add_event(body: EventIn, db: Session = Depends(get_db)):
    ev = EventItem(source="owner", uid=f"owner:{body.title}:{body.start}", title=body.title,
                   start=datetime.fromisoformat(body.start), location=body.location)
    db.add(ev)
    db.flush()
    ev.shooting_plan = external.shooting_plan(db, ev)
    return {"id": ev.id, "plan": ev.shooting_plan}


class SponsorIn(BaseModel):
    brand: str = Field(max_length=200)
    ig_username: str | None = Field(default=None, max_length=60)
    campaign: str | None = Field(default=None, max_length=300)
    deliverables: list[str] = []
    required_tags: list[str] = []
    deadline: str | None = None
    approved_claims: list[str] = []
    requirements: str | None = Field(default=None, max_length=3000)


@router.get("/sponsors")
def sponsors(db: Session = Depends(get_db)):
    out = []
    for s in db.query(Sponsor).order_by(Sponsor.id.desc()):
        posts = [m.id for m in db.query(Media).all() if s.id in (((m.tags or {}).get("sponsors") or {}).get("value") or [])]
        out.append({**row(s, ["id", "brand", "ig_username", "campaign", "deliverables", "required_tags", "deadline",
                              "approved_claims", "requirements", "status", "created_at"]), "matched_posts": posts})
    return out


@router.post("/sponsors")
def add_sponsor(body: SponsorIn, db: Session = Depends(get_db)):
    s = Sponsor(brand=body.brand, ig_username=(body.ig_username or "").lstrip("@") or None, campaign=body.campaign,
                deliverables=body.deliverables, required_tags=body.required_tags, approved_claims=body.approved_claims,
                requirements=body.requirements, deadline=datetime.fromisoformat(body.deadline) if body.deadline else None)
    db.add(s)
    db.flush()
    external.sponsor_scan(db)
    return {"id": s.id}


@router.delete("/sponsors/{sid}")
def del_sponsor(sid: int, db: Session = Depends(get_db)):
    s = db.get(Sponsor, sid)
    if s:
        s.status = "archived"
    return {"ok": True}


@router.post("/sponsors/{sid}/report")
def sponsor_report(sid: int, format: str = "pdf", db: Session = Depends(get_db)):
    if format not in ("pdf", "csv"):
        raise HTTPException(400)
    p = external.sponsor_report(db, sid, format)
    return {"name": p.name, "url": f"/api/reports/{p.name}"}


@router.get("/reports")
def reports():
    d = get_config().sub("reports")
    return [{"name": p.name, "size": p.stat().st_size, "url": f"/api/reports/{p.name}",
             "modified": datetime.utcfromtimestamp(p.stat().st_mtime).isoformat() + "Z"}
            for p in sorted(d.glob("*"), key=lambda x: -x.stat().st_mtime) if p.suffix in (".pdf", ".csv")]


@router.get("/reports/{name}")
def report_file(name: str):
    d = get_config().sub("reports")
    p = (d / name).resolve()
    if p.parent != d.resolve() or not p.exists():
        raise HTTPException(404)
    return FileResponse(p, filename=p.name)


@router.post("/reports/monthly")
def monthly(db: Session = Depends(get_db)):
    p = external.monthly_report(db)
    return {"name": p.name, "url": f"/api/reports/{p.name}"}


# --------------------------------------------------------------------------- publishing queue
class PublishIn(BaseModel):
    asset_id: int
    caption: str = Field(max_length=2200)
    scheduled_for: str | None = None
    trial: bool = False
    trial_graduation: str | None = Field(default=None, pattern=r"^(MANUAL|SS_PERFORMANCE)$")
    is_ai_generated: bool = False
    cover_offset_ms: int | None = None
    partnership_sponsor_ids: list[int] = []


@router.get("/publish-queue")
def publish_queue(db: Session = Depends(get_db)):
    return {"mode": settings.get(db, "publishing.mode"),
            "items": [row(p, ["id", "asset_id", "caption", "scheduled_for", "mode", "approved_by_owner", "trial", "status",
                              "published_ig_media_id", "error", "created_at"]) for p in db.query(PublishItem).order_by(PublishItem.id.desc()).limit(100)]}


@router.post("/publish-queue")
def add_publish(body: PublishIn, request: Request, db: Session = Depends(get_db)):
    mode = settings.get(db, "publishing.mode")
    if mode == "prepare_only":
        raise HTTPException(400, "Publishing mode is Prepare Only - change it in Automation Settings to queue posts")
    item = PublishItem(asset_id=body.asset_id, caption=body.caption, mode="approved_queue", approved_by_owner=True,
                       scheduled_for=datetime.fromisoformat(body.scheduled_for) - timedelta(hours=3) if body.scheduled_for else None,
                       trial=body.trial, trial_graduation=body.trial_graduation, is_ai_generated=body.is_ai_generated,
                       cover_offset_ms=body.cover_offset_ms, partnership_sponsor_ids=body.partnership_sponsor_ids)
    db.add(item)
    db.flush()
    audit(db, "publish_approved", client_ip(request), item=item.id)
    enqueue(db, "publish_execute", {}, priority=6, dedupe_key="publish_execute",
            run_after=item.scheduled_for or utcnow(), trigger="owner")
    return {"id": item.id}


@router.delete("/publish-queue/{pid}")
def cancel_publish(pid: int, db: Session = Depends(get_db)):
    p = db.get(PublishItem, pid)
    if p and p.status == "pending":
        p.status = "cancelled"
    return {"ok": True}


# --------------------------------------------------------------------------- activity / agents / jobs
@router.get("/activity")
def activity_log(limit: int = 100, offset: int = 0, agent: str | None = None, status: str | None = None,
                 external_only: bool = False, db: Session = Depends(get_db)):
    limit, offset = page_params(limit, offset)
    q = db.query(ActivityLog)
    if agent:
        q = q.filter(ActivityLog.agent == agent)
    if status:
        q = q.filter(ActivityLog.status == status)
    if external_only:
        q = q.filter(ActivityLog.external_write.is_(True))
    return {"total": q.count(), "items": [row(a, ["id", "ts", "agent", "task", "status", "source", "duration_ms", "result",
                                                  "cost_usd", "error", "retry", "job_id", "evidence", "external_write"])
                                          for a in q.order_by(ActivityLog.id.desc()).offset(offset).limit(limit)]}


@router.get("/activity/stream")
async def activity_stream(request: Request, after: int = 0):
    """Server-Sent Events: tails the real activity log."""
    async def gen():
        last = after
        while not await request.is_disconnected():
            db = SessionLocal()
            try:
                rows = db.query(ActivityLog).filter(ActivityLog.id > last).order_by(ActivityLog.id).limit(50).all()
                for a in rows:
                    last = a.id
                    yield f"id: {a.id}\ndata: {json.dumps(row(a, ['id', 'ts', 'agent', 'task', 'status', 'result', 'error']))}\n\n"
            finally:
                db.close()
            await asyncio.sleep(2)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.get("/agents")
def agents(db: Session = Depends(get_db)):
    since = utcnow() - timedelta(days=1)
    stats = {a: (c, cost) for a, c, cost in db.query(Job.agent, func.count(), func.sum(Job.cost_usd)).filter(Job.created_at >= since).group_by(Job.agent)}
    # failures of the last day only: an old, repaired fault must not look like a new one
    status = {(a, s): c for a, s, c in db.query(Job.agent, Job.status, func.count()).filter((Job.status != "failed") | (Job.finished_at >= since)).group_by(Job.agent, Job.status)}
    out = []
    for k, sp in AGENTS.items():
        last = db.query(ActivityLog).filter_by(agent=k).order_by(ActivityLog.id.desc()).first()
        out.append({"key": k, "title": sp.title, "responsibilities": sp.responsibilities, "tools": sorted(sp.job_kinds),
                    "allowed_actions": sorted(sp.actions), "daily_budget_usd": sp.daily_budget_usd, "uses_ai": sp.uses_ai,
                    "max_runtime_s": sp.max_runtime_s, "jobs_24h": stats.get(k, (0, 0))[0], "cost_24h": round(stats.get(k, (0, 0))[1] or 0, 4),
                    "queued": status.get((k, "queued"), 0), "running": status.get((k, "running"), 0),
                    "failed": status.get((k, "failed"), 0),
                    "last_activity": last and {"ts": iso(last.ts), "task": last.task, "status": last.status}})
    return out


@router.get("/jobs")
def jobs(status: str | None = None, agent: str | None = None, limit: int = 100, db: Session = Depends(get_db)):
    q = db.query(Job)
    if status:
        q = q.filter(Job.status == status)
    if agent:
        q = q.filter(Job.agent == agent)
    return [row(j, ["id", "kind", "agent", "priority", "status", "attempts", "max_attempts", "run_after", "created_at",
                    "started_at", "finished_at", "error", "cost_usd", "trigger", "result"]) for j in q.order_by(Job.id.desc()).limit(min(limit, 300))]


@router.post("/jobs/{job_id}/cancel")
def cancel(job_id: int, db: Session = Depends(get_db)):
    return {"ok": cancel_job(db, job_id)}


OWNER_RUNNABLE = {"ig_incremental_sync", "ig_historical_sync", "ig_media_refresh", "ig_account_snapshot", "metrics_sweep", "comment_sync",
                  "comment_reconcile", "viral_radar", "video_doctor", "folder_scan", "publish_next", "posting_times", "content_dna",
                  "audience_requests", "fatigue_check", "conversion_analysis", "daily_brief", "strategy_review",
                  "ideas_generate", "trends_refresh", "competitors_refresh", "sponsor_scan", "health_check", "backup",
                  "experiments_review", "voice_learn", "audio_trends"}


class RunIn(BaseModel):
    kind: str


@router.post("/jobs/run")
def run(body: RunIn, db: Session = Depends(get_db)):
    if body.kind not in OWNER_RUNNABLE:
        raise HTTPException(400, "Not an owner-runnable job")
    j = enqueue(db, body.kind, {}, priority=7, dedupe_key=f"sched:{body.kind}", trigger="owner")
    return {"queued": bool(j)}


REFRESH_ALL = ("ig_incremental_sync", "comment_sync", "comment_action_execute", "metrics_sweep", "ig_account_snapshot")
LAST_UPDATE = {"posts": "ig_incremental_sync", "comments": "comment_sync", "likes_replies": "comment_action_execute",
               "post_metrics": "metrics_sweep", "account": "ig_account_snapshot"}


@router.post("/refresh-all")
def refresh_all(db: Session = Depends(get_db)):
    """Owner button: check Instagram now - new posts, comments, pending likes/replies, metrics, account."""
    # owner: "the refresh button doesn't really refresh" - a job already waiting is pulled forward to now
    # (enqueue does that on a dedupe hit) and reported, so the button can say what is happening
    queued, already = [], []
    for k in REFRESH_ALL:
        # same dedupe key as the scheduler (sched:<schedule name>), so a waiting scheduled run is pulled to now
        # instead of a second copy being queued
        from ..jobs.core import DEFAULT_SCHEDULES
        name = next((n for n, kind, *_ in DEFAULT_SCHEDULES if kind == k), k)
        (queued if enqueue(db, k, {}, priority=9, dedupe_key=f"sched:{name}", trigger="owner") else already).append(k)
    return {"queued": queued, "already_running": already}


@router.get("/last-update")
def last_update(db: Session = Depends(get_db)):
    """When each part was last refreshed from Instagram (finished jobs), plus anything still running/queued."""
    from ..models import Comment, CommentAction
    out = {}
    for name, kind in LAST_UPDATE.items():
        j = db.query(Job).filter(Job.kind == kind, Job.status == "done").order_by(Job.finished_at.desc()).first()
        # busy = running, or due and not picked up yet (a scheduled run waiting for its time is not "busy";
        # that made the panel say "updating now…" forever)
        busy = db.query(Job).filter(Job.kind == kind, (Job.status == "running") |
                                    ((Job.status == "queued") & (Job.run_after <= utcnow()))).count()
        out[name] = {"at": iso(j.finished_at) if j else None, "busy": bool(busy)}
    last_like = db.query(CommentAction).filter_by(action="like", status="done").order_by(CommentAction.executed_at.desc()).first()
    last_reply = db.query(CommentAction).filter_by(action="reply", status="done").order_by(CommentAction.executed_at.desc()).first()
    last_comment = db.query(Comment).filter(Comment.origin == "live").order_by(Comment.received_at.desc()).first()
    out["last_like_at"] = iso(last_like.executed_at) if last_like else None
    out["last_reply_at"] = iso(last_reply.executed_at) if last_reply else None
    out["last_comment_at"] = iso(last_comment.received_at) if last_comment else None
    out["pending_actions"] = db.query(CommentAction).filter(CommentAction.status == "queued").count()
    from ..comments import engine as cengine
    out["waiting_reasons"] = cengine.waiting_reasons(db)
    return out


@router.get("/schedules")
def schedules(db: Session = Depends(get_db)):
    return [row(s, ["id", "name", "job_kind", "interval_seconds", "enabled", "last_enqueued_at", "next_run_at", "priority"])
            for s in db.query(Schedule).order_by(Schedule.name)]


class SchedIn(BaseModel):
    enabled: bool | None = None
    interval_seconds: int | None = Field(default=None, ge=60, le=60 * 60 * 24 * 31)


@router.patch("/schedules/{sid}")
def edit_schedule(sid: int, body: SchedIn, db: Session = Depends(get_db)):
    s = db.get(Schedule, sid)
    if not s:
        raise HTTPException(404)
    if body.enabled is not None:
        s.enabled = body.enabled
    if body.interval_seconds:
        s.interval_seconds = body.interval_seconds
    return {"ok": True}


# --------------------------------------------------------------------------- health / security / backups / network
@router.get("/health")
def health(db: Session = Depends(get_db)):
    h = settings.get(db, "health.last", {}) or {}
    acct = igacct.active_account(db)
    u = usage_state()
    return {**h, "capabilities": igacct.refresh_capabilities(db),
            "token": acct and {"status": acct.status, "expires_at": iso(acct.token_expires_at), "login_type": acct.login_type},
            "api_usage": {"max_pct": u.max_pct, "throttled": u.pressure() >= 1.0, "calls": u.calls,
                          "app_usage": u.app_usage, "buc_usage": u.buc_usage},
            "breakers": {a: settings.get(db, f"breaker.{a}") for a in ("like", "reply", "hide")},
            "shadowban_note": "Instagram provides no reliable shadowban signal; none is claimed. Engagement drops are shown as inferred concerns only."}


@router.post("/capabilities/refresh")
def caps_refresh(db: Session = Depends(get_db)):
    return igacct.refresh_capabilities(db)


@router.get("/security/events")
def sec_events(db: Session = Depends(get_db)):
    return [row(e, ["id", "ts", "kind", "severity", "ip", "detail"]) for e in db.query(SecurityEvent).order_by(SecurityEvent.id.desc()).limit(200)]


@router.get("/backups")
def backups():
    d = get_config().sub("backups")
    return [{"name": p.name, "size": p.stat().st_size, "modified": datetime.utcfromtimestamp(p.stat().st_mtime).isoformat() + "Z"}
            for p in sorted(d.glob("akgs-*.zip"), key=lambda x: -x.stat().st_mtime)]


@router.post("/backups")
def make_backup():
    p = backup.create_backup("manual")
    return {"name": p.name, "verify": backup.inspect_backup(p)["verify"]["ok"]}


def _backup_path(name: str) -> Path:
    d = get_config().sub("backups")
    p = (d / name).resolve()
    if p.parent != d.resolve() or not p.exists() or p.suffix != ".zip":
        raise HTTPException(404)
    return p


@router.get("/backups/{name}/verify")
def verify_backup(name: str):
    return backup.inspect_backup(_backup_path(name))


@router.post("/backups/{name}/restore")
def restore(name: str, request: Request, db: Session = Depends(get_db)):
    audit(db, "restore_requested", client_ip(request), "warning", name=name)
    db.commit()
    db.close()
    from ..app_state import state
    state.stop_background()
    try:
        res = backup.restore_backup(_backup_path(name))
    finally:
        state.start_background()
    return res


class PassIn(BaseModel):
    passphrase: str = Field(min_length=10, max_length=200)


@router.post("/migration/export")
def migration_export(body: PassIn):
    p = backup.export_migration(body.passphrase)
    return {"name": p.name, "url": f"/api/backups/{p.name}/download"}


@router.get("/backups/{name}/download")
def download_backup(name: str):
    p = _backup_path(name)
    return FileResponse(p, filename=p.name)


@router.get("/network")
def network_info():
    cfg = get_config()
    urls = network.access_urls()
    return {"urls": urls, "lan_ips": network.lan_ips(), "port": cfg.boot.port, "https": cfg.boot.https_enabled,
            "mdns": cfg.boot.mdns_enabled, "bind": cfg.boot.bind_host, "qr_svg": network.qr_svg(urls[0]) if urls else None,
            "firewall": network.firewall_instructions(cfg.boot.port),
            "cert": str(cfg.data_dir / "tls" / "akgs-lan.crt") if cfg.boot.https_enabled else None,
            "notes": ["The host computer must stay powered on and awake for phone access and background work.",
                      "Phones must be on the same Wi-Fi. Nothing is exposed to the internet by default.",
                      "PWA install (Add to Home Screen with offline shell) needs HTTPS: enable it and trust the LAN certificate on the phone."]}


class NetIn(BaseModel):
    port: int | None = Field(default=None, ge=1024, le=65535)
    https_enabled: bool | None = None
    mdns_enabled: bool | None = None


@router.post("/network")
def network_set(body: NetIn, request: Request, db: Session = Depends(get_db)):
    cfg = get_config()
    if body.port:
        cfg.boot.port = body.port
    if body.https_enabled is not None:
        cfg.boot.https_enabled = body.https_enabled
        if body.https_enabled:
            c, k = network.ensure_self_signed()
            cfg.boot.tls_cert, cfg.boot.tls_key = str(c), str(k)
    if body.mdns_enabled is not None:
        cfg.boot.mdns_enabled = body.mdns_enabled
    cfg.save()
    audit(db, "network_changed", client_ip(request), "warning", **body.model_dump())
    return {"ok": True, "restart_required": True}


@router.get("/network/cert")
def cert():
    p = get_config().data_dir / "tls" / "akgs-lan.crt"
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p, media_type="application/x-x509-ca-cert", filename="akgs-lan.crt")


@router.get("/notifications")
def notifications(unread: bool = False, db: Session = Depends(get_db)):
    q = db.query(Notification)
    if unread:
        q = q.filter(Notification.read.is_(False))
    return [row(n, ["id", "ts", "level", "kind", "title", "body", "ref", "read"]) for n in q.order_by(Notification.id.desc()).limit(100)]


@router.post("/notifications/{nid}/read")
def read_notification(nid: int, db: Session = Depends(get_db)):
    n = db.get(Notification, nid)
    if n:
        n.read = True
    return {"ok": True}


@router.post("/notifications/read-all")
def read_all(db: Session = Depends(get_db)):
    db.query(Notification).filter(Notification.read.is_(False)).update({"read": True})
    return {"ok": True}


_SECRET_PATTERNS = [
    (r"access_token=[^&\s\"']+", "access_token=***"),
    (r"\bEAA[A-Za-z0-9]{20,}", "EAA***"),
    (r"\bIGQ[A-Za-z0-9_-]{20,}", "IGQ***"),
    (r"\bsk-[A-Za-z0-9_-]{16,}", "sk-***"),
    (r"(?i)(client_secret|app_secret|password|authorization)([\"']?\s*[:=]\s*)[^\s,\"'&]+", r"\1\2***"),
]


def mask_secrets(text: str) -> str:
    import re
    for pat, rep in _SECRET_PATTERNS:
        text = re.sub(pat, rep, text)
    return text


@router.get("/system/logs")
def system_logs(lines: int = 300, db: Session = Depends(get_db)):
    """The end of the server log plus recent failures, for Account Health. Secrets are masked."""
    lines = max(20, min(int(lines), 2000))
    path = get_config().sub("logs") / "server.log"
    tail: list[str] = []
    if path.exists():
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 400_000))
            tail = f.read().decode("utf-8", "replace").splitlines()[-lines:]
    failures = [{"ts": iso(a.ts), "agent": a.agent, "task": a.task, "status": a.status, "error": mask_secrets(a.error or "")[:600]}
                for a in db.query(ActivityLog).filter(ActivityLog.status.in_(("failed", "warn", "blocked")))
                .order_by(ActivityLog.ts.desc()).limit(50)]
    # owner: "look at the problems that show" - most were from before the last update (already fixed);
    # mark them so the page shows only what happened since this version started
    from datetime import datetime, timezone
    from ..app_state import state
    started = (datetime.fromtimestamp(state.started_at, timezone.utc).replace(tzinfo=None)
               if getattr(state, "started_at", None) else None)
    for f in failures:
        f["before_restart"] = bool(started and f["ts"] and f["ts"] < iso(started))
    return {"log_file": str(path), "lines": [mask_secrets(x) for x in tail], "recent_problems": failures,
            "started_at": iso(started) if started else None, "version": hotpatch.effective_version()}


@router.get("/system")
def system(db: Session = Depends(get_db)):
    from ..app_state import state
    cfg = get_config()
    return {"version": hotpatch.effective_version(), "mode": cfg.boot.data_mode, "data_dir": str(cfg.data_dir),
            "scheduler_running": state.scheduler.running if state.scheduler else False,
            "uptime_s": max(0, int(__import__("time").time() - state.started_at)) if state.started_at else None,
            "tools": tools_available(), "disk": backup.disk_usage(), "secret_backend": secret_store.backend,
            "queue": dict(db.query(Job.status, func.count()).group_by(Job.status).all()),
            "keep_awake_note": "Background work only happens while this computer is on and awake."}


class ModeIn(BaseModel):
    mode: str = Field(pattern=r"^(real|demo)$")


@router.post("/system/mode")
def set_mode(body: ModeIn, request: Request):
    from ..app_state import state
    cfg = get_config()
    if cfg.boot.data_mode == body.mode:
        return {"mode": body.mode}
    state.stop_background()
    cfg.boot.data_mode = body.mode
    cfg.save()
    from ..db import init_db
    init_db(body.mode)
    state.start_background()
    return {"mode": body.mode, "note": "Separate database; real and demo data are never mixed. Sign in again."}


@router.post("/demo/seed")
def seed(db: Session = Depends(get_db)):
    if get_config().boot.data_mode != "demo":
        raise HTTPException(400, "Demo data can only be created in Demo mode (separate database)")
    from ..demo import seed_demo
    return seed_demo(db)


# --------------------------------------------------------------------------- webhooks (direct mode, public, signature-verified)
@public.get("/webhooks/instagram", response_class=PlainTextResponse)
def wh_verify(request: Request, db: Session = Depends(get_db)):
    if settings.get(db, "ig.webhook_mode") != "direct":
        raise HTTPException(404)
    ch = webhooks.verify_challenge(dict(request.query_params), secret_store.get(db, "ig:verify_token") or "")
    if ch is None:
        raise HTTPException(403)
    return ch


@public.post("/webhooks/instagram")
async def wh_receive(request: Request, db: Session = Depends(get_db)):
    if settings.get(db, "ig.webhook_mode") != "direct":
        raise HTTPException(404)
    raw = await request.body()
    if len(raw) > 256 * 1024 or not webhooks.verify_signature(secret_store.get(db, "ig:app_secret") or "", raw,
                                                               request.headers.get("x-hub-signature-256")):
        audit(db, "webhook_bad_signature", client_ip(request), "warning")
        db.commit()
        raise HTTPException(403)
    return webhooks.handle_payload(db, json.loads(raw), via="webhook")
