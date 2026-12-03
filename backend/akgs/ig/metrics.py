"""Metric definitions. Every metric shown in the UI carries source + definition.

Names follow the Instagram Media/User Insights references (Graph API v26.0). Metrics that
are not returned for a given media item are stored with available=False and shown as N/A.
"""
from __future__ import annotations

MEDIA_METRICS: dict[str, dict] = {
    "views": {"label": "Views", "def": "Total times the media was played or displayed (Instagram).", "unique": False},
    "reach": {"label": "Reach", "def": "Unique accounts that saw the media at least once (estimated). Not additive across posts or periods.", "unique": True},
    "likes": {"label": "Likes", "def": "Likes on the media.", "unique": False},
    "comments": {"label": "Comments", "def": "Comments on the media.", "unique": False},
    "shares": {"label": "Shares", "def": "Times the media was shared.", "unique": False},
    "saved": {"label": "Saves", "def": "Unique saves of the media.", "unique": False},
    "reposts": {"label": "Reposts", "def": "Times the media was reposted (added to Insights Dec 2025).", "unique": False},
    "total_interactions": {"label": "Interactions", "def": "Likes + saves + comments + shares (minus unlikes/unsaves/deleted comments).", "unique": False},
    "ig_reels_avg_watch_time": {"label": "Avg watch time", "def": "Average time spent playing the Reel (ms).", "unique": False, "unit": "ms"},
    "ig_reels_video_view_total_time": {"label": "Total watch time", "def": "Total time the Reel was played, including replays (ms).", "unique": False, "unit": "ms"},
    "reels_skip_rate": {"label": "Skip rate", "def": "Share of initial views that skipped in the first 3 seconds. Only returned with enough views.", "unique": False, "unit": "pct"},
    "facebook_views": {"label": "Facebook views", "def": "Views from Facebook only (crossposted / recommended).", "unique": False, "cross_platform": True},
    "crossposted_views": {"label": "Crossposted views", "def": "Total plays across Instagram AND Facebook for crossposted Reels - cross-platform aggregate.", "unique": False, "cross_platform": True},
    "follows": {"label": "Follows", "def": "Accounts that followed after viewing this post (where Instagram attributes it).", "unique": False},
    "profile_visits": {"label": "Profile visits", "def": "Profile visits from this media (where supported).", "unique": False},
}

# Metrics requested per media product type. Unknown/unsupported ones come back as errors and
# are recorded as unavailable for that item - never zero.
REEL_METRICS = ["views", "reach", "likes", "comments", "shares", "saved", "total_interactions",
                "ig_reels_avg_watch_time", "ig_reels_video_view_total_time", "reels_skip_rate", "reposts"]
REEL_OPTIONAL = ["crossposted_views", "facebook_views"]
# never remembered as "unsupported" for a whole media type: one failing post must not switch them off for all
CORE_METRICS = {"views", "reach", "likes", "comments", "shares", "saved", "total_interactions"}
FEED_METRICS = ["views", "reach", "likes", "comments", "shares", "saved", "total_interactions", "follows", "profile_visits"]
STORY_METRICS = ["views", "reach", "shares", "total_interactions", "follows", "profile_visits"]

ACCOUNT_METRICS: dict[str, dict] = {
    "followers_count": {"label": "Followers", "def": "Current follower count (field on IG User). Snapshot - history only exists from when this app started recording.", "period": "snapshot"},
    "follower_count": {"label": "New followers (daily)", "def": "Accounts that started following you each day, as reported by Instagram (not net of unfollows; last 30 days only; the latest day can be filled in late).", "period": "day"},
    "reach": {"label": "Account reach", "def": "Unique accounts reached in the period. Never summed across periods.", "period": "day", "unique": True},
    "views": {"label": "Account views", "def": "Total views of content in the period.", "period": "day", "metric_type": "total_value"},
    "accounts_engaged": {"label": "Accounts engaged", "def": "Unique accounts that interacted with content in the period.", "period": "day", "metric_type": "total_value", "unique": True},
    "total_interactions": {"label": "Interactions", "def": "Interactions in the period.", "period": "day", "metric_type": "total_value"},
    "profile_links_taps": {"label": "Contact button taps", "def": "Taps on the profile's contact buttons (address, call, email, text). Not link-in-bio clicks.", "period": "day", "metric_type": "total_value"},
    "follows_and_unfollows": {"label": "Follows + unfollows", "def": "Accounts that followed you plus accounts that unfollowed you or left Instagram in the period, split by Instagram's follow_type labels.", "period": "day", "metric_type": "total_value"},
}

# Period totals requested from Instagram with exact since/until windows (stored as period="range_<N>d").
RANGE_TOTAL_DAYS = [1, 7, 14, 30]
RANGE_TOTAL_METRICS = ["views", "reach", "accounts_engaged", "total_interactions", "profile_links_taps", "follows_and_unfollows"]
# Which stored window answers each Analytics range button (None = Instagram gives no total for it).
RANGE_FOR_BUTTON = {"today": 1, "yesterday": "yesterday", "7d": 7, "14d": 14, "30d": 30, "90d": 90}
# Instagram answers at most 30 days per request. Counts (not unique people) add up exactly across windows, so 60/90
# days are the sum of 30-day windows; unique metrics (reach, accounts engaged) cannot be added - they stay N/A.
ADDITIVE_TOTALS = ["views", "total_interactions", "profile_links_taps", "follows_and_unfollows"]
LONG_TOTAL_DAYS = [90]

CHECKPOINTS_H = [1, 3, 6, 12, 24, 48, 72, 168, 720]


def checkpoint_for_age(age_h: float, tolerance: float = 0.1) -> str | None:
    """Return the checkpoint label if a snapshot taken at age_h is close enough to one."""
    for cp in CHECKPOINTS_H:
        if abs(age_h - cp) <= max(0.5, cp * tolerance):
            return f"{cp}h"
    return None
