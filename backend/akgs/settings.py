"""Typed access to the settings table with safe defaults.

Permission-related keys are validated by akgs.policy on write; AI agents have no write path
to settings at all (enforced in akgs.agents).
"""
from __future__ import annotations

import copy
from typing import Any

from sqlalchemy.orm import Session

from .models import Setting

DEFAULTS: dict[str, Any] = {
    "setup.completed": False,
    "setup.prohibited_actions_confirmed": False,
    "owner.username": "Akhuzai",
    "owner.timezone": "Asia/Bahrain",
    "owner.languages": ["en", "ar", "ar-BH"],
    # Master + per-category automation switches (emergency stop = autopilot.enabled False)
    "autopilot.enabled": False,
    "autopilot.read_only_analysis": True,
    "comments.autonomous": False,
    "comments.auto_like": True,
    "comments.auto_reply": True,
    "comments.follow_up_replies": False,
    "comments.moderation": False,  # hiding obvious spam - separately authorized
    "comments.reply_grace_seconds": 30,  # was 90: owner wants replies fast  # wait for a manual owner reply before posting
    "comments.max_replies_per_thread": 2,
    "comments.max_ai_replies_per_hour": 40,
    "comments.max_likes_per_hour": 120,
    "comments.max_likes_per_day": 1000,  # a hard daily ceiling for likes (Instagram refused likes after ~4,600 in a day, 2026-12-19)
    "comments.max_ai_replies_per_day": 600,
    "comments.min_confidence_to_reply": 0.75,
    # "all": like every safe comment and reply to every comment that is not spam/abuse (owner request, 2.0.6);
    # "selective": the older behaviour (likes only for simple reactions, replies only when confident).
    "comments.reply_mode": "all",
    "comments.emoji_first": True,      # light comments (praise, jokes, greetings) get a short emoji reply; words only for questions
    "comments.like_sweep": True,       # every few minutes like recent comments that still have no like (owner's own included)
    "comments.like_sweep_days": 3650,  # all posts, newest comments first
    "comments.reply_to_emoji": True,   # emoji-only comments get a short matching reply (e.g. 🫡 -> 🫡)
    "comments.reply_to_spam": False,
    "comments.reply_to_gif": True,     # GIF/sticker comments (no text) get a like and a short emoji reply   # generic promo spam; scams/phishing are never answered
    "voice.persona": "",  # owner's knowledge base: personality, rules, decision system (Brand Voice > Knowledge)
    "comments.historical_engagement": False,  # never mass-engage old comments by default
    "comments.live_window_hours": 48,  # comments older than this at discovery are 'historical'
    "publishing.mode": "prepare_only",  # prepare_only | approved_queue | restricted_autopilot
    "publishing.trial_reels_allowed": False,
    # 2.0.46 cross-post: Reels the owner posts on Instagram -> his YouTube (Shorts) and TikTok
    "publishing.crosspost_enabled": False,
    "publishing.crosspost_since": None,            # set when switched on: only Reels posted after this go out
    "publishing.crosspost_youtube": True,
    "publishing.crosspost_tiktok": True,
    "publishing.crosspost_youtube_via": "youtube_api",   # youtube_api | upload_post
    "publishing.crosspost_tiktok_via": "tiktok_app",     # tiktok_app (to the TikTok inbox) | upload_post
    "publishing.crosspost_youtube_privacy": "public",
    "publishing.crosspost_tiktok_privacy": None,         # Upload-Post only; None = the account default
    "publishing.crosspost_tiktok_mode": "direct",        # Upload-Post only: direct | draft
    "publishing.crosspost_delay_min": 15,                # wait after the Instagram post (a chance to delete a mistake)
    "publishing.crosspost_child_hold": False,            # owner (21 Dec): upload everything; True = possible child waits for him
    "publishing.crosspost_music": "hold",                # Reels with Instagram music: hold | skip | post
    "publishing.crosspost_include_trials": False,
    "publishing.crosspost_uploadpost_user": None,
    "publishing.crosspost_youtube_channel": {},
    # long-video factory (crosspost/compile.py): themed long YouTube videos from his Reels on these Bahrain days/hour
    "publishing.youtube_long_schedule": {"days": ["tue", "fri"], "hour_bh": 18},
    "publishing.youtube_long_state": {},                 # internal: rotation position + slots already queued
    "publishing.crosspost_compilations": [],             # long-video history, newest first (last 50)
    "publishing.crosspost_tiktok_account": {},
    # 2.0.47 YouTube channel inventory + Content Resurrection (crosspost/inventory.py, revive.py)
    "publishing.youtube_revive_auto": False,          # the daily job applies proposals by itself (else: owner presses Apply)
    "publishing.youtube_revive_per_day": 20,          # videos.update per day (50 quota units each)
    "publishing.youtube_revive_min_confidence": 0.75, # only proposals with at least this evidence are written
    "publishing.youtube_playlists": True,             # one playlist per session date (long video + its Shorts)
    "publishing.youtube_playlist_ops_per_day": 60,    # playlists.insert + playlistItems.insert per day (50 units each)
    "publishing.autopilot_policy": {
        "categories": [],
        "max_per_day": 1,
        "max_per_week": 4,
        "windows": [],  # [{"dow": 0-6, "start": "19:00", "end": "22:00"}] Bahrain time
        "min_quality": 0.65,
        "require_original_audio": True,
        "allow_sponsored": False,
    },
    "ig.app_id": "",
    "ig.login_type": "facebook",  # facebook (full capability) | instagram
    "ig.graph_version": "v26.0",
    "ig.redirect_uri": "",
    "ig.webhook_mode": "polling",  # polling | relay | direct
    "sync.media_refresh": {},  # internal: cursor/done_at of the daily re-read of all post fields
    "ig.relay_url": "",
    "ig.like_endpoint_style": "user_likes",  # see API_CAPABILITIES.md - verified on first use
    "ai.providers": {
        "anthropic": {"enabled": False},
        "openai": {"enabled": False},
        "gemini": {"enabled": False},
        "ollama": {"enabled": False, "base_url": "http://127.0.0.1:11434"},
    },
    # Model routing per task. "provider:model". Empty -> deterministic/local fallback.
    "ai.routing": {
        "strategy": "anthropic:claude-opus-5-5",
        "summarization": "anthropic:claude-opus-5-5",
        "comment_classification": "anthropic:claude-haiku-5-5",
        "comment_reply": "anthropic:claude-haiku-5-5",
        "caption": "anthropic:claude-opus-5-5",
        "image_analysis": "anthropic:claude-opus-5-5",
        "chat": "anthropic:claude-opus-5-5",
    },
    # stronger model (same provider) for comments that need real reading; "" = always use the routed model
    "comments.smart_reply_model": "claude-sonnet-5-5",
    "company.auto_produce": True,  # every new video found after auto_since goes through the studio by itself
    "company.auto_since": None,  # set at first start of 2.0.27 so old library videos are not all produced
    "company.inbox_folder_id": None,
    # owner 2026-12-16: every studio caption ends with exactly this block, plus extra hashtags for the video
    "company.caption_footer": "Camera: @insta360 #insta360x6\n\nMount: @theghostmount\n\n#risingtalents #Bahrain",
    "company.extra_hashtags": 4,  # the AK Studio inbox folder; when set, only videos dropped there are auto-produced
    "comments.old_share": 0.7,  # share of the hourly reply limit old comments may use (1.0 = no room kept for new ones)
    "comments.self_sufficient": True,  # owner 2026-12-04: nothing waits for him - unknown facts end as a like
    # v3 brain (2026-12-20): context before every reply, a self-check, learning, pulse and smart like pacing
    "comments.brain": True,  # who is talking, this post right now, the whole account, approved lessons -> reply prompt
    "comments.self_check": True,  # a second careful read of every written reply before it is posted
    "comments.smart_like_pacing": True,  # spread likes evenly over the hour; slow down after an Instagram block
    "comments.like_pace": None,  # learned safe likes/hour after a block (None = the owner's own hourly limit)
    "comments.like_pace_changed_at": None,
    "comments.pause_on_negative_spike": True,  # many negative comments on one post -> no automatic replies there for 6 h
    "comments.like_guard": True,  # stop likes at the first sign of a block, and check every few likes that they land
    "comments.like_guard_every": 10,  # check after this many likes
    "comments.like_guard_stopped": None,  # set when the guard stopped likes: {"at", "reason", "evidence"}; owner resumes
    "comments.like_guard_checked_at": None,
    "comments.like_guard_last": None,
    "ai.allow_cloud_media": False,  # never send frames/thumbnails to cloud AI without consent
    "ai.allow_cloud_text": True,
    "ai.free_only": True,            # owner, 22 Dec 2026: 0 dollars - only models on his own computer (ai/local.py)
    "ai.local_replies": False,       # word replies by the local model, after he approved its samples
    "ai.local_ctx": 8192,
    "system.keep_awake": True,       # while plugged in, so the company works while he sleeps
    "ai.daily_budget_usd": 2.0,
    "ai.monthly_budget_usd": 30.0,
    "ai.agent_budgets_usd": {},  # agent -> daily budget override
    "media.idle_hours": [1, 7],  # heavy analysis preferred between 01:00 and 07:00 Bahrain
    "media.max_concurrent_analysis": 1,
    "media.proxy_height": 480,
    "media.hwaccel": "auto",
    "media.generate_edit_previews": True,
    "captions.camera_handle": "@insta360",
    "captions.mount_handle": "@theghostmount",
    "captions.fixed_hashtags": ["#risingtalents", "#Bahrain"],
    "captions.masha_allah_line": True,
    "trends.sources": [],  # [{"name":..., "url":..., "kind":"rss"}]
    "events.sources": [],  # [{"name": "BIC", "url": "...ics or rss"}]
    "backup.interval_hours": 24,
    "backup.keep": 14,
    "retention.comment_days": 365,
    "retention.activity_days": 180,
    "notifications.min_level": "action",
    # video editor (studio/): new Shorts from his best moments; publishing OFF unless he turns it on
    "studio.auto_publish_recuts": False,
    "studio.recuts_per_day": 2,
    "studio.recuts_per_run": 2,
    "studio.weights": None,
    "studio.daily_hour": None,       # Bahrain hour of the daily Instagram Reel (None = best measured window, else 19)
    "studio.daily_partners": ["drag_bah", "drag973", "theghostmount"],   # Collab invites on every daily Reel (owner)
    "studio.known_accounts": {},     # tag accounts Instagram confirmed
    "studio.learned_tags": {},       # what he changed on approval: {"tags": {brand: [...]}}
}


def get(db: Session, key: str, default: Any = None) -> Any:
    row = db.get(Setting, key)
    if row is not None:
        return row.value
    if key in DEFAULTS:
        return copy.deepcopy(DEFAULTS[key])
    return default


def set_(db: Session, key: str, value: Any) -> None:
    row = db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value=value))
    else:
        row.value = value
    db.flush()


def all_settings(db: Session) -> dict[str, Any]:
    out = copy.deepcopy(DEFAULTS)
    for row in db.query(Setting).all():
        out[row.key] = row.value
    return out


def repair(db: Session) -> list[str]:
    """At start-up: a stored number outside its allowed range (e.g. a thread limit of -8 typed before 2.0.6
    added validation) goes back to its default, so it can't silently stop replies."""
    from .policy import NUMERIC_RANGES
    fixed = []
    for key, (lo, hi) in NUMERIC_RANGES.items():
        row = db.get(Setting, key)
        if row is None:
            continue
        v = row.value
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
            row.value = copy.deepcopy(DEFAULTS.get(key))
            fixed.append(f"{key}: {v!r} -> {row.value!r}")
    # 2.0.19: the comment sweep kept pushing every post's metrics check into the future (0 posts measured per
    # sweep); measure everything that is not parked once, the normal schedule takes over after that
    if not db.get(Setting, "migrations.metrics_unstuck_2021"):
        from .models import Media
        n = 0
        for m in db.query(Media).filter(Media.is_story.is_(False)).all():
            if not (m.features or {}).get("deleted_on_instagram"):
                m.next_metrics_at = None
                n += 1
        db.add(Setting(key="migrations.metrics_unstuck_2021", value=True))
        if n:
            fixed.append(f"metrics: {n} posts queued to be measured again")
    # 2.0.22: comments that only waited for AI budget were marked "needs you" (874 of 1,133 live) - they are
    # retried by themselves now, so take them off the owner's list
    if not db.get(Setting, "migrations.budget_skips_2022"):
        from .models import Comment
        n = (db.query(Comment).filter(Comment.needs_owner.is_(True), Comment.decision_reason.like("%AI unavailable or over budget%"))
             .update({Comment.needs_owner: False}, synchronize_session=False))
        db.add(Setting(key="migrations.budget_skips_2022", value=True))
        if n:
            fixed.append(f"comments: {n} waiting for AI budget are no longer listed as needing you")
    # 2.0.27: studio starts with videos found from now on (not the whole old library)
    if not db.get(Setting, "company.auto_since"):
        from .models import utcnow
        db.add(Setting(key="company.auto_since", value=utcnow().isoformat()))
    # 2.0.23: self-sufficient mode - clear what is still listed as needing the owner (each keeps its like)
    if not db.get(Setting, "migrations.self_sufficient_2023"):
        from .models import Comment
        n = (db.query(Comment).filter(Comment.needs_owner.is_(True))
             .update({Comment.needs_owner: False}, synchronize_session=False))
        db.add(Setting(key="migrations.self_sufficient_2023", value=True))
        if n:
            fixed.append(f"comments: {n} no longer listed as needing you (self-sufficient mode)")
    # 2.0.16: 200 replies/day was below the account's ~330 comments/day, so the queue grew every day (759 waiting).
    # Stored values still at the old defaults are raised; values the owner chose are left alone.
    for key, old_v, new_v in (("comments.max_ai_replies_per_day", 200, 600), ("comments.max_ai_replies_per_hour", 30, 40)):
        row = db.get(Setting, key)
        if row is not None and row.value == old_v:
            row.value = new_v
            fixed.append(f"{key}: {old_v} -> {new_v}")
    # 2.0.12: before 2.0.9 a deleted post made every metric look "unsupported" for its whole media type,
    # so views/reach of all Reels were never asked again (Viral Radar, DNA and Reels showed N/A).
    # Core metrics are never remembered as unsupported now; drop what was learned wrongly.
    from .ig.metrics import CORE_METRICS
    for row in db.query(Setting).filter(Setting.key.like("metrics.unsupported.%")).all():
        keep = [m for m in (row.value or []) if m not in CORE_METRICS]
        if keep != (row.value or []):
            fixed.append(f"{row.key}: re-enabled {sorted(set(row.value or []) - set(keep))}")
            row.value = keep
            from .models import Media  # measure those posts again soon (deleted ones stay parked)
            for m in db.query(Media).filter(Media.is_story.is_(False)).all():
                if not (m.features or {}).get("deleted_on_instagram"):
                    m.next_metrics_at = None
    return fixed
