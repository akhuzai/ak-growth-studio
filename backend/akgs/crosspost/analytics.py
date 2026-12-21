"""YouTube Analytics API v2 (2.0.47): watch time, Shorts views and subscribers of the owner's channel, and an
approximate YouTube Partner Program progress. Read-only (scope yt-analytics.readonly).

Never fabricated: a number YouTube did not give is {"value": None, "available": False, "reason": ...} and the
UI shows N/A. The Earn page in YouTube Studio is the official number (it counts only public long-form watch
time and its own Shorts-feed views); these are close to it, not the same.

Files (all in <data>/youtube/): analytics.json (1 h cache of the reports), snapshots.json (views/likes of each
video at the first refresh after 24 h, 72 h, 7 d and 30 d of age).
"""
from __future__ import annotations

import re
import time
from datetime import date, timedelta

import httpx
from sqlalchemy.orm import Session

from .. import settings
from ..models import utcnow
from . import inventory as inv_mod

REPORTS_URL = "https://youtubeanalytics.googleapis.com/v2/reports"
SCOPE = "https://www.googleapis.com/auth/yt-analytics.readonly"
CACHE_S = 3600
NEED_SCOPE = "Reconnect YouTube to allow analytics"
NOTE = "approximate - YouTube Studio Earn page is the official number"
ADS_SWITCH = date(2027, 2, 1)   # YouTube blog (Aug 2026): new ads-tier applicants from 1 Feb 2027
FAN_FUNDING = {"subscribers": 500, "public_uploads_90d": 3, "long_form_watch_hours_365d": 3000,
               "shorts_views_90d": 3_000_000}
ADS_BEFORE = {"subscribers": 1000, "long_form_watch_hours_365d": 4000, "shorts_views_90d": 10_000_000}
ADS_FROM_2027 = {"subscribers": 1000, "long_form_watch_hours_365d": 8000, "shorts_views_90d": 20_000_000}
CHECKPOINTS = (("24h", 24), ("72h", 72), ("7d", 168), ("30d", 720))


def _channel(db: Session) -> dict:
    from .core import K_YT_CHANNEL
    return settings.get(db, K_YT_CHANNEL) or {}


def can_read(db: Session) -> bool:
    return SCOPE in (_channel(db).get("scopes") or [])


def _na(reason: str) -> dict:
    return {"value": None, "available": False, "reason": reason}


def _ok(v) -> dict:
    return {"value": v, "available": True}


# --------------------------------------------------------------------------- reports
def _report(db: Session, params: dict, transport=None) -> dict:
    from . import youtube
    from .core import PublishError
    q = {"ids": "channel==MINE", **params}
    for attempt in (0, 1):
        with httpx.Client(transport=transport, timeout=30.0) as http:
            r = http.get(REPORTS_URL, params=q, headers={
                "Authorization": f"Bearer {youtube.access_token(db, transport, force_refresh=attempt == 1)}"})
        if r.status_code == 401 and attempt == 0:
            continue
        if r.status_code == 403 and "insufficient" in r.text.lower():
            raise PermissionError(NEED_SCOPE)
        if r.status_code != 200:
            raise PublishError(f"YouTube Analytics: {r.status_code} {r.text[:200]}", retry=r.status_code >= 500)
        return r.json()
    raise PublishError("YouTube refused the token", retry=False)


def _rows(j: dict) -> list[dict]:
    names = [h.get("name") for h in j.get("columnHeaders") or []]
    return [dict(zip(names, row)) for row in j.get("rows") or []]


def _kind(v) -> str:
    """creatorContentType value -> shorts | videoondemand | livestream | story | ..."""
    return re.sub(r"[^a-z]", "", str(v or "").lower())


def fetch(db: Session, transport=None, force: bool = False, today: date | None = None) -> dict:
    """The three reports, cached 1 h. Without the analytics permission nothing is read."""
    from .core import NotConnected, PublishError, TRANSPORT
    transport = transport or TRANSPORT
    cached = inv_mod.read_json("analytics.json", {})
    if not can_read(db):
        return {"available": False, "reason": NEED_SCOPE, "at": cached.get("at")}
    if cached.get("available") and not force and time.time() - float(cached.get("ts") or 0) < CACHE_S:
        return cached
    end = today or (utcnow() + inv_mod.BAHRAIN).date()
    out: dict = {"available": True, "ts": time.time(), "at": inv_mod.iso_utc(utcnow()), "end_date": end.isoformat()}
    jobs = {
        "daily_28d": {"startDate": (end - timedelta(days=27)).isoformat(), "endDate": end.isoformat(), "dimensions": "day",
                      "metrics": "views,estimatedMinutesWatched,subscribersGained,subscribersLost", "sort": "day"},
        "by_type_90d": {"startDate": (end - timedelta(days=89)).isoformat(), "endDate": end.isoformat(),
                        "dimensions": "creatorContentType", "metrics": "views"},
        "by_type_365d": {"startDate": (end - timedelta(days=364)).isoformat(), "endDate": end.isoformat(),
                         "dimensions": "creatorContentType", "metrics": "estimatedMinutesWatched"},
    }
    for key, params in jobs.items():
        try:
            out[key] = {"available": True, "rows": _rows(_report(db, params, transport)),
                        "start": params["startDate"], "end": params["endDate"]}
        except PermissionError as e:
            from .core import K_YT_CHANNEL
            ch = dict(_channel(db))
            ch["scopes"] = [s for s in (ch.get("scopes") or []) if s != SCOPE]
            settings.set_(db, K_YT_CHANNEL, ch)
            return {"available": False, "reason": str(e), "at": cached.get("at")}
        except (PublishError, NotConnected, httpx.HTTPError, ValueError) as e:
            out[key] = {"available": False, "reason": str(e)[:300]}
    d = out["daily_28d"]
    if d.get("available"):
        rows = d["rows"]
        out["totals_28d"] = {"views": sum(int(r.get("views") or 0) for r in rows),
                             "watch_hours": round(sum(float(r.get("estimatedMinutesWatched") or 0) for r in rows) / 60, 1),
                             "subscribers_net": sum(int(r.get("subscribersGained") or 0) - int(r.get("subscribersLost") or 0)
                                                    for r in rows),
                             "days": len(rows)}
    if all(out[k].get("available") for k in jobs):
        inv_mod.write_json("analytics.json", out)
    return out


def _by_type(rep: dict, metric: str, kinds: tuple[str, ...]) -> float | None:
    if not rep or not rep.get("available"):
        return None
    return sum(float(r.get(metric) or 0) for r in rep.get("rows") or [] if _kind(r.get("creatorContentType")) in kinds)


# --------------------------------------------------------------------------- YouTube Partner Program progress
def _tier(values: dict, need: dict) -> dict:
    prog, met = {}, {}
    for k, goal in need.items():
        v = values[k]
        prog[k] = {"have": v["value"], "need": goal, "available": v["available"],
                   "percent": round(100 * v["value"] / goal, 1) if v["available"] and v["value"] is not None else None}
        met[k] = (v["value"] >= goal) if v["available"] and v["value"] is not None else None
    subs = met.get("subscribers")
    path = [met.get("long_form_watch_hours_365d"), met.get("shorts_views_90d")]
    either = True if True in path else (None if None in path else False)
    parts = [subs, either] + ([met["public_uploads_90d"]] if "public_uploads_90d" in met else [])
    eligible = False if False in parts else (None if None in parts else True)
    return {"thresholds": need, "progress": prog, "eligible": eligible}


def ypp(db: Session, fetch_reports: bool = False, transport=None, today: date | None = None) -> dict:
    """Approximate progress to the fan-funding and ads tiers (from cached reports unless fetch_reports)."""
    from . import youtube
    today = today or (utcnow() + inv_mod.BAHRAIN).date()
    rep = fetch(db, transport, today=today) if fetch_reports else inv_mod.read_json("analytics.json", {})
    if not can_read(db):
        rep = {"available": False, "reason": NEED_SCOPE}
    values: dict[str, dict] = {}
    st = (_channel(db).get("stats") or {}) if youtube.connected(db) else {}
    if st.get("subscribers") is not None and not st.get("hidden_subs"):
        values["subscribers"] = _ok(int(st["subscribers"]))
    else:
        values["subscribers"] = _na("YouTube not connected" if not youtube.connected(db) else "subscriber count not read yet")
    if rep.get("available"):
        mins = _by_type(rep.get("by_type_365d"), "estimatedMinutesWatched", ("videoondemand", "livestream"))
        values["long_form_watch_hours_365d"] = _ok(round(mins / 60, 1)) if mins is not None else \
            _na((rep.get("by_type_365d") or {}).get("reason") or "not read")
        sv = _by_type(rep.get("by_type_90d"), "views", ("shorts",))
        values["shorts_views_90d"] = _ok(int(sv)) if sv is not None else \
            _na((rep.get("by_type_90d") or {}).get("reason") or "not read")
    else:
        r = rep.get("reason") or "analytics not read yet"
        values["long_form_watch_hours_365d"] = _na(r)
        values["shorts_views_90d"] = _na(r)
    inv = inv_mod.load(db)
    if inv.get("full_at"):
        lo = utcnow() - timedelta(days=90)
        n = sum(1 for v in inv.get("videos") or [] if v.get("privacy") == "public"
                and (inv_mod.parse_ts(v.get("published_at")) or lo) > lo)
        values["public_uploads_90d"] = _ok(n)
    else:
        values["public_uploads_90d"] = _na("channel inventory not read yet")
    ads_need, rule = (ADS_FROM_2027, "from 2027-02-01") if today >= ADS_SWITCH else (ADS_BEFORE, "before 2027-02-01")
    ads = _tier(values, ads_need)
    ads["rule"] = rule
    return {"note": NOTE, "analytics_available": bool(rep.get("available")), "reason": rep.get("reason"),
            "reports_at": rep.get("at"), "values": {k: {**v, "note": NOTE} for k, v in values.items()},
            "fan_funding": _tier(values, FAN_FUNDING), "ads": ads,
            "ads_rule_change": {"date": ADS_SWITCH.isoformat(), "before": ADS_BEFORE, "after": ADS_FROM_2027}}


# --------------------------------------------------------------------------- snapshots at 24h / 72h / 7d / 30d
def record_snapshots(videos: list[dict], now=None) -> int:
    """First refresh after each age: views/likes as YouTube gave them. 'available' is False when that first
    look came late (more than max(6 h, 25 %) after the age), so a late number is never shown as the 24 h value."""
    now = now or utcnow()
    data = inv_mod.read_json("snapshots.json", {"videos": {}})
    vids = data.setdefault("videos", {})
    added = 0
    for v in videos:
        pub = inv_mod.parse_ts(v.get("published_at"))
        if not pub or not v.get("id"):
            continue
        age_h = (now - pub).total_seconds() / 3600
        rec = vids.setdefault(v["id"], {})
        for name, hours in CHECKPOINTS:
            if name in rec or age_h < hours:
                continue
            on_time = age_h <= hours + max(6.0, hours * 0.25)
            rec[name] = {"views": v.get("views"), "likes": v.get("likes"), "age_h": round(age_h, 1),
                         "at": inv_mod.iso_utc(now), "available": on_time and v.get("views") is not None}
            added += 1
        if not rec:
            vids.pop(v["id"], None)
    if added:
        inv_mod.write_json("snapshots.json", data)
    return added


def snapshots(video_id: str | None = None) -> dict:
    data = inv_mod.read_json("snapshots.json", {"videos": {}})
    if video_id:
        return data.get("videos", {}).get(video_id) or {}
    return data
