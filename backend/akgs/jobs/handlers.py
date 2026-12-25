"""Job handlers - the concrete tools each agent runs. Importing this module registers them."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path

from .. import activity, backup, policy, settings
from ..ai.router import BudgetExceeded, budget_status
from ..comments import engine as cengine
from ..ig import account as igacct
from ..ig import sync, webhooks
from ..ig.graph import GraphError, usage_state
from ..intel import content, external, growth, plan
from ..media import service as media
from ..models import (Comment, CommentAction, Job, LocalAsset, Media, PublishItem, SecurityEvent, WatchedFolder, utcnow)
from .core import Blocked, JobContext, Retry, enqueue, handler


def _need_account(ctx: JobContext):
    acct = igacct.active_account(ctx.db)
    if not acct:
        raise Blocked("Instagram not connected", until_s=1800)
    if acct.status == "demo":
        raise Blocked("demo account - no live Instagram API calls", until_s=24 * 3600)
    if acct.status == "needs_reconnect":
        raise Blocked("Instagram authorization expired - reconnect required", until_s=3600)
    return acct


def _graph_guard(ctx: JobContext, e: GraphError):
    if e.kind == "token":
        raise Blocked(f"token: {e}", until_s=3600)
    if e.kind in ("throttled", "network", "transient"):
        raise Retry(f"{e.kind}: {e}", delay_s=300 if e.kind == "throttled" else 60)
    raise e


# --------------------------------------------------------------------------- account auditor
@handler("ig_historical_sync")
def h_historical(ctx: JobContext):
    ctx.require("sync_media")
    _need_account(ctx)
    try:
        r = sync.historical_sync(ctx.db)
    except GraphError as e:
        _graph_guard(ctx, e)
    if r.get("added") or r.get("done"):
        ctx.log("Historical account audit progress", result=f"{r.get('added', 0)} posts indexed, complete={r.get('done')}",
                source="instagram_graph_api")
    return r


@handler("ig_media_refresh")
def h_media_refresh(ctx: JobContext):
    ctx.require("sync_media")
    _need_account(ctx)
    try:
        return sync.media_refresh(ctx.db)
    except GraphError as e:
        _graph_guard(ctx, e)


@handler("ig_incremental_sync")
def h_incremental(ctx: JobContext):
    ctx.require("sync_media")
    _need_account(ctx)
    try:
        r = sync.incremental_sync(ctx.db)
    except GraphError as e:
        _graph_guard(ctx, e)
    ctx.log("Instagram synchronization completed", result=f"{r.get('new_live_media', 0)} new post(s)", source="instagram_graph_api")
    return r


@handler("ig_stories_sync")
def h_stories(ctx: JobContext):
    ctx.require("sync_media")
    _need_account(ctx)
    try:
        return sync.stories_sync(ctx.db)
    except GraphError as e:
        _graph_guard(ctx, e)


@handler("ig_account_snapshot")
def h_snapshot(ctx: JobContext):
    ctx.require("read_analytics")
    _need_account(ctx)
    try:
        r = sync.account_snapshot(ctx.db)
    except GraphError as e:
        _graph_guard(ctx, e)
    ctx.log("Account metrics snapshot recorded", result=f"followers={r.get('followers')}", source="instagram_graph_api")
    return r


# --------------------------------------------------------------------------- metrics / viral
@handler("ig_media_metrics")
def h_media_metrics(ctx: JobContext):
    ctx.require("read_analytics")
    acct = _need_account(ctx)
    m = ctx.db.get(Media, ctx.payload["media_id"])
    if not m:
        return {"missing": True}
    try:
        r = sync.capture_media_metrics(ctx.db, m, igacct.client_for(ctx.db, acct))
    except GraphError as e:
        _graph_guard(ctx, e)
    return r


@handler("metrics_sweep")
def h_metrics_sweep(ctx: JobContext):
    ctx.require("read_analytics")
    _need_account(ctx)
    try:
        r = sync.metrics_sweep(ctx.db)
    except GraphError as e:
        _graph_guard(ctx, e)
    if r.get("media_measured"):
        ctx.log("Performance checkpoints captured", result=f"{r['media_measured']} post(s)", source="instagram_graph_api")
    return r


@handler("viral_radar")
def h_viral(ctx: JobContext):
    ctx.require("read_analytics")
    return growth.viral_radar(ctx.db)


@handler("video_doctor")
def h_video_doctor(ctx: JobContext):
    """Why each Reel got its views + the follow-up the app may do by itself (ideas, notifications)."""
    ctx.require("read_analytics")
    from ..intel import doctor
    return doctor.act(ctx.db)


# --------------------------------------------------------------------------- comments
@handler("comment_sync")
def h_comment_sync(ctx: JobContext):
    _need_account(ctx)
    mode = settings.get(ctx.db, "ig.webhook_mode")
    out = {}
    if mode == "relay":
        try:
            out["relay"] = webhooks.pull_relay(ctx.db)
        except Exception as e:  # noqa: BLE001
            out["relay_error"] = str(e)
    try:
        out["poll"] = sync.comments_sweep(ctx.db, ctx.payload.get("media_id"),
                                          limit=6 if mode == "relay" else 15)
    except GraphError as e:
        _graph_guard(ctx, e)
    from ..comments.engine import label_unlabelled_history, retry_skipped_likes
    labelled = label_unlabelled_history(ctx.db)
    if labelled:
        out["history_labelled"] = labelled
    relikes = retry_skipped_likes(ctx.db)
    if relikes:
        out["likes_requeued"] = relikes
    try:
        from ..comments.engine import like_sweep
        swept = like_sweep(ctx.db)
        if swept:
            out["likes_swept"] = swept
            ctx.log("Like sweep", result=f"{swept} recent comment(s) without a like queued for a like")
    except Exception as e:  # noqa: BLE001
        out["like_sweep_error"] = str(e)[:120]
    return out


@handler("comment_reconcile")
def h_comment_reconcile(ctx: JobContext):
    """After downtime: sweep all recent media for missed comments (webhook or poll gaps)."""
    acct = _need_account(ctx)
    recent = ctx.db.query(Media).filter(Media.account_id == acct.id, Media.is_story.is_(False),
                                        Media.timestamp >= utcnow() - timedelta(days=14)).all()
    for m in recent:
        m.next_comments_at = utcnow()
    try:
        r = sync.comments_sweep(ctx.db, limit=40)
    except GraphError as e:
        _graph_guard(ctx, e)
    if r.get("new_live"):
        ctx.log("Missed comments reconciled", result=f"{r['new_live']} new comment(s) found", source="instagram_graph_api")
    r["ai_retries"] = cengine.retry_ai_skips(ctx.db)
    if r["ai_retries"]:
        ctx.log("Replies retried", result=f"{r['ai_retries']} comment(s) skipped earlier (AI budget/unavailable) sent to AI again")
    return r


@handler("comment_process")
def h_comment_process(ctx: JobContext):
    c = ctx.db.get(Comment, ctx.payload["comment_id"])
    if not c:
        return {"missing": True}
    r = cengine.process(ctx.db, c, ctx.agent.key)
    ctx.add_cost(r.get("cost", 0.0) if isinstance(r, dict) else 0.0)
    enqueue(ctx.db, "comment_action_execute", {}, priority=9, dedupe_key="sched:action_executor")
    return {"decision": (r.get("decision") or {}).get("decision") if isinstance(r, dict) else None}


@handler("comment_action_execute")
def h_action_execute(ctx: JobContext):
    if not ctx.db.query(CommentAction.id).filter(CommentAction.status == "queued").first():
        return {"idle": True}
    return cengine.execute_due(ctx.db, set(ctx.agent.actions))


@handler("voice_learn")
def h_voice_learn(ctx: JobContext):
    """Back-fill style examples from historical owner replies (human provenance only)."""
    n = 0
    for c in ctx.db.query(Comment).filter(Comment.from_owner.is_(True), Comment.parent_ig_id.isnot(None)).limit(5000):
        cengine.on_owner_reply(ctx.db, c)
        n += 1
    return {"examined": n}


@handler("brain_pulse")
def h_brain_pulse(ctx: JobContext):
    """What is happening across all posts; pile-on warnings pause replies on that post (intel/pulse.py)."""
    from ..intel import pulse
    return pulse.run(ctx.db)


@handler("crosspost_scan")
def h_crosspost_scan(ctx: JobContext):
    """New Reels the owner posted on Instagram -> one upload job per platform (crosspost/core.py)."""
    from ..crosspost import core as xp
    return xp.scan(ctx.db)


@handler("crosspost_upload")
def h_crosspost_upload(ctx: JobContext):
    """Re-publish one Reel to YouTube or TikTok. Runs only while the owner's Cross-post switch (his standing
    approval for exactly this) and Autopilot are on, or when he pressed Post on that Reel himself."""
    from ..crosspost import core as xp
    p, force = ctx.payload.get("platform"), bool(ctx.payload.get("force"))
    if p not in xp.PLATFORMS:
        return {"skipped": "unknown platform"}
    try:
        xp.gate(ctx.db, p, manual=force)
    except xp.Gate as e:
        raise Blocked(str(e), until_s=1800) from e
    ctx.require("publish_approved", owner_approved=True)
    try:
        return xp.upload(ctx.db, int(ctx.payload["media_id"]), p, force=force)
    except xp.Gate as e:
        raise Blocked(str(e), until_s=3600) from e
    except xp.PublishError as e:
        raise Retry(str(e), delay_s=e.delay_s) from e


@handler("crosspost_own")
def h_crosspost_own(ctx: JobContext):
    """One of his own finished long videos, as the file is (crosspost/own.py)."""
    from ..crosspost import core as xp
    from ..crosspost import own
    try:
        xp.gate(ctx.db, "youtube", manual=True)
    except xp.Gate as e:
        raise Blocked(str(e), until_s=1800) from e
    ctx.require("publish_approved", owner_approved=True)
    return own.upload(ctx.db, str(ctx.payload.get("name") or ""))


@handler("crosspost_compile")
def h_crosspost_compile(ctx: JobContext):
    """One long themed YouTube video from the owner's own Reels (watch hours; crosspost/compile.py). Runs when he
    presses it, or on his Tue/Fri schedule - the scheduled run needs Autopilot, Cross-post and YouTube switched on."""
    from ..crosspost import compile as xc
    from ..crosspost import core as xp
    p = ctx.payload
    auto = bool(p.get("auto"))
    try:
        xp.gate(ctx.db, "youtube", manual=not auto)
    except xp.Gate as e:
        raise Blocked(str(e), until_s=1800) from e
    ctx.require("publish_approved", owner_approved=True)
    days = max(7, min(3650, int(p["days"]))) if p.get("days") else None
    try:
        return xc.make(ctx.db, p.get("theme"), days=days, title=p.get("title"), run=p.get("run"), auto=auto,
                       slot=p.get("slot"))
    except xc.Busy as e:
        raise Retry(str(e), delay_s=600) from e
    except xp.NotConnected as e:
        raise Blocked(str(e), until_s=3600) from e
    except xp.PublishError as e:
        raise Retry(str(e), delay_s=e.delay_s) from e


@handler("youtube_inventory")
def h_youtube_inventory(ctx: JobContext):
    """2.0.47: read every video on the owner's YouTube channel (read only; crosspost/inventory.py)."""
    from ..crosspost import core as xp
    from ..crosspost import inventory, youtube
    ctx.require("sync_media")
    if not youtube.connected(ctx.db):
        return {"skipped": "YouTube not connected"}
    ctx.db.commit()  # no write lock held while YouTube is read
    try:
        r = inventory.refresh(ctx.db, recent_only=bool(ctx.payload.get("recent_only")), force=bool(ctx.payload.get("force")))
    except xp.NotConnected as e:
        raise Blocked(str(e), until_s=3600) from e
    except xp.PublishError as e:
        raise Retry(str(e), delay_s=e.delay_s if e.retry else 3600) from e
    except ValueError as e:
        return {"skipped": str(e)}
    if r.get("read"):
        ctx.log("YouTube channel read", result=f"{r['videos']} videos, {r.get('matched_reels', 0)} Reels already on YouTube",
                source="youtube_data_api")
    return r


@handler("youtube_analytics")
def h_youtube_analytics(ctx: JobContext):
    """2.0.47: newest uploads (for the 24h/72h/7d/30d snapshots) + YouTube Analytics reports (watch hours)."""
    from ..crosspost import analytics, inventory, youtube
    ctx.require("read_analytics")
    if not youtube.connected(ctx.db):
        return {"skipped": "YouTube not connected"}
    ctx.db.commit()
    out = {}
    if inventory.exists():
        try:
            out["inventory"] = inventory.refresh(ctx.db, recent_only=True)
        except Exception as e:  # noqa: BLE001 - the reports below still run
            out["inventory_error"] = str(e)[:200]
    rep = analytics.fetch(ctx.db)
    out["analytics"] = {"available": bool(rep.get("available")), "reason": rep.get("reason")}
    return out


@handler("youtube_revive")
def h_youtube_revive(ctx: JobContext):
    """2.0.47 Content Resurrection: proposals for old raw videos every day; written (videos.update, playlists)
    only when the owner pressed Apply, or his auto switch + Autopilot are on. Never deletes anything."""
    from ..crosspost import core as xp
    from ..crosspost import inventory, revive, youtube
    manual = bool(ctx.payload.get("manual"))
    if not youtube.connected(ctx.db):
        return {"skipped": "YouTube not connected"}
    if not inventory.exists():
        raise Blocked("waiting for the YouTube channel list (youtube_inventory)", until_s=1800)
    ctx.db.commit()
    auto = bool(settings.get(ctx.db, "autopilot.enabled")) and bool(settings.get(ctx.db, revive.K_AUTO, False))
    if not (manual or auto) or not youtube.can_edit(ctx.db):
        ctx.require("sync_media")
        props = revive.plan(ctx.db)
        return {"proposals": len(props), "applied": False,
                "why": "Reconnect YouTube to allow editing" if not youtube.can_edit(ctx.db) else "waiting for Apply"}
    ctx.require("publish_approved", owner_approved=True)
    try:
        return revive.apply(ctx.db, limit=ctx.payload.get("limit"), by="owner" if manual else "auto")
    except xp.NotConnected as e:
        raise Blocked(str(e), until_s=3600) from e
    except xp.PublishError as e:
        raise Retry(str(e), delay_s=e.delay_s) from e


@handler("youtube_languages")
def h_youtube_languages(ctx: JobContext):
    """Without a proposal: prepare one. With one that he approved: write those titles, nothing else."""
    from ..ai import router as ai
    from ..crosspost import core as xp
    from ..crosspost import languages
    from ..office.models import Proposal
    pid = ctx.payload.get("proposal")
    if pid is None:
        ctx.require("sync_media")
        try:
            return languages.prepare(ctx.db)
        except ai.AIUnavailable as e:
            if "WAIT:" in str(e):
                raise Blocked(str(e)[:150], until_s=900) from e
            return {"prepared": 0, "waiting": str(e)[:150]}
    p = ctx.db.get(Proposal, int(pid))
    if p is None or p.kind != "languages" or p.status != "done" or p.decided_at is None:
        return {"skipped": "not approved"}
    ctx.require("publish_approved", owner_approved=True)
    out = languages.apply(ctx.db, (p.payload or {}).get("items") or [], transport=xp.TRANSPORT)
    p = ctx.db.get(Proposal, int(pid))
    p.result = f"انكتبت على {out['written']} فيديوات" + (f"، وفشل {len(out['failed'])}" if out["failed"] else "")
    return out


@handler("brain_learn")
def h_brain_learn(ctx: JobContext):
    """Daily: raise the like speed again after clean days, and turn corrections/removals into lessons to approve."""
    from ..comments import learning
    out = {"like_pace": learning.recover_like_pace(ctx.db)}
    ctx.db.commit()
    r = learning.distill(ctx.db, agent=ctx.agent.key)
    ctx.add_cost(float(r.get("cost", 0.0) or 0.0))
    out["lessons"] = r
    return out


# --------------------------------------------------------------------------- media
@handler("folder_scan")
def h_folder_scan(ctx: JobContext):
    ctx.require("analyze_local")
    q = ctx.db.query(WatchedFolder).filter(WatchedFolder.enabled.is_(True))
    if ctx.payload.get("folder_id"):
        q = q.filter(WatchedFolder.id == ctx.payload["folder_id"])
    out = {}
    for f in q.all():
        out[f.id] = media.scan_folder(ctx.db, f)
    return {"folders": out}


def _idle_ok(ctx: JobContext) -> bool:
    hours = settings.get(ctx.db, "media.idle_hours") or [1, 7]
    now_h = (utcnow() + timedelta(hours=3)).hour
    return hours[0] <= now_h < hours[1]


@handler("analyze_asset")
def h_analyze_asset(ctx: JobContext):
    ctx.require("analyze_local")
    a = ctx.db.get(LocalAsset, ctx.payload["asset_id"])
    if not a:
        return {"missing": True}
    # urgent comment work first: defer heavy analysis while comment jobs are waiting
    if ctx.db.query(Job.id).filter(Job.status == "queued", Job.priority >= 8, Job.run_after <= utcnow()).count() > 5:
        raise Blocked("comment queue busy - deferring heavy analysis", until_s=120)
    try:
        r, cost = media.analyze_asset(ctx.db, a)
    except BudgetExceeded as e:
        raise Blocked(str(e), until_s=3600)
    except Exception as e:  # noqa: BLE001
        a.status, a.status_note = "failed", str(e)[:500]
        raise
    ctx.add_cost(cost)
    if not r.get("cached"):
        ctx.log("Video analysis completed", result=a.filename, source="local_file",
                evidence={"asset_id": a.id, "recommendations": (a.analysis or {}).get("recommendations", [])[:3]})
        if settings.get(ctx.db, "media.generate_edit_previews"):
            enqueue(ctx.db, "edit_previews", {"asset_id": a.id}, priority=1, dedupe_key=f"edits:{a.id}")
        enqueue(ctx.db, "captions_generate", {"asset_id": a.id}, priority=2, dedupe_key=f"cap:{a.id}")
        enqueue(ctx.db, "publish_next", {}, priority=3, dedupe_key="sched:publish_next",
                run_after=utcnow() + timedelta(minutes=2))
        # the studio picks up every NEW video (found after the studio was switched on) by itself
        from .. import company
        since = settings.get(ctx.db, "company.auto_since")
        if a.kind == "video" and settings.get(ctx.db, "company.auto_produce") and since and a.duplicate_of is None \
                and a.discovered_at and a.discovered_at.isoformat() >= since and a.published_media_id is None \
                and (not settings.get(ctx.db, "company.inbox_folder_id") or a.folder_id == settings.get(ctx.db, "company.inbox_folder_id")):
            company.create(ctx.db, a, by="folder")
    return r


@handler("company_produce")
def h_company_produce(ctx: JobContext):
    from .. import company
    from ..models import Production
    ctx.require("prepare_edits")
    p = ctx.db.get(Production, ctx.payload["production_id"])
    if not p or p.stage in ("ready", "approved", "published", "rejected", "failed"):
        return {"skipped": True}
    r = company.advance(ctx.db, p)
    if r.get("wait"):
        raise Blocked("waiting for the video analysis", until_s=int(r["wait"]))
    if p.stage == "ready":
        ctx.log("Video ready for approval", result=p.summary, evidence={"production": p.id})
    return r


@handler("analyze_photo")
def h_analyze_photo(ctx: JobContext):
    ctx.require("analyze_local")
    a = ctx.db.get(LocalAsset, ctx.payload["asset_id"])
    if not a:
        return {"missing": True}
    r, cost = media.analyze_photo_asset(ctx.db, a)
    ctx.add_cost(cost)
    return r


@handler("analyze_published_media")
def h_analyze_published(ctx: JobContext):
    ctx.require("analyze_published")
    acct = _need_account(ctx)
    m = ctx.db.get(Media, ctx.payload["media_id"])
    if not m or m.analysis_status == "done":
        return {"skipped": True}
    if m.origin == "historical" and not _idle_ok(ctx) and \
            ctx.db.query(Job.id).filter(Job.status == "queued", Job.kind == "analyze_published_media").count() > 20:
        # big historical backlog runs mostly in idle hours; recent posts still progress
        if m.timestamp and utcnow() - m.timestamp > timedelta(days=90):
            raise Blocked("historical backlog - waiting for idle hours", until_s=1800)
    client = igacct.client_for(ctx.db, acct)
    r, cost = media.analyze_published(ctx.db, m, client=client)
    ctx.add_cost(cost)
    ctx.log("Published media analysed" + (" (partial)" if r["level"] != "full" else ""), result=f"level={r['level']}",
            source="instagram_graph_api", evidence={"media_id": m.id, "note": r.get("note")})
    if m.origin == "new":
        enqueue(ctx.db, "content_dna", {}, priority=3, dedupe_key="sched:content_dna", run_after=utcnow() + timedelta(minutes=5))
    return r


@handler("edit_previews")
def h_edit_previews(ctx: JobContext):
    ctx.require("prepare_edits")
    from ..media import creative
    from ..models import EditPreview
    from pathlib import Path
    a = ctx.db.get(LocalAsset, ctx.payload["asset_id"])
    if not a or not a.analysis:
        return {"skipped": True}
    plans = creative.plan_variants(a.analysis, a.probe or {})
    made = 0
    out_dir = media._paths(a.id)["previews"]
    for p in plans:
        if ctx.db.query(EditPreview.id).filter_by(asset_id=a.id, variant=p["variant"], status="done").first():
            continue
        ep = EditPreview(asset_id=a.id, variant=p["variant"], segments=p["segments"], rationale=p["rationale"], status="running")
        ctx.db.add(ep)
        ctx.db.flush()
        try:
            res = creative.render_variant(Path(a.path), p, out_dir, a.probe or {})
            ep.output_path, ep.otio_path, ep.ffmpeg_cmd, ep.status = res["output"], res["otio"], res["ffmpeg_cmd"], "done"
            made += 1
        except Exception as e:  # noqa: BLE001
            ep.status, ep.error = "failed", str(e)[:500]
        ctx.check_cancel()
    if made:
        ctx.log("Editing previews generated", result=f"{made} non-destructive preview(s) for {a.filename}", source="ffmpeg")
    return {"previews": made}


@handler("recognize_vehicle")
def h_recognize(ctx: JobContext):
    ctx.require("analyze_local")
    from PIL import Image
    from ..media import recognition
    a = ctx.db.get(LocalAsset, ctx.payload["asset_id"])
    frames = [Image.open(c["path"]) for c in (a.covers or [])[:3]] if a else []
    rec, cost = recognition.recognize(ctx.db, frames, asset_id=a.id)
    a.recognition = rec
    a.tags = media.derive_tags(a.analysis or {}, rec, a.probe or {}, a.filename)
    ctx.add_cost(cost)
    return {"status": rec.get("status")}


@handler("captions_generate")
def h_captions(ctx: JobContext):
    ctx.require("prepare_captions")
    a = ctx.db.get(LocalAsset, ctx.payload["asset_id"]) if ctx.payload.get("asset_id") else None
    m = ctx.db.get(Media, ctx.payload["media_id"]) if ctx.payload.get("media_id") else None
    try:
        caps, cost = content.generate_captions(ctx.db, a, m)
    except BudgetExceeded as e:
        raise Blocked(str(e))
    ctx.add_cost(cost)
    return {"captions": len(caps)}


# --------------------------------------------------------------------------- intelligence
@handler("publish_next")
def h_publish_next(ctx: JobContext):
    ctx.require("recommend")
    return content.publish_next(ctx.db)


@handler("posting_times")
def h_posting_times(ctx: JobContext):
    ctx.require("recommend")
    r = growth.posting_times(ctx.db)
    return {"posts_used": r["posts_used"]}


@handler("content_dna")
def h_dna(ctx: JobContext):
    ctx.require("recommend")
    r = growth.content_dna(ctx.db)
    ctx.log("Content DNA updated", result=f"{len(r['findings'])} finding(s) from {r['posts_with_metrics']} measured posts")
    return {"findings": len(r["findings"])}


@handler("fatigue_check")
def h_fatigue(ctx: JobContext):
    ctx.require("recommend")
    return growth.fatigue_check(ctx.db)


@handler("conversion_analysis")
def h_conversion(ctx: JobContext):
    ctx.require("recommend")
    r = growth.conversion_analysis(ctx.db)
    return {"posts": len(r.get("posts", []))}


@handler("audience_requests")
def h_requests(ctx: JobContext):
    ctx.require("recommend")
    r = content.audience_requests(ctx.db)
    return {"clusters": len(r["clusters"])}


@handler("strategy_review")
def h_strategy(ctx: JobContext):
    ctx.require("update_draft_strategy")
    r = plan.strategy_review(ctx.db, ctx.agent.key)
    enqueue(ctx.db, "plan_generate", {"days": 7}, priority=3, dedupe_key="plan7")
    return r


@handler("plan_generate")
def h_plan(ctx: JobContext):
    ctx.require("update_draft_strategy")
    return plan.generate_plan(ctx.db, int(ctx.payload.get("days", 7)))


@handler("experiments_review")
def h_experiments(ctx: JobContext):
    ctx.require("recommend")
    return plan.experiments_review(ctx.db)


@handler("ideas_generate")
def h_ideas(ctx: JobContext):
    """The old template engine wrote hundreds of empty lines; ideas come from office_ideas now, each with its number."""
    ctx.require("recommend")
    enqueue(ctx.db, "office_ideas", {}, priority=3, dedupe_key="sched:office_ideas")
    return {"moved_to": "office_ideas"}


@handler("series_engine")
def h_series(ctx: JobContext):
    ctx.require("recommend")
    return plan.ideas_generate(ctx.db)


@handler("daily_brief")
def h_daily(ctx: JobContext):
    ctx.require("recommend")
    return plan.daily_brief(ctx.db)


@handler("coordinate")
def h_coordinate(ctx: JobContext):
    """Kept for old queue rows: the executive director does this now, every half hour."""
    from ..office import director
    return director.round_(ctx.db)


@handler("trends_refresh")
def h_trends(ctx: JobContext):
    ctx.require("monitor_trends")
    r = external.trends_refresh(ctx.db)
    r2 = external.events_refresh(ctx.db)
    if igacct.cap_ok(ctx.db, "audio_api") or igacct.active_account(ctx.db):
        try:
            enqueue(ctx.db, "audio_trends", {}, priority=2, dedupe_key="audio_trends")
        except Exception:  # noqa: BLE001
            pass
    return {"trends": r, "events": r2}


@handler("audio_trends")
def h_audio(ctx: JobContext):
    ctx.require("monitor_trends")
    if not igacct.active_account(ctx.db):
        return {"skipped": True}
    try:
        return external.audio_trends(ctx.db)
    except GraphError as e:
        _graph_guard(ctx, e)


@handler("competitors_refresh")
def h_competitors(ctx: JobContext):
    ctx.require("monitor_trends")
    if not igacct.active_account(ctx.db):
        return {"skipped": True}
    return external.competitors_refresh(ctx.db)


@handler("sponsor_scan")
def h_sponsor(ctx: JobContext):
    ctx.require("generate_reports")
    return external.sponsor_scan(ctx.db)


@handler("report_generate")
def h_report(ctx: JobContext):
    ctx.require("generate_reports")
    if ctx.payload.get("sponsor_id"):
        p = external.sponsor_report(ctx.db, ctx.payload["sponsor_id"], ctx.payload.get("format", "pdf"))
    else:
        p = external.monthly_report(ctx.db)
    return {"path": str(p)}


# --------------------------------------------------------------------------- publishing
@handler("publish_execute")
def h_publish(ctx: JobContext):
    from ..ig import publish
    mode = settings.get(ctx.db, "publishing.mode")
    if mode == "prepare_only":
        return {"prepare_only": True}
    out = []
    from .. import company
    for item in publish.due_items(ctx.db):
        try:
            out.append(publish.publish_item(ctx.db, item, agent_actions=set(ctx.agent.actions)))
        except policy.PolicyViolation as e:
            item.error = str(e)
            out.append({"blocked": str(e)})
        except GraphError as e:
            item.status, item.error = "failed", f"{e.kind}: {e}"
            ctx.log("Publishing failed", "failed", error=str(e), source="instagram_graph_api")
            activity.notify(ctx.db, "publish_failed", "Publishing failed", str(e)[:200], level="warning")
    company.sync_published(ctx.db)
    return {"items": out}


# --------------------------------------------------------------------------- health / cost / policy / system
def _open_failures(db, since) -> int:
    """Failed uploads that still need a look: not those he has rejected since (the video is gone) or that went up on a later try."""
    n = 0
    for p in db.query(PublishItem).filter(PublishItem.status == "failed", PublishItem.created_at >= since):
        a = db.get(LocalAsset, p.asset_id)
        later = db.query(PublishItem).filter(PublishItem.asset_id == p.asset_id, PublishItem.id > p.id).count()
        n += bool(a and Path(a.path).is_file() and not later)
    return n


@handler("health_check")
def h_health(ctx: JobContext):
    db = ctx.db
    caps = igacct.refresh_capabilities(db)
    acct = igacct.active_account(db)
    problems = []
    if acct and igacct.token_expiring_soon(acct):
        problems.append("Instagram token expires within 7 days")
        enqueue(db, "token_refresh", {}, priority=6, dedupe_key="token_refresh")
    since = utcnow() - timedelta(hours=6)
    failed = db.query(CommentAction).filter(CommentAction.status == "failed", CommentAction.executed_at >= since).count()
    if failed >= 10:
        problems.append(f"{failed} failed comment actions in 6h")
    pf = _open_failures(db, since)
    if pf:
        problems.append(f"{pf} failed publishing attempt(s)")
    neg = db.query(Comment).filter(Comment.received_at >= utcnow() - timedelta(days=2), Comment.sentiment == "negative").count()
    tot = db.query(Comment).filter(Comment.received_at >= utcnow() - timedelta(days=2), Comment.origin == "live").count()
    inferred = []
    if tot >= 20 and neg / tot > 0.3:
        inferred.append(f"negative comment share {neg}/{tot} in 48h (inferred concern)")
    if usage_state().pressure() > 0.8:
        problems.append("Meta API usage above 80% - polling slowed automatically")
    settings.set_(db, "health.last", {"verified_problems": problems, "inferred_concerns": inferred, "checked": utcnow().isoformat(),
                                      "capabilities": {c["key"]: c["status"] for c in caps}})
    for p in problems:
        activity.notify(db, "health", p, level="warning", dedupe_key=f"health:{p[:60]}", dedupe_hours=12)
    return {"problems": problems, "inferred": inferred}


@handler("capability_probe")
def h_probe(ctx: JobContext):
    return {"caps": len(igacct.refresh_capabilities(ctx.db))}


@handler("token_refresh")
def h_token(ctx: JobContext):
    from ..ig.oauth import refresh_instagram_token
    from ..security.core import secret_store
    acct = igacct.active_account(ctx.db)
    if not acct or acct.login_type != "instagram":
        return {"skipped": "page tokens from Facebook Login do not expire; nothing to refresh"}
    if acct.token_expires_at and acct.token_expires_at - utcnow() > timedelta(days=20):
        return {"skipped": "not due"}
    tok = secret_store.get(ctx.db, acct.token_secret_name)
    new, exp = refresh_instagram_token(tok, transport=igacct.TRANSPORT)
    secret_store.put(ctx.db, acct.token_secret_name, new)
    acct.token_expires_at = exp
    ctx.log("Instagram token refreshed", result=f"valid until {exp:%Y-%m-%d}")
    return {"refreshed": True}


@handler("cost_review")
def h_cost(ctx: JobContext):
    b = budget_status(ctx.db)
    if b["daily_exhausted"] or b["monthly_exhausted"]:
        activity.notify(ctx.db, "budget", "AI budget reached - expensive jobs paused",
                        "Deterministic/local work continues. Raise the limit in AI Costs if you want.", level="action",
                        dedupe_key="budget_reached", dedupe_hours=12)
    return b


@handler("policy_audit")
def h_policy(ctx: JobContext):
    from ..ig.oauth import FB_SCOPES, IG_SCOPES
    policy.assert_scopes_allowed(FB_SCOPES + IG_SCOPES)
    acct = igacct.active_account(ctx.db)
    findings = []
    if acct:
        bad = policy.FORBIDDEN_SCOPES.intersection(acct.granted_scopes or [])
        if bad:
            findings.append(f"token carries messaging scopes {sorted(bad)} - they are never used; remove them in Meta settings")
    sec = ctx.db.query(SecurityEvent).filter(SecurityEvent.ts >= utcnow() - timedelta(days=1), SecurityEvent.kind == "login_failed").count()
    if sec >= 10:
        findings.append(f"{sec} failed logins in 24h")
    ctx.log("Policy audit", "ok" if not findings else "warn", result="; ".join(findings) or "DM exclusion and autonomy matrix intact")
    return {"findings": findings}


@handler("backup")
def h_backup(ctx: JobContext):
    ctx.require("backup")
    p = backup.create_backup("auto")
    n = backup.prune(int(settings.get(ctx.db, "backup.keep")))
    ctx.log("Database backup created and verified", result=f"{p.name} (pruned {n})")
    return {"backup": p.name}


@handler("retention")
def h_retention(ctx: JobContext):
    ctx.require("backup")
    return backup.retention(ctx.db)


@handler("recover")
def h_recover(ctx: JobContext):
    ctx.require("recover_jobs")
    from .core import recover
    return {"recovered": recover(ctx.db)}


# --------------------------------------------------------------------------- video editor (studio/)
@handler("studio_analyze")
def h_studio_analyze(ctx: JobContext):
    """A small batch: most-viewed Reels first, unchanged files never analysed twice."""
    ctx.require("analyze_published")
    from ..studio import service as studio
    if ctx.db.query(Job.id).filter(Job.status == "queued", Job.priority >= 8, Job.run_after <= utcnow()).count() > 5:
        raise Blocked("comment queue busy - deferring video analysis", until_s=300)
    n = max(1, min(20, int(ctx.payload.get("limit") or 20)))
    r = studio.analyze_batch(ctx.db, n)
    from ..studio import album
    try:
        ctx.db.commit()
        r = {**r, "album": album.look_through(ctx.db)}
    except album.NoAlbum as e:                                         # the album is a better source, never a must
        r = {**r, "album": {"error": str(e)[:200]}}
    from ..studio import eye
    r = {**r, "eye": eye.exam(ctx.db)}
    if r["analysed"]:
        ctx.log("Moments analysed", result=f"{r['analysed']} video(s), {r['left']} left", source="local_file")
    return r


@handler("studio_recut")
def h_studio_recut(ctx: JobContext):
    """Up to K new drafts per run (series in turn); QC-passed ones are published only when the owner switched it on."""
    ctx.require("recommend")
    from ..studio import recut, score
    if ctx.payload.get("series"):
        side = recut.make(ctx.db, ctx.payload["series"], ctx.payload.get("car"))
        made = [side] if "id" in side else []
        out = {"made": len(made), "result": {k: side.get(k) for k in ("id", "status", "skipped", "title")}}
    else:
        score.recalibrate(ctx.db)
        k = max(0, min(10, int(settings.get(ctx.db, "studio.recuts_per_run") or 2)))
        from ..studio import factory
        out = factory.make_batch(ctx.db, min(k, factory.room()))
    return out


@contextmanager
def _signed(ctx: JobContext):
    """New edits carry the name of the employee who asked for them, so the result can be counted for him."""
    from ..studio import recut
    who = ctx.payload.get("asked_by")
    before = {s["id"] for s in recut.all_recuts()} if who else set()
    yield
    for s in recut.all_recuts() if who else []:
        if s["id"] not in before and not s.get("asked_by"):
            recut.save({**s, "asked_by": str(who)[:80]})


@handler("studio_rescue")
def h_studio_rescue(ctx: JobContext):
    """New, different edits (max 4 drafts a day) of strong Reels whose YouTube Short got almost no views."""
    ctx.require("recommend")
    from ..studio import rescue
    if ctx.db.query(Job.id).filter(Job.status == "queued", Job.priority >= 8, Job.run_after <= utcnow()).count() > 5:
        raise Blocked("comment queue busy - deferring video editing", until_s=300)
    with _signed(ctx):
        return rescue.run(ctx.db, ctx.payload.get("media_id"))


@handler("studio_queue")
def h_studio_queue(ctx: JobContext):
    """YouTube only: edits he approved (or all checked ones while his automatic switch is on), one by one at the next free time."""
    ctx.require("recommend")
    from ..studio import factory
    return factory.tick(ctx.db)


@handler("studio_daily")
def h_studio_daily(ctx: JobContext):
    """A week of finished Instagram Reels waiting for the owner. Prepares only: publishing needs his approval per video."""
    ctx.require("recommend")
    from ..ig.account import active_account, client_for
    from ..studio import daily
    acct = active_account(ctx.db)
    try:
        client = client_for(ctx.db, acct) if acct else None
    except GraphError:                       # reconnect needed: edits are still made, names come next time
        client = None
    with _signed(ctx):
        r = daily.run(ctx.db, media_id=ctx.payload.get("media_id"), client=client, acct_id=acct.ig_user_id if acct else "")
    if r.get("made") and len(daily.waiting()) < daily.KEEP:       # he rejected or approved some meanwhile: go on until the week is full
        enqueue(ctx.db, "studio_daily", {}, priority=4, dedupe_key=f"studio_daily:more:{ctx.job_id}", trigger="event")
    return r


@handler("studio_plate")
def h_studio_plate(ctx: JobContext):
    """The owner's button: hide the number plate in one video that waits for his approval."""
    from ..studio import plate
    return plate.run(ctx.db, str((ctx.payload or {}).get("rid") or ""))


@handler("studio_trials")
def h_studio_trials(ctx: JobContext):
    """Results of the running test first, then the next test for his approval. Publishes nothing."""
    ctx.require("recommend")
    from ..studio import trials
    client, _ = _office_client(ctx)
    r = trials.follow(ctx.db, client=client)
    with _signed(ctx):
        r = {**r, **trials.prepare(ctx.db, client=client)}
    if r["prepared"]:                                                  # in front of him now, not at the next review round
        from ..office import inbox
        inbox.review_new(ctx.db)
    return r


# --------------------------------------------------------------------------- the office (office/)
def _office_client(ctx: JobContext):
    from ..ig.account import active_account, client_for
    acct = active_account(ctx.db)
    try:
        return (client_for(ctx.db, acct) if acct else None), (acct.ig_user_id if acct else "")
    except GraphError:
        return None, ""


@handler("ai_local")
def h_ai_local(ctx: JobContext):
    """The free AI on this computer: engine, models, tests, one step at a time; then it only checks that it is alive."""
    ctx.require("recommend")
    from ..ai import local
    awake = local.keep_awake(ctx.db)
    return {**local.work(ctx.db), "awake": awake}


@handler("office_index")
def h_office_index(ctx: JobContext):
    ctx.require("recommend")
    from ..ai import router as ai
    from ..office import knowledge
    r = knowledge.index(ctx.db)
    ctx.db.commit()
    try:
        r["talk"] = knowledge.learn_from_talk(ctx.db)
    except ai.AIUnavailable as e:
        r["talk"] = {"waiting": str(e)[:150]}
    return r


@handler("office_chat")
def h_office_chat(ctx: JobContext):
    ctx.require("recommend")
    from ..office import brain
    r = brain.answer(ctx.db, int(ctx.payload["q"]), int(ctx.payload["a"]))
    ctx.add_cost(float(r.get("cost") or 0))
    return r


@handler("office_missions")
def h_office_missions(ctx: JobContext):
    ctx.require("recommend")
    from ..office import brain
    return brain.missions_tick(ctx.db)


@handler("office_day")
def h_office_day(ctx: JobContext):
    ctx.require("recommend")
    from ..office import brain
    r = brain.day_review(ctx.db)
    ctx.add_cost(float((r or {}).get("cost") or 0))
    return r or {"skipped": "not the end of the day yet, or already done"}


@handler("office_staff")
def h_office_staff(ctx: JobContext):
    ctx.require("recommend")
    from ..office import brain
    r = brain.staff_tick(ctx.db)
    ctx.add_cost(float(r.get("cost") or 0))
    if not r["runs"] and "WAIT:" in str(r.get("paused")):
        ctx.db.commit()
        raise Blocked(r["paused"], until_s=900)
    return r


@handler("office_lead")
def h_office_lead(ctx: JobContext):
    """Nobody asked: the company looks for what the account needs and starts it."""
    ctx.require("recommend")
    from ..office import lead
    return lead.round_(ctx.db)


@handler("office_results")
def h_office_results(ctx: JobContext):
    """How did what went out do, why, and what changes because of it."""
    ctx.require("read_analytics")
    from ..office import results
    return {**results.judge(ctx.db), "strategy": results.build_strategy(ctx.db)}


@handler("office_direct")
def h_office_direct(ctx: JobContext):
    ctx.require("recover_jobs")
    from ..office import director
    return director.round_(ctx.db)


@handler("office_learn")
def h_office_learn(ctx: JobContext):
    ctx.require("recommend")
    from ..office import memory
    return memory.learn(ctx.db)


@handler("office_library")
def h_office_library(ctx: JobContext):
    ctx.require("read_analytics")
    from ..office import research
    return research.why(ctx.db)


@handler("office_market")
def h_office_market(ctx: JobContext):
    ctx.require("monitor_trends")
    from ..office import research
    client, uid = _office_client(ctx)
    r = research.market(ctx.db, client, uid)
    if (r.get("accounts") or {}).get("added"):
        enqueue(ctx.db, "competitors_refresh", {}, priority=4, dedupe_key="sched:competitors_refresh")
    enqueue(ctx.db, "trends_refresh", {}, priority=3, dedupe_key="sched:trends_refresh")
    return r


@handler("office_ideas")
def h_office_ideas(ctx: JobContext):
    ctx.require("recommend")
    from ..office import research
    from ..office.models import Proposal, ensure
    ensure(ctx.db)
    cleaned = research.clean_ideas(ctx.db)
    open_ = ctx.db.query(Proposal).filter(Proposal.kind == "idea", Proposal.status.in_(("new", "pending"))).count()
    return {"proposed": research.content_ideas(ctx.db, room=max(0, 4 - open_)), "waiting": open_, "blocked": cleaned}


@handler("office_partners")
def h_office_partners(ctx: JobContext):
    ctx.require("recommend")
    from ..office import research
    return {"proposed": research.partner_offers(ctx.db)}


@handler("partners_scan")
def h_partners_scan(ctx: JobContext):
    """Prepares only: nothing is sent from here."""
    ctx.require("recommend")
    from ..partners import engine
    client, uid = _office_client(ctx)
    return engine.scan(ctx.db, client, uid)


@handler("partners_mail")
def h_partners_mail(ctx: JobContext):
    ctx.require("recommend")
    from ..partners import engine
    from ..partners.models import ensure
    ensure(ctx.db)
    return engine.check_mail(ctx.db)


@handler("partners_send")
def h_partners_send(ctx: JobContext):
    """Letters whose exact text he approved (engine.approve checks and records that press)."""
    ctx.require("business_commitment", owner_approved=True)
    from ..partners import engine
    return engine.send_due(ctx.db)


@handler("office_review")
def h_office_review(ctx: JobContext):
    ctx.require("recommend")
    from ..office import inbox
    return inbox.review_new(ctx.db)


@handler("studio_publish")
def h_studio_publish(ctx: JobContext):
    """Upload one QC-passed recut to YouTube (quiet: subscribers not notified). Runs when the owner pressed Publish,
    or when his studio.auto_publish_recuts switch (his standing approval for exactly this) and Autopilot are on."""
    from ..crosspost import core as xp
    from ..crosspost import youtube
    from ..studio import recut, rescue
    owner = bool(ctx.payload.get("owner"))
    if not owner and (not settings.get(ctx.db, recut.K_AUTO) or not settings.get(ctx.db, "autopilot.enabled")):
        return {"skipped": "automatic recut publishing is off"}
    if not owner and recut.published_today() >= int(settings.get(ctx.db, recut.K_PER_DAY) or 0):
        return {"skipped": "the daily number of recuts is already published"}
    if not owner:
        try:
            why = rescue.outdated(ctx.db, recut.load(str(ctx.payload.get("recut_id"))))
        except ValueError as e:
            return {"skipped": str(e)}
        if why:
            return {"skipped": why}
    if not youtube.connected(ctx.db):
        raise Blocked("YouTube is not connected", until_s=3600)
    ctx.require("publish_approved", owner_approved=True)
    try:
        return recut.publish(ctx.db, str(ctx.payload.get("recut_id")), owner=owner)
    except xp.Gate as e:
        raise Blocked(str(e), until_s=1800) from e
    except ValueError as e:
        return {"skipped": str(e)}
    except xp.NotConnected as e:
        raise Blocked(str(e), until_s=3600) from e
    except xp.PublishError as e:
        if e.retry:
            raise Retry(str(e), delay_s=e.delay_s) from e
        return {"failed": str(e)}
