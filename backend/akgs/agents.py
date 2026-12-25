"""The multi-agent operating system: specialised agents with enforced boundaries.

An agent is a named principal that owns a set of job kinds (its *tools*), a set of policy
actions it may request, a daily AI budget, retry rules and execution limits. The scheduler
refuses to run a job for an agent that does not own that job kind, and JobContext.require()
refuses any policy action outside the agent's allowlist - so even a compromised prompt or a
bug in one agent cannot make it publish, reply or touch settings.

Routine work is deterministic code; AI calls are used only where reasoning is needed and
always go through akgs.ai (budget + consent + caching).
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class AgentSpec:
    key: str
    title: str
    responsibilities: str
    job_kinds: frozenset[str]
    actions: frozenset[str] = field(default_factory=frozenset)
    daily_budget_usd: float = 0.25
    max_runtime_s: int = 600
    uses_ai: bool = False


def _a(key, title, resp, jobs, actions=(), budget=0.25, runtime=600, ai=False) -> AgentSpec:
    return AgentSpec(key, title, resp, frozenset(jobs), frozenset(actions), budget, runtime, ai)


AGENTS: dict[str, AgentSpec] = {a.key: a for a in [
    _a("chief_of_staff", "AI Chief of Staff", "Coordinates agents, prioritises the queue, avoids duplicate work, builds the daily brief and decides what needs the owner.",
       ["daily_brief", "coordinate"], ["recommend", "generate_reports"], 0.30, ai=True),
    _a("ai_engineer", "AI Engineer", "Runs the free AI on this computer: installs it, tests open models on his real data, picks the best one and keeps it running.",
       ["ai_local"], ["recommend"], 0.0, runtime=3600),
    _a("central_ai", "Central AI", "Talks with the owner, understands the task, plans it, gives it to the employees, checks the results and reviews every day.",
       ["office_chat", "office_missions", "office_day", "office_lead"], ["recommend"], 1.50, runtime=900, ai=True),
    _a("chief_executive", "Executive Director", "Checks what each employee really produced, repairs failures, gives idle time to useful work, hires for proven gaps.",
       ["office_direct"], ["recommend", "recover_jobs"], 0.0),
    _a("success_analyst", "Success Analyst", "Measures over the whole library which traits go with more or fewer views, and keeps the clear ones in memory.",
       ["office_library", "office_results"], ["read_analytics", "recommend"], 0.0),
    _a("memory_keeper", "Memory Keeper", "Turns the owner's approvals, rejections and edits into lasting knowledge that the other employees use.",
       ["office_learn", "office_index"], ["recommend"], 0.0),
    _a("market_scout", "Market Scout", "Finds similar accounts through the people he works with, and the popular car videos on YouTube per country.",
       ["office_market"], ["monitor_trends", "read_analytics"], 0.0),
    _a("content_planner", "Content Planner", "Proposes what to film next, each idea from a number: audience requests, his winning cars, posts that exploded elsewhere.",
       ["office_ideas"], ["recommend"], 0.0),
    _a("partnerships", "Partnerships Manager", "Finds companies whose products he can use, proves them on their own websites, writes personal letters with his real numbers, follows the answers. Sends only a letter whose exact text the owner approved.",
       ["office_partners", "partners_scan", "partners_mail", "partners_send"], ["recommend", "business_commitment"], 0.0, runtime=1800, ai=True),
    _a("operations", "Approvals Office", "Has two colleagues check every proposal before it reaches the owner, and carries out what he approved.",
       ["office_review"], ["recommend"], 0.0),
    _a("staff", "Hired Specialists", "Runs the specialists the company hired for itself, each with its own mission, tools, rhythm and budget.",
       ["office_staff"], ["recommend"], 0.40, runtime=900, ai=True),
    _a("growth_director", "Growth Director", "Maintains the versioned strategy and 7/14/30/90-day plans from measured evidence.",
       ["strategy_review", "plan_generate"], ["update_draft_strategy", "recommend"], 0.40, ai=True),
    _a("account_auditor", "Instagram Account Auditor", "Historical discovery, incremental media sync, new-post detection, account snapshots.",
       ["ig_historical_sync", "ig_incremental_sync", "ig_media_refresh", "ig_account_snapshot", "ig_stories_sync"], ["sync_media", "read_analytics"], 0.0),
    _a("audience_intel", "Audience Intelligence Agent", "Clusters recurring public requests and audience preferences (no individual profiles).",
       ["audience_requests"], ["recommend"], 0.15, ai=True),
    _a("reels_analyst", "Reels Performance Analyst", "Captures insights checkpoints and compares posts at equal ages.",
       ["ig_media_metrics", "metrics_sweep"], ["read_analytics"], 0.0),
    _a("auto_recognition", "Automotive Recognition Agent", "Identifies vehicles with uncertainty from multiple frames; respects verified corrections.",
       ["recognize_vehicle"], ["analyze_local", "analyze_published"], 0.30, ai=True),
    _a("video_director", "Video Director", "Analyses video/audio, hooks and strongest moments; prepares non-destructive edit previews.",
       ["analyze_asset", "analyze_published_media", "edit_previews"], ["analyze_local", "analyze_published", "prepare_edits"], 0.0, runtime=3600),
    _a("studio_producer", "Studio Producer", "Runs each new video through the studio: analysis, best cut at source quality, captions, collab ideas, posting time - then one approval card. Never uploads without the owner's approval.",
       ["company_produce"], ["analyze_local", "prepare_edits", "prepare_captions", "recommend"], 0.30, runtime=3600, ai=True),
    _a("photo_analyst", "Photo Quality Analyst", "Analyses photographs: exposure, sharpness, composition, grid crop.",
       ["analyze_photo"], ["analyze_local"], 0.0),
    _a("creative_strategist", "Creative Strategist", "Turns evidence into ideas: series, follow-ups, second-wave sequels.",
       ["ideas_generate", "series_engine"], ["recommend"], 0.20, ai=True),
    _a("caption_specialist", "Caption Specialist", "Writes captions in the owner's format; avoids overused phrases.",
       ["captions_generate"], ["prepare_captions"], 0.20, ai=True),
    _a("comment_understanding", "Comment Understanding Agent", "Contextual language/intent/sentiment/risk classification of public comments.",
       ["comment_process", "brain_learn"], ["learn_public_replies"], 0.50, ai=True),
    _a("community_engagement", "Community Engagement Agent", "Executes eligible likes and safe public replies through the action queue.",
       ["comment_action_execute", "comment_sync", "comment_reconcile", "brain_pulse"], ["like_comment", "unlike_comment", "reply_comment", "hide_spam"], 0.0),
    _a("brand_voice", "Brand Voice Learning Agent", "Learns from the owner's human-authored public replies and corrections only.",
       ["voice_learn"], ["learn_public_replies"], 0.0),
    _a("trend_research", "Trend Research Agent", "Reads configured trend/audio sources and records observation dates.",
       ["trends_refresh", "audio_trends"], ["monitor_trends"], 0.10, ai=True),
    _a("competitor_research", "Competitor Research Agent", "Business Discovery on public professional accounts; content gaps.",
       ["competitors_refresh"], ["monitor_trends"], 0.10),
    _a("publishing_strategist", "Publishing Strategist", "Publish Next ranking, posting windows, approved publishing queue.",
       ["publish_next", "posting_times", "publish_execute"], ["recommend", "publish_approved", "publish_autopilot", "publish_trial_reel"], 0.10, runtime=1800),
    _a("crossposter", "Cross-poster", "Posts the Reels you publish on Instagram to your YouTube (Shorts) and TikTok.",
       ["crosspost_scan", "crosspost_upload", "crosspost_compile", "crosspost_own", "youtube_inventory", "youtube_analytics", "youtube_revive", "youtube_languages"],
       ["publish_approved", "sync_media", "read_analytics"], 0.0, runtime=10800),
    _a("editor", "Video editor", "Studies every shot of your Reels (sound peaks, launches, flybys, flames, quality) and engineers NEW vertical Shorts from the best moments of several Reels, plus different edits of strong Reels whose YouTube copy got almost no views. Original sound only; publishes only QC-passed recuts when you switch it on or press Publish.",
       ["studio_analyze", "studio_recut", "studio_rescue", "studio_queue", "studio_daily", "studio_trials", "studio_plate", "studio_publish"], ["analyze_published", "recommend", "publish_approved"], 0.0, runtime=3600),
    _a("viral_detection", "Viral Detection Agent", "Viral radar and second-wave detection with adaptive polling.",
       ["viral_radar", "video_doctor"], ["read_analytics", "recommend"], 0.0),
    _a("experimentation", "Experimentation Agent", "Proposes and evaluates experiments; separates controlled vs observational.",
       ["experiments_review"], ["recommend"], 0.10),
    _a("sponsorship_intel", "Sponsorship Intelligence Agent", "Detects verified brand tags, tracks deliverables, builds campaign reports.",
       ["sponsor_scan", "report_generate"], ["generate_reports"], 0.05),
    _a("account_health", "Account Health Agent", "Token expiry, permission changes, failure rates, engagement drops; pauses on repeated errors.",
       ["health_check", "capability_probe", "token_refresh"], ["read_analytics"], 0.0),
    _a("cost_optimizer", "Cost Optimization Agent", "Tracks AI spend vs budgets, pauses expensive jobs at the limit.",
       ["cost_review"], [], 0.0),
    _a("security_policy", "Security and Policy Agent", "Audits the autonomy matrix, DM exclusion and security events.",
       ["policy_audit"], [], 0.0),
    _a("quality_assurance", "Quality Assurance Agent", "Checks reply quality outcomes, content DNA validity, fatigue signals.",
       ["content_dna", "fatigue_check", "conversion_analysis"], ["recommend"], 0.0),
    _a("system_recovery", "System Recovery Agent", "Recovers interrupted jobs, rescans reconnected drives, backups and retention.",
       ["folder_scan", "backup", "retention", "recover"], ["backup", "recover_jobs", "analyze_local"], 0.0),
]}

KIND_TO_AGENT: dict[str, str] = {}
for _spec in AGENTS.values():
    for _k in _spec.job_kinds:
        if _k in KIND_TO_AGENT:  # pragma: no cover - configuration bug
            raise RuntimeError(f"job kind {_k} owned by two agents")
        KIND_TO_AGENT[_k] = _spec.key


def agent_for_kind(kind: str) -> AgentSpec:
    try:
        return AGENTS[KIND_TO_AGENT[kind]]
    except KeyError:
        raise KeyError(f"No agent owns job kind '{kind}'") from None
