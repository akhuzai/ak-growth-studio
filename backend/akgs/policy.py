"""Autonomy control matrix - enforced in backend code, not in prompts.

Every external write (likes, replies, publishing, moderation) and every Instagram API path
passes through these checks. The DM exclusion is permanent: there is no setting, API route,
agent tool or environment variable that can enable it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from sqlalchemy.orm import Session

from . import settings


class Tier(str, Enum):
    AUTO = "automatic"  # allowed after initial authorization
    CONFIGURABLE = "separately_authorized"
    APPROVAL = "specific_approval_required"
    PROHIBITED = "permanently_prohibited"


@dataclass(frozen=True)
class ActionSpec:
    key: str
    label: str
    tier: Tier
    external_write: bool
    reversible: bool | None
    setting: str | None = None  # setting that must be true (for AUTO/CONFIGURABLE)


ACTIONS: dict[str, ActionSpec] = {a.key: a for a in [
    # --- automatically allowed after initial authorization
    ActionSpec("read_analytics", "Read account analytics", Tier.AUTO, False, None, "autopilot.read_only_analysis"),
    ActionSpec("sync_media", "Synchronize available media", Tier.AUTO, False, None, "autopilot.read_only_analysis"),
    ActionSpec("analyze_published", "Analyze published content", Tier.AUTO, False, None, "autopilot.read_only_analysis"),
    ActionSpec("analyze_local", "Analyze authorized local folders", Tier.AUTO, False, None, "autopilot.read_only_analysis"),
    ActionSpec("recommend", "Generate content recommendations", Tier.AUTO, False, None),
    ActionSpec("prepare_captions", "Prepare captions", Tier.AUTO, False, None),
    ActionSpec("prepare_covers", "Prepare covers", Tier.AUTO, False, None),
    ActionSpec("prepare_edits", "Prepare editing previews", Tier.AUTO, False, None, "media.generate_edit_previews"),
    ActionSpec("update_draft_strategy", "Update draft strategies", Tier.AUTO, False, None),
    ActionSpec("learn_public_replies", "Learn from public replies", Tier.AUTO, False, None),
    ActionSpec("like_comment", "Like eligible public comments", Tier.AUTO, True, True, "comments.auto_like"),
    ActionSpec("unlike_comment", "Unlike a comment (owner request)", Tier.AUTO, True, True),
    ActionSpec("reply_comment", "Reply to safe public comments", Tier.AUTO, True, False, "comments.auto_reply"),
    ActionSpec("generate_reports", "Generate reports", Tier.AUTO, False, None),
    ActionSpec("monitor_trends", "Monitor trends", Tier.AUTO, False, None),
    ActionSpec("backup", "Perform safe backups", Tier.AUTO, False, None),
    ActionSpec("recover_jobs", "Recover routine failed jobs", Tier.AUTO, False, None),
    # --- separately configurable
    ActionSpec("publish_approved", "Publish approved media", Tier.CONFIGURABLE, True, False),
    ActionSpec("publish_autopilot", "Restricted content autopilot", Tier.CONFIGURABLE, True, False),
    ActionSpec("publish_trial_reel", "Trial Reel publishing", Tier.CONFIGURABLE, True, False, "publishing.trial_reels_allowed"),
    ActionSpec("hide_spam", "Hide obvious spam", Tier.CONFIGURABLE, True, True, "comments.moderation"),
    # --- always require specific approval (never executed autonomously)
    ActionSpec("delete_post", "Delete published content", Tier.APPROVAL, True, False),
    ActionSpec("delete_comment", "Delete a comment", Tier.APPROVAL, True, False),
    ActionSpec("block_user", "Block users", Tier.APPROVAL, True, True),
    ActionSpec("change_profile", "Change account profile", Tier.APPROVAL, True, True),
    ActionSpec("business_commitment", "Make business commitments", Tier.APPROVAL, True, False),
    ActionSpec("purchase", "Purchase subscriptions or credits", Tier.APPROVAL, True, False),
    ActionSpec("ad_spend", "Spend advertising money", Tier.APPROVAL, True, False),
    ActionSpec("new_data_provider", "Send private data to a new provider", Tier.APPROVAL, False, False),
    ActionSpec("expose_externally", "Expose local services externally", Tier.APPROVAL, False, True),
    ActionSpec("change_security", "Change security permissions", Tier.APPROVAL, False, True),
    # --- permanently prohibited
    ActionSpec("read_dm", "Access Direct Messages", Tier.PROHIBITED, False, None),
    ActionSpec("send_dm", "Send Direct Messages", Tier.PROHIBITED, True, None),
    ActionSpec("private_reply", "Send private replies to comments", Tier.PROHIBITED, True, None),
    ActionSpec("artificial_engagement", "Artificial engagement", Tier.PROHIBITED, True, None),
    ActionSpec("buy_followers", "Buying followers", Tier.PROHIBITED, True, None),
    ActionSpec("mass_follow", "Mass following or unfollowing", Tier.PROHIBITED, True, None),
    ActionSpec("spam_comments", "Spam comments", Tier.PROHIBITED, True, None),
    ActionSpec("unauthorized_access", "Unauthorized account access", Tier.PROHIBITED, False, None),
    ActionSpec("evade_restrictions", "Platform restriction evasion", Tier.PROHIBITED, False, None),
]}


class PolicyViolation(PermissionError):
    pass


class ProhibitedAction(PolicyViolation):
    pass


# --------------------------------------------------------------------------- DM exclusion
# OAuth scopes that are never requested and cause a hard failure if a token carries them
# into an autonomous write path. (They are rejected at OAuth URL construction time.)
FORBIDDEN_SCOPES = frozenset({
    "instagram_manage_messages", "instagram_business_manage_messages", "pages_messaging",
    "pages_messaging_subscriptions", "pages_messaging_phone_number", "read_page_mailboxes",
    "instagram_basic_messaging", "whatsapp_business_messaging", "page_events",
})

# Webhook fields we never subscribe to and never process.
FORBIDDEN_WEBHOOK_FIELDS = frozenset({
    "messages", "messaging_postbacks", "messaging_seen", "messaging_referral", "messaging_optins",
    "messaging_handover", "message_reactions", "message_echoes", "messaging_policy_enforcement",
    "standby", "message_edit", "messaging_account_linking", "messaging_game_plays",
})
ALLOWED_WEBHOOK_FIELDS = frozenset({"comments", "live_comments", "mentions"})

# Graph API path patterns that are never called. Checked on every request in ig.graph.
_FORBIDDEN_PATH_PATTERNS = [
    re.compile(p, re.I) for p in (
        r"(^|/)conversations(/|$|\?)",
        r"(^|/)messages(/|$|\?)",
        r"(^|/)message_attachments",
        r"(^|/)private_replies",
        r"(^|/)messenger_profile",
        r"(^|/)messaging_feature_review",
        r"(^|/)thread_owner",
        r"(^|/)pass_thread_control",
        r"(^|/)take_thread_control",
        r"(^|/)request_thread_control",
        r"(^|/)secondary_receivers",
        r"(^|/)subscribed_apps.*messag",
        r"(^|/)follows?(/|$)",  # no follow/unfollow automation
    )
]

# ("message" is NOT listed: public comment replies legitimately use POST /{comment-id}/replies?message=)
FORBIDDEN_PARAMS = frozenset({"recipient", "messaging_type", "sender_action"})


def assert_graph_path_allowed(method: str, path: str, params: dict | None = None) -> None:
    for pat in _FORBIDDEN_PATH_PATTERNS:
        if pat.search(path):
            raise ProhibitedAction(f"Blocked Graph API path (DM/messaging/follow exclusion): {method} {path}")
    if params:
        bad = FORBIDDEN_PARAMS.intersection(params.keys())
        if bad:
            raise ProhibitedAction(f"Blocked messaging parameters: {sorted(bad)}")
        fields = str(params.get("fields", ""))
        if re.search(r"\b(conversations|messages)\b", fields):
            raise ProhibitedAction("Blocked: messaging fields requested")
        sub = str(params.get("subscribed_fields", ""))
        for f in re.split(r"[,\s]+", sub):
            if f and f in FORBIDDEN_WEBHOOK_FIELDS:
                raise ProhibitedAction(f"Blocked webhook subscription to messaging field {f}")


def assert_scopes_allowed(scopes: list[str] | set[str]) -> None:
    bad = FORBIDDEN_SCOPES.intersection(s.strip() for s in scopes)
    if bad:
        raise ProhibitedAction(f"Messaging permissions are permanently excluded: {sorted(bad)}")


# --------------------------------------------------------------------------- action checks
@dataclass
class Decision:
    allowed: bool
    reason: str
    tier: Tier


def evaluate(db: Session, action: str, *, owner_approved: bool = False) -> Decision:
    spec = ACTIONS.get(action)
    if spec is None:
        return Decision(False, f"Unknown action '{action}' is denied by default", Tier.PROHIBITED)
    if spec.tier is Tier.PROHIBITED:
        return Decision(False, f"'{spec.label}' is permanently prohibited", spec.tier)
    if spec.tier is Tier.APPROVAL:
        if owner_approved:
            return Decision(True, "Specific owner approval supplied", spec.tier)
        return Decision(False, f"'{spec.label}' always requires specific owner approval", spec.tier)

    if spec.external_write and not owner_approved:
        if not settings.get(db, "autopilot.enabled"):
            return Decision(False, "AUTOPILOT is OFF (emergency stop)", spec.tier)
        if action in ("like_comment", "reply_comment", "hide_spam") and not settings.get(db, "comments.autonomous"):
            return Decision(False, "AUTONOMOUS COMMENTS is OFF", spec.tier)
        if action == "publish_approved" and settings.get(db, "publishing.mode") not in ("approved_queue", "restricted_autopilot"):
            return Decision(False, "Publishing mode is Prepare Only", spec.tier)
        if action == "publish_autopilot" and settings.get(db, "publishing.mode") != "restricted_autopilot":
            return Decision(False, "Restricted Autopilot is not enabled", spec.tier)
    if spec.setting and not settings.get(db, spec.setting):
        return Decision(False, f"Switch '{spec.setting}' is off", spec.tier)
    if not spec.external_write and spec.key in ("read_analytics", "sync_media", "analyze_published", "analyze_local"):
        # read-only analysis may continue while autopilot is off if separately enabled
        pass
    return Decision(True, "Allowed by autonomy matrix", spec.tier)


def require(db: Session, action: str, *, owner_approved: bool = False) -> None:
    d = evaluate(db, action, owner_approved=owner_approved)
    if not d.allowed:
        if d.tier is Tier.PROHIBITED:
            raise ProhibitedAction(d.reason)
        raise PolicyViolation(d.reason)


def matrix(db: Session) -> list[dict]:
    out = []
    for spec in ACTIONS.values():
        d = evaluate(db, spec.key)
        out.append({
            "key": spec.key, "label": spec.label, "tier": spec.tier.value,
            "external_write": spec.external_write, "reversible": spec.reversible,
            "setting": spec.setting, "currently_allowed": d.allowed, "reason": d.reason,
        })
    return out


# Settings an owner may change from the UI. Anything not listed is read-only.
OWNER_EDITABLE_PREFIXES = (
    "autopilot.", "comments.", "publishing.", "ig.", "ai.", "media.", "captions.", "trends.",
    "events.", "backup.", "retention.", "notifications.", "owner.", "setup.", "company.",
)

# Keys that can never be set to true by anyone (defence in depth).
_NEVER_TRUE = {"dm.enabled", "messaging.enabled", "comments.private_replies", "follow.automation"}


def validate_setting_write(key: str, value) -> None:
    if key in _NEVER_TRUE or re.search(r"(^|\.)(dm|direct_message|messag)", key, re.I):
        raise ProhibitedAction("Direct-message related settings do not exist and cannot be created")
    if not key.startswith(OWNER_EDITABLE_PREFIXES):
        raise PolicyViolation(f"Setting '{key}' is not editable")
    if key == "publishing.mode" and value not in ("prepare_only", "approved_queue", "restricted_autopilot"):
        raise PolicyViolation("Invalid publishing mode")
    if key == "ig.webhook_mode" and value not in ("polling", "relay", "direct"):
        raise PolicyViolation("Invalid webhook mode")
    if key == "comments.reply_mode" and value not in ("all", "selective"):
        raise PolicyViolation("Invalid reply mode")
    if key in NUMERIC_RANGES:
        lo, hi = NUMERIC_RANGES[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not lo <= value <= hi:
            raise PolicyViolation(f"'{key}' must be a number from {lo} to {hi}")


# Owner-editable numbers and their sane range (a negative thread limit silently stopped every reply).
NUMERIC_RANGES = {
    "comments.reply_grace_seconds": (0, 3600),
    "comments.max_replies_per_thread": (0, 20),
    "comments.max_ai_replies_per_hour": (0, 600),  # 2.0.24: owner (verified account) wants faster catch-up
    "comments.max_likes_per_hour": (0, 3000),
    "comments.max_ai_replies_per_day": (0, 10000),
    "comments.old_share": (0, 1),
    "comments.min_confidence_to_reply": (0, 1),
    "comments.live_window_hours": (1, 168),
    "ai.daily_budget_usd": (0, 100),
    "ai.monthly_budget_usd": (0, 1000),
}
