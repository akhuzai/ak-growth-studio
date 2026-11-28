"""Strategy versions, 7/14/30/90-day plans, experiments, ideas and the Daily Command Center brief."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import activity, settings
from ..ai import router as ai
from ..ig.account import active_account
from ..models import (ActivityLog, CalendarItem, Comment, CommentAction, DailyBrief, EventItem, Experiment, Idea,
                      Lesson, LocalAsset, Media, Notification, RequestCluster, Schedule, Sponsor, StrategyVersion,
                      VoiceExample, utcnow)
from . import perf

BH = timedelta(hours=3)


def bahrain_today() -> datetime:
    n = utcnow() + BH
    return datetime(n.year, n.month, n.day)


# --------------------------------------------------------------------------- strategy
def build_strategy_content(db: Session) -> tuple[dict, dict]:
    dna = settings.get(db, "intel.content_dna", {}) or {}
    pt = settings.get(db, "intel.posting_times", {}) or {}
    conv = settings.get(db, "intel.conversion", {}) or {}
    fat = settings.get(db, "intel.fatigue", {}) or {}
    reqs = [{"topic": r.key, "people": r.distinct_commenters} for r in
            db.query(RequestCluster).filter_by(genuine=True).order_by(RequestCluster.distinct_commenters.desc()).limit(5)]
    pos = [f for f in dna.get("findings", []) if f["verdict"] == "positive association"][:5]
    neg = [f for f in dna.get("findings", []) if f["verdict"] == "negative association"][:3]
    pillars = []
    for f in pos:
        pillars.append({"pillar": f["feature"].replace("_", " "), "epistemic": "measured correlation",
                        "evidence": f"x{f['ratio']} median {f['metric']} (90% CI {f['ci90'][0]}-{f['ci90'][1]}, n={f['n_a']}/{f['n_b']})"})
    for r in reqs:
        pillars.append({"pillar": f"audience request: {r['topic'].replace('_', ' ')}", "epistemic": "observed demand",
                        "evidence": f"{r['people']} different commenters"})
    content = {
        "pillars": pillars or [{"pillar": "build a measurement baseline", "epistemic": "hypothesis",
                                "evidence": "not enough measured posts yet"}],
        "avoid": [{"pattern": f["feature"], "evidence": f"x{f['ratio']} {f['metric']}"} for f in neg],
        "posting_windows": pt.get("windows", [])[:3],
        "cadence": {"reels_per_week": "3-4", "epistemic": "hypothesis (default until your data says otherwise)"},
        "fatigue": fat.get("note"),
        "conversion": {"weak_posts": len(conv.get("weak_conversion_high_views", [])),
                       "note": conv.get("note")},
    }
    evidence = {"dna_posts": dna.get("posts_with_metrics", 0), "posting_posts": pt.get("posts_used", 0),
                "requests": reqs}
    return content, evidence


def strategy_review(db: Session, agent: str = "growth_director") -> dict:
    content, evidence = build_strategy_content(db)
    prev = db.query(StrategyVersion).order_by(StrategyVersion.version.desc()).first()
    if prev and prev.content == content:
        return {"changed": False, "version": prev.version}
    n = evidence["dna_posts"]
    reason = "initial strategy from available data" if not prev else "new measured evidence changed the recommendations"
    summary = None
    if ai.available(db, "strategy") and prev:
        try:
            res = ai.call(db, agent=agent, purpose="strategy", max_tokens=600,
                          schema={"type": "object", "properties": {"reason": {"type": "string"}, "expected_outcome": {"type": "string"}},
                                  "required": ["reason", "expected_outcome"], "additionalProperties": False},
                          system="Explain in 2 sentences why the content strategy changed, based only on the diff. Distinguish measured facts from hypotheses.",
                          user=f"previous: {prev.content}\nnew: {content}")
            reason, summary = res.data["reason"], res.data["expected_outcome"]
        except ai.AIUnavailable:
            pass
    v = StrategyVersion(version=(prev.version + 1) if prev else 1, content=content, reason=reason, evidence=evidence,
                        confidence=perf.fmt_conf(n), expected_outcome=summary or "Higher median views/shares on posts that follow the measured pillars (to be evaluated).",
                        evaluate_on=utcnow() + timedelta(days=30), status="draft")
    db.add(v)
    if prev and prev.status == "draft":
        prev.status = "superseded"  # approved versions are never silently replaced
    activity.log(db, agent, f"Draft strategy v{v.version} recorded", "ok", result=reason[:300])
    return {"changed": True, "version": v.version}


def generate_plan(db: Session, days: int = 7) -> dict:
    """Draft calendar items (never touching approved or external-commitment items)."""
    start = bahrain_today() + timedelta(days=1)
    pn = (settings.get(db, "intel.publish_next", {}) or {}).get("items", [])
    windows = (settings.get(db, "intel.posting_times", {}) or {}).get("windows", [])
    plan_id = f"plan{days}-{start:%Y%m%d}"
    # remove previous unapproved drafts of this horizon
    for it in db.query(CalendarItem).filter(CalendarItem.created_by == "ai", CalendarItem.approved.is_(False),
                                            CalendarItem.external_commitment.is_(False),
                                            CalendarItem.plan_id.like(f"plan{days}-%")):
        db.delete(it)
    # 4 posting slots per week (days 1,3,5,6 of each week) - a default hypothesis, editable by the owner
    slots = [start + timedelta(days=d) for d in range(days) if d % 7 in (0, 2, 4, 5)]
    created = 0
    order = {"publish_first": 0, "publish_second": 1, "publish_third": 2, "needs_editing": 3, "save_for_later": 4}
    queue = sorted(pn, key=lambda p: order.get(p.get("bucket"), 9))
    ideas = db.query(Idea).filter(Idea.status == "new").order_by(Idea.created_at.desc()).limit(days).all()
    for i, day in enumerate(slots):
        win = next((w for w in windows if w["dow"] == day.weekday()), None)
        wtxt = f"{win['start_hour']:02d}:00-{win['end_hour']:02d}:00 (n={win['n']})" if win else "no data-backed window yet"
        if i < len(queue):
            p = queue[i]
            db.add(CalendarItem(title=(f"Post: {p['filename']}" if not p["needs_editing"] else f"Edit then post: {p['filename']}"),
                                kind="post" if not p["needs_editing"] else "edit", stage="READY" if not p["needs_editing"] else "EDITING",
                                date=day, window=wtxt, asset_id=p["asset_id"], created_by="ai", plan_id=plan_id,
                                notes="; ".join(p["reasons"][:3])))
        elif ideas:
            idea = ideas.pop(0)
            db.add(CalendarItem(title=f"Shoot/produce: {idea.title}", kind="shoot", stage="IDEA", date=day, window=wtxt,
                                idea_id=idea.id, created_by="ai", plan_id=plan_id, notes=idea.description))
        else:
            continue
        created += 1
    for s in db.query(Sponsor).filter(Sponsor.deadline.isnot(None), Sponsor.status == "active"):
        if start <= s.deadline <= start + timedelta(days=days):
            if not db.query(CalendarItem.id).filter_by(sponsor_id=s.id, kind="deliverable").first():
                db.add(CalendarItem(title=f"Deliverable due: {s.brand} {s.campaign or ''}", kind="deliverable",
                                    stage="SCHEDULED", date=s.deadline, sponsor_id=s.id, external_commitment=True,
                                    approved=True, created_by="ai", notes=", ".join(map(str, s.deliverables or []))))
    return {"plan_id": plan_id, "items": created}


# --------------------------------------------------------------------------- experiments + ideas
def experiments_review(db: Session) -> dict:
    done = 0
    for e in db.query(Experiment).filter(Experiment.status == "running"):
        if e.started_at and utcnow() - e.started_at >= timedelta(days=e.window_days):
            vals = {}
            for mid in e.media_ids or []:
                m = db.get(Media, mid)
                if m:
                    vals[mid] = perf.performance_index(db, m, e.target_metric if e.target_metric != "views" else "views")[0]
            base = (e.baseline or {}).get("median")
            measured = [v for v in vals.values() if v is not None]
            e.results = {"values": vals, "baseline_median": base, "measured": len(measured)}
            if measured and base:
                from statistics import median
                ratio = median(measured) / base
                e.results["ratio_vs_baseline"] = round(ratio, 2)
                e.conclusion = (f"Observed x{ratio:.2f} vs baseline on {len(measured)} post(s). "
                                + ("Observational - other factors (time, trends, car) were not controlled; not causal."
                                   if e.design == "observational" else "Controlled comparison - still small-sample."))
            else:
                e.conclusion = "Inconclusive: not enough measured posts."
            e.limitations = e.limitations or "Small samples; Instagram distribution varies day to day."
            e.status, e.completed_at = "completed", utcnow()
            db.add(Lesson(kind="experiment", summary=f"{e.title}: {e.conclusion}", evidence=e.results,
                          epistemic="measured" if e.design == "controlled" else "observed", confidence="low"))
            done += 1
    # propose experiments from DNA findings that lack evidence
    dna = settings.get(db, "intel.content_dna", {}) or {}
    for f in dna.get("findings", [])[:5]:
        if f["verdict"] == "no clear difference":
            continue
        title = f"Test: {f['feature'].replace('_', ' ')} effect on {f['metric']}"
        if not db.query(Experiment.id).filter_by(title=title).first():
            db.add(Experiment(title=title, hypothesis=f"Posts with {f['feature']} get different {f['metric']} (observed x{f['ratio']}).",
                              variable=f["feature"], target_metric=f["metric"], design="observational",
                              baseline={"median_ratio": f["ratio"], "ci90": f["ci90"]}, window_days=7,
                              limitations="Proposed automatically; requires owner to tag the test posts."))
    return {"completed": done}


def ideas_generate(db: Session) -> dict:
    """Series engine: successful posts -> original follow-up ideas, with compatible unpublished footage."""
    acct = active_account(db)
    posts = perf.reels(db, acct.id if acct else None)
    cmp, basis = perf.comparable(db, posts)
    scored = [(cmp[m.id][0], m) for m in posts if m.id in cmp]
    if len(scored) < perf.MIN_SAMPLE:
        return {"ideas": 0, "note": "not enough measured posts"}
    scored.sort(key=lambda x: -x[0])
    top = scored[: max(1, len(scored) // 5)]
    n = 0
    angles = ["same car, different camera angle", "engine/exhaust sound-focused version", "behind-the-scenes of the shoot",
              "camera & mount setup breakdown", "before/after edit comparison", "multi-part series episode"]
    for v, m in top[:5]:
        subject = ((m.tags or {}).get("vehicle") or {}).get("value") or ((m.tags or {}).get("scene") or {}).get("value") or "top post"
        for ang in angles[:3]:
            key = f"series:{m.id}:{ang}"
            if db.query(Idea.id).filter_by(dedupe_key=key).first():
                continue
            db.add(Idea(title=f"{subject}: {ang}", source="series", dedupe_key=key, related_media_id=m.id,
                        description=f"Built on a top-20% post ({int(v):,} "
                                    f"{'views at equal age' if basis == 'equal_age' else 'lifetime views, 30+ days old'}).",
                        evidence={"views_index": v}))
            n += 1
    return {"ideas": n}


# --------------------------------------------------------------------------- daily brief
def daily_brief(db: Session, agent: str = "chief_of_staff") -> dict:
    today = bahrain_today()
    day_start_utc = today - BH
    since = day_start_utc - timedelta(hours=0)
    key = today.strftime("%Y-%m-%d")
    acct = active_account(db)
    logs = db.query(ActivityLog).filter(ActivityLog.ts >= since - timedelta(hours=24))
    by_status = dict(db.query(ActivityLog.status, func.count()).filter(ActivityLog.ts >= since - timedelta(hours=24)).group_by(ActivityLog.status).all())
    new_media = db.query(Media).filter(Media.discovered_at >= since - timedelta(hours=24), Media.origin == "new").count()
    new_assets = db.query(LocalAsset).filter(LocalAsset.discovered_at >= since - timedelta(hours=24)).count()
    acts = dict(db.query(CommentAction.action, func.count()).filter(CommentAction.executed_at >= since - timedelta(hours=24),
                                                                    CommentAction.status == "done").group_by(CommentAction.action).all())
    comments_in = db.query(Comment).filter(Comment.received_at >= since - timedelta(hours=24), Comment.origin == "live").count()
    needs = db.query(Comment).filter(Comment.needs_owner.is_(True), Comment.handled_at >= since - timedelta(days=7)).count()
    learned = db.query(VoiceExample).filter(VoiceExample.created_at >= since - timedelta(hours=24), VoiceExample.source == "human_reply").count()
    lessons = db.query(Lesson).filter(Lesson.created_at >= since - timedelta(hours=24)).count()
    pn = (settings.get(db, "intel.publish_next", {}) or {}).get("items", [])
    first = next((p for p in pn if p.get("bucket") == "publish_first"), None)
    hot = [{"media_id": m.id, "stage": (m.momentum or {}).get("stage"), "permalink": m.permalink}
           for m in db.query(Media).all() if (m.momentum or {}).get("hot")][:5]
    events = [{"title": e.title, "start": e.start.isoformat() if e.start else None} for e in
              db.query(EventItem).filter(EventItem.start >= utcnow(), EventItem.start <= utcnow() + timedelta(days=14)).order_by(EventItem.start).limit(5)]
    deadlines = [{"brand": s.brand, "deadline": s.deadline.isoformat()} for s in
                 db.query(Sponsor).filter(Sponsor.deadline.isnot(None), Sponsor.deadline >= utcnow(),
                                          Sponsor.deadline <= utcnow() + timedelta(days=14))]
    tasks = [{"title": c.title, "stage": c.stage, "window": c.window} for c in
             db.query(CalendarItem).filter(CalendarItem.date >= today, CalendarItem.date < today + timedelta(days=1))]
    reqs = [{"topic": r.key, "people": r.distinct_commenters} for r in
            db.query(RequestCluster).filter_by(genuine=True).order_by(RequestCluster.distinct_commenters.desc()).limit(3)]
    nxt = [{"job": s.job_kind, "at": s.next_run_at.isoformat()} for s in
           db.query(Schedule).filter(Schedule.enabled.is_(True)).order_by(Schedule.next_run_at).limit(5)]
    decisions = [{"title": n.title, "kind": n.kind} for n in
                 db.query(Notification).filter(Notification.read.is_(False), Notification.level.in_(("action", "warning", "critical"))).order_by(Notification.ts.desc()).limit(8)]
    content = {
        "day": key, "connected": bool(acct),
        "recommendation": first and {"asset_id": first["asset_id"], "filename": first["filename"], "window": first.get("window"),
                                     "caption": first.get("caption"), "cover_t": first.get("cover"), "editing": first.get("editing"),
                                     "reasons": first.get("reasons")},
        "viral_alerts": hot, "upcoming_events": events, "sponsor_deadlines": deadlines, "tasks_today": tasks,
        "audience_requests": reqs,
        "summary": {
            "discovered": {"new_published_posts": new_media, "new_local_files": new_assets, "new_live_comments": comments_in},
            "completed": {"operations_ok": by_status.get("ok", 0), "likes": acts.get("like", 0), "replies": acts.get("reply", 0),
                          "failed_operations": by_status.get("failed", 0)},
            "learned": {"owner_reply_examples": learned, "lessons": lessons},
            "next": nxt, "needs_you": {"escalated_comments": needs, "decisions": decisions},
        },
        "followers": acct.followers_count if acct else None,
        "followers_delta_24h": _followers_delta(db, acct),
    }
    row = db.query(DailyBrief).filter_by(day=key).first()
    if row:
        row.content, row.created_at = content, utcnow()
    else:
        db.add(DailyBrief(day=key, content=content))
    _ = logs
    return {"day": key}


def _followers_delta(db: Session, acct) -> float | None:
    if not acct:
        return None
    from ..models import MetricSnapshot
    rows = (db.query(MetricSnapshot).filter(MetricSnapshot.account_id == acct.id, MetricSnapshot.metric == "followers_count",
                                            MetricSnapshot.available.is_(True)).order_by(MetricSnapshot.captured_at.desc()).limit(50).all())
    if len(rows) < 2:
        return None
    latest = rows[0]
    older = next((r for r in rows if latest.captured_at - r.captured_at >= timedelta(hours=20)), None)
    return (latest.value - older.value) if older and latest.value is not None and older.value is not None else None
