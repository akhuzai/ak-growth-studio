"""Viral Radar, Second Wave, best posting times, Content DNA, fatigue and follower conversion."""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from statistics import median

from sqlalchemy.orm import Session

from .. import activity, settings
from ..ig.account import active_account
from ..models import Idea, LocalAsset, Media, MetricSnapshot, Setting, utcnow
from ..comments.voice import similarity
from ..media.probe import hamming
from . import perf

BAHRAIN_OFFSET = timedelta(hours=3)


ALERT_MAX_AGE_H = 24 * 30


def _age(m: Media) -> float:
    return (utcnow() - m.timestamp).total_seconds() / 3600 if m.timestamp else 1e9


# --------------------------------------------------------------------------- viral radar
def viral_radar(db: Session) -> dict:
    acct = active_account(db)
    if not acct:
        return {"skipped": "not connected"}
    posts = [m for m in perf.reels(db, acct.id) if m.media_type in ("VIDEO", None) or m.media_product_type == "REELS"]
    results = []
    for m in posts:
        age = _age(m)
        s = perf.series(db, m.id, "views")
        if len(s) < 2:
            continue
        (a0, v0), (a1, v1) = s[-2], s[-1]
        if a1 <= a0:
            continue
        velocity = (v1 - v0) / (a1 - a0)
        # comparable posts at same age
        peers = []
        for p in posts:
            if p.id == m.id or _age(p) < age:
                continue
            pv = perf.value_at_age(db, p.id, "views", a1)
            if pv is not None:
                peers.append(pv)
        base = perf.robust(peers)
        z = perf.robust_z(v1, base)
        prev_vel = None
        if len(s) >= 3:
            (b0, w0) = s[-3]
            if a0 > b0:
                prev_vel = (v0 - w0) / (a0 - b0)
        accel = (velocity - prev_vel) if prev_vel is not None else None
        share = perf.series(db, m.id, "shares")
        share_vel = ((share[-1][1] - share[-2][1]) / max(1e-6, share[-1][0] - share[-2][0])) if len(share) >= 2 else None
        stage = classify_stage(age, z, velocity, prev_vel, base)
        mom = dict(m.momentum or {})
        hot = stage in ("early_breakout", "accelerating", "sustained_momentum", "second_wave")
        changed = mom.get("stage") != stage
        mom.update({"stage": stage, "z": round(z, 2) if z is not None else None, "velocity_vph": round(velocity, 1),
                    "acceleration": round(accel, 2) if accel is not None else None,
                    "share_velocity": round(share_vel, 2) if share_vel is not None else None,
                    "baseline_n": base.get("n", 0), "baseline_median": base.get("median"), "hot": hot,
                    "at_age_h": round(a1, 1), "updated": utcnow().isoformat()})
        m.momentum = mom
        # Owner report 18 Dec 2026: 80 of 94 momentum alerts were for posts older than 30 days
        # (up to 3.8 years). Old posts hover around the z threshold and flip stage, so only
        # recent posts (or a genuine second wave) may raise an alert or extra polling.
        alert_ok = age <= ALERT_MAX_AGE_H or stage == "second_wave"
        if hot and changed and alert_ok:
            from ..ig.sync import schedule_media
            schedule_media(m)  # increases polling (within quota stretch)
            label = stage.replace("_", " ")
            activity.log(db, "viral_detection", "Reel momentum anomaly detected", "ok", source="metric_snapshots",
                         evidence={"media_id": m.id, "stage": stage, "z": mom["z"], "velocity_vph": mom["velocity_vph"],
                                   "baseline_n": base.get("n")})
            activity.notify(db, "viral", f"Momentum: {label}",
                            f"{int(v1):,} views at {a1:.0f}h ({'%.1f' % z if z is not None else 'n/a'} robust-z vs {base.get('n', 0)} posts at the same age). "
                            "Not a guarantee of virality.", level="action", ref={"media_id": m.id},
                            dedupe_key=f"viral:{m.id}:{stage}")
            _follow_up_ideas(db, m, stage)
        results.append({"media_id": m.id, **mom})
    return {"tracked": len(results), "hot": sum(1 for r in results if r.get("hot"))}


def classify_stage(age_h: float, z: float | None, vel: float, prev_vel: float | None, base: dict) -> str:
    if z is None:
        return "insufficient_baseline"
    if age_h > 24 * 14 and prev_vel is not None and prev_vel >= 0 and vel > max(3 * prev_vel, 5):
        return "second_wave"
    if age_h <= 24 and z >= 2.5:
        return "early_breakout"
    if prev_vel is not None and vel > prev_vel * 1.3 and z >= 1.5:
        return "accelerating"
    if z >= 1.5:
        return "sustained_momentum"
    if prev_vel is not None and vel < prev_vel * 0.5 and z >= 0.5:
        return "slowing"
    if z <= -1.5:
        return "below_baseline"
    return "typical"


def _follow_up_ideas(db: Session, m: Media, stage: str) -> None:
    vehicle = ((m.tags or {}).get("vehicle") or {}).get("value")
    cat = ((m.tags or {}).get("category") or {}).get("value")
    subject = vehicle or cat or "this concept"
    matches = []
    if m.phash or vehicle:
        for a in db.query(LocalAsset).filter(LocalAsset.status == "analyzed", LocalAsset.published_media_id.is_(None)).limit(3000):
            av = ((a.tags or {}).get("vehicle") or {}).get("value")
            if (vehicle and av and vehicle.lower() == str(av).lower()) or (m.phash and a.phash and hamming(m.phash, a.phash) <= 16):
                matches.append(a.id)
    base_ideas = {
        "second_wave": [f"Follow-up to the resurging post: new angle on {subject}", f"Behind the scenes of the {subject} shoot"],
        "early_breakout": [f"Part 2 while momentum is high: {subject}", f"Engine/sound-focused cut of {subject}"],
    }.get(stage, [f"Related Reel: {subject} from a different camera angle", f"Series episode built on {subject}"])
    for title in base_ideas:
        key = f"{stage}:{m.id}:{title[:60]}"
        if not db.query(Idea.id).filter_by(dedupe_key=key).first():
            db.add(Idea(title=title, source="viral" if stage != "second_wave" else "second_wave", dedupe_key=key,
                        related_media_id=m.id, related_asset_ids=matches[:10],
                        description=f"Triggered by {stage.replace('_', ' ')} on {m.permalink or m.ig_media_id}. "
                                    f"{len(matches)} matching unpublished local clip(s).",
                        evidence={"momentum": m.momentum}))


# --------------------------------------------------------------------------- posting times
def posting_times(db: Session) -> dict:
    acct = active_account(db)
    posts = [m for m in perf.reels(db, acct.id if acct else None) if m.timestamp]
    cmp, basis = perf.comparable(db, posts)
    cells: dict[tuple[int, int], list[float]] = defaultdict(list)
    idx_vals = [v for v, _ in cmp.values()]
    med = median(idx_vals) if idx_vals else None
    for m in posts:
        if m.id not in cmp or not med:
            continue
        local = m.timestamp + BAHRAIN_OFFSET
        cells[(local.weekday(), local.hour)].append(cmp[m.id][0] / med)
    heat = [{"dow": d, "hour": h, "n": len(vals), "relative_median": round(median(vals), 2)}
            for (d, h), vals in cells.items()]
    # windows: aggregate 3-hour blocks with n >= 2
    blocks = defaultdict(list)
    for (d, h), vals in cells.items():
        blocks[(d, h // 3)].extend(vals)
    ranked = sorted(((median(v), len(v), d, b) for (d, b), v in blocks.items() if len(v) >= 2), reverse=True)
    windows = [{"dow": d, "start_hour": b * 3, "end_hour": b * 3 + 3, "relative_median": round(r, 2), "n": n,
                "confidence": perf.fmt_conf(n)} for r, n, d, b in ranked[:6]]
    # audience activity (online_followers) if Instagram provides it
    out = {"heatmap": heat, "windows": windows, "posts_used": len(idx_vals),
           "basis": perf.BASIS_TEXT[basis] + ", relative to the account median; Bahrain time (UTC+3)",
           "confidence": perf.fmt_conf(len(idx_vals)),
           "note": "Account-specific evidence only. Fewer than 2 posts in a block = not ranked." if idx_vals else
                   "No measured posts yet - no posting-time recommendation is made."}
    # best hours per kind of video (car category), when there are enough of that kind - a drift video and a
    # supercar fly-by do not need to share one best time
    by_cat: dict[str, list[tuple[int, float]]] = defaultdict(list)
    for m in posts:
        cat = ((m.tags or {}).get("category") or {})
        cat = cat.get("value") if isinstance(cat, dict) else cat
        if not cat or m.id not in cmp or not med:
            continue
        by_cat[str(cat)].append(((m.timestamp + BAHRAIN_OFFSET).hour, cmp[m.id][0] / med))
    cats = []
    for cat, vals in by_cat.items():
        if len(vals) < 6:
            continue
        blocks3: dict[int, list[float]] = defaultdict(list)
        for h, r in vals:
            blocks3[h // 3].append(r)
        best = sorted(((median(v), len(v), b) for b, v in blocks3.items() if len(v) >= 2), reverse=True)[:2]
        if best:
            cats.append({"category": cat, "posts": len(vals),
                         "best": [{"start_hour": b * 3, "end_hour": b * 3 + 3, "relative_median": round(r, 2), "n": n}
                                  for r, n, b in best]})
    out["by_category"] = sorted(cats, key=lambda c: -c["posts"])
    row = db.get(Setting, "intel.posting_times")
    if row:
        row.value = out
    else:
        db.add(Setting(key="intel.posting_times", value=out))
    return out


# --------------------------------------------------------------------------- content DNA
DNA_FEATURES = {
    "night": lambda f, t: _tv(t, "night") if _tv(t, "night") is not None else (f.get("video") or {}).get("exposure", {}).get("night_like"),
    "engine_audio": lambda f, t: (((f.get("video") or {}).get("audio") or {}).get("heuristic_classes", {}).get("engine_or_exhaust_like", 0) or 0) > 0.55 if f.get("video") else None,
    "fast_editing": lambda f, t: (f.get("video") or {}).get("editing_rhythm") in ("moderate", "fast") if f.get("video") else None,
    "strong_open_motion": lambda f, t: (((f.get("video") or {}).get("hook") or {}).get("relative_motion_0_3s", 0) or 0) >= 1.0 if f.get("video") else None,
    "short_under_15s": lambda f, t: ((f.get("video") or {}).get("duration") or 99) < 15 if f.get("video") else None,
    "loopable": lambda f, t: (f.get("video") or {}).get("loop_potential") == "high" if f.get("video") else None,
    "high_motion": lambda f, t: (f.get("video") or {}).get("motion", {}).get("intensity") in ("dynamic", "intense") if f.get("video") else None,
    "jdm": lambda f, t: _tv(t, "category") == "jdm" if _tv(t, "category") else None,
    "supercar": lambda f, t: _tv(t, "category") == "supercar" if _tv(t, "category") else None,
    "drag_racing": lambda f, t: _tv(t, "scene") == "drag_racing" if _tv(t, "scene") else None,
    "drifting": lambda f, t: _tv(t, "scene") == "drifting" if _tv(t, "scene") else None,
}


def _tv(tags, key):
    v = (tags or {}).get(key)
    return v.get("value") if isinstance(v, dict) else None


def content_dna(db: Session) -> dict:
    acct = active_account(db)
    posts = perf.reels(db, acct.id if acct else None)
    cmp, basis = perf.comparable(db, posts)
    data = []
    for m in posts:
        if m.id not in cmp:
            continue
        v, age = cmp[m.id]
        f = m.features or {}
        feats = {k: fn(f, m.tags) for k, fn in DNA_FEATURES.items()}
        cap = m.caption or ""
        feats["arabic_caption"] = any("؀" <= ch <= "ۿ" for ch in cap) if cap else None
        feats["short_caption"] = len(cap) < 80 if cap else None
        local = (m.timestamp + BAHRAIN_OFFSET) if m.timestamp else None
        feats["evening_post_18_23"] = (18 <= local.hour <= 23) if local else None
        shares = perf.companion(db, m, "shares", age)
        saves = perf.companion(db, m, "saved", age)
        reach = perf.companion(db, m, "reach", age)
        data.append({"id": m.id, "views": v, "shares": shares, "saves": saves, "reach": reach, "f": feats})
    report = []
    for feat in list(DNA_FEATURES) + ["arabic_caption", "short_caption", "evening_post_18_23"]:
        for metric in ("views", "shares", "saves"):
            yes = [d[metric] for d in data if d["f"].get(feat) is True and d[metric] is not None]
            no = [d[metric] for d in data if d["f"].get(feat) is False and d[metric] is not None]
            r = perf.bootstrap_ratio(yes, no)
            if r and r["ratio"]:
                lo, hi = r["ci90"]
                verdict = "positive association" if lo > 1.05 else "negative association" if hi < 0.95 else "no clear difference"
                report.append({"feature": feat, "metric": metric, **r, "verdict": verdict})
    report.sort(key=lambda x: -abs((x["ratio"] or 1) - 1))
    out = {"posts_with_metrics": len(data), "findings": report[:40], "generated_at": utcnow().isoformat(),
           "method": f"Median ratio (feature present / absent) of {perf.BASIS_TEXT[basis]}, 90% bootstrap CI. "
                     "Correlation only - not causation. Groups with < 3 posts are not reported.", "basis": basis,
           "status": "ok" if data else "insufficient data"}
    _store(db, "intel.content_dna", out)
    return out


# --------------------------------------------------------------------------- fatigue
def fatigue_check(db: Session, window: int = 8) -> dict:
    acct = active_account(db)
    posts = [m for m in perf.reels(db, acct.id if acct else None) if m.timestamp][:window * 3]
    recent, older = posts[:window], posts[window:]
    signals = []
    veh = [str(_tv(m.tags, "vehicle") or "").lower() for m in recent if _tv(m.tags, "vehicle")]
    for v in set(veh):
        if veh.count(v) >= 3:
            signals.append({"type": "repeated_vehicle", "value": v, "count": veh.count(v)})
    caps = [m.caption or "" for m in recent]
    sim_pairs = sum(1 for i in range(len(caps)) for j in range(i + 1, len(caps)) if caps[i] and caps[j] and similarity(caps[i], caps[j]) > 0.8)
    if sim_pairs >= 2:
        signals.append({"type": "similar_captions", "pairs": sim_pairs})
    ph = [m.phash for m in recent if m.phash]
    near = sum(1 for i in range(len(ph)) for j in range(i + 1, len(ph)) if hamming(ph[i], ph[j]) <= 12)
    if near >= 2:
        signals.append({"type": "similar_covers/openings", "pairs": near})
    # require performance evidence before calling it fatigue
    rv = [perf.performance_index(db, m)[0] for m in recent]
    ov = [perf.performance_index(db, m)[0] for m in older]
    rv, ov = [x for x in rv if x is not None], [x for x in ov if x is not None]
    trend = perf.bootstrap_ratio(rv, ov)
    declining = bool(trend and trend["ci90"][1] < 1.0)
    out = {"signals": signals, "performance_trend": trend, "fatigue_suspected": bool(signals) and declining,
           "note": ("Repetition detected AND recent posts underperform older ones (CI below 1)." if signals and declining else
                    "Repetition present but performance is not declining - a successful series is not fatigue." if signals else
                    "No meaningful repetition detected.")}
    if out["fatigue_suspected"]:
        activity.notify(db, "fatigue", "Possible content fatigue", out["note"], level="info", dedupe_key="fatigue", dedupe_hours=72)
    _store(db, "intel.fatigue", out)
    return out


# --------------------------------------------------------------------------- follower conversion
def conversion_analysis(db: Session) -> dict:
    acct = active_account(db)
    if not acct:
        return {"skipped": "not connected"}
    posts = perf.reels(db, acct.id)
    cmp, basis = perf.comparable(db, posts)
    rows = []
    for m in posts:
        if m.id not in cmp:
            continue
        v, age = cmp[m.id]
        follows = perf.companion(db, m, "follows", age)
        reach = perf.companion(db, m, "reach", age)
        shares = perf.companion(db, m, "shares", age)
        saves = perf.companion(db, m, "saved", age)
        rows.append({"media_id": m.id, "permalink": m.permalink, "views": v, "age_h": age,
                     "follows_per_1k_views": round(1000 * follows / v, 2) if follows is not None and v else None,
                     "follows_attribution": "instagram (post-level follows metric)" if follows is not None else "not provided",
                     "shares_per_reach": round(shares / reach, 4) if shares is not None and reach else None,
                     "saves_per_reach": round(saves / reach, 4) if saves is not None and reach else None})
    with_f = [r for r in rows if r["follows_per_1k_views"] is not None]
    med_v = median([r["views"] for r in rows]) if rows else None
    med_f = median([r["follows_per_1k_views"] for r in with_f]) if with_f else None
    weak = [r for r in with_f if med_v and r["views"] > 1.5 * med_v and med_f is not None and r["follows_per_1k_views"] < 0.6 * med_f]
    # account-level correlation (daily views vs daily follower change) - labelled correlation
    daily_f = {s.end_time.date(): s.value for s in db.query(MetricSnapshot).filter(
        MetricSnapshot.account_id == acct.id, MetricSnapshot.media_id.is_(None), MetricSnapshot.metric == "follower_count",
        MetricSnapshot.available.is_(True)).all() if s.end_time}
    out = {"posts": rows[:200], "basis": perf.BASIS_TEXT[basis], "weak_conversion_high_views": weak[:20], "median_follows_per_1k_views": med_f,
           "daily_follower_points": len(daily_f),
           "note": "Follows are attributed to a post only when Instagram's post-level 'follows' metric is returned; "
                   "otherwise relationships are correlations, not attribution."}
    _store(db, "intel.conversion", out)
    return out


def _store(db: Session, key: str, value) -> None:
    settings.set_(db, key, value)
