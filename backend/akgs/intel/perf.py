"""Performance helpers: equal-age comparisons, robust baselines, uncertainty.

Rules: missing values are never zero; comparisons use posts measured at similar ages;
small samples are reported as such.
"""
from __future__ import annotations

import math
import random
from statistics import median

from sqlalchemy.orm import Session

from ..models import Media, MetricSnapshot

MIN_SAMPLE = 5


def series(db: Session, media_id: int, metric: str) -> list[tuple[float, float]]:
    rows = (db.query(MetricSnapshot.age_hours, MetricSnapshot.value)
            .filter(MetricSnapshot.media_id == media_id, MetricSnapshot.metric == metric,
                    MetricSnapshot.available.is_(True), MetricSnapshot.value.isnot(None))
            .order_by(MetricSnapshot.captured_at).all())
    return [(float(a or 0), float(v)) for a, v in rows]


def latest(db: Session, media_id: int, metric: str) -> float | None:
    row = (db.query(MetricSnapshot.value).filter(MetricSnapshot.media_id == media_id, MetricSnapshot.metric == metric,
                                                 MetricSnapshot.available.is_(True), MetricSnapshot.value.isnot(None))
           .order_by(MetricSnapshot.captured_at.desc()).first())
    return float(row[0]) if row else None


def value_at_age(db: Session, media_id: int, metric: str, age_h: float, tol: float = 0.1) -> float | None:
    """Interpolate the metric at a given post age from real snapshots; None if no bracketing data.
    A lone snapshot counts only when it was taken within 10% of that age (a 33h value is not a 48h value)."""
    s = series(db, media_id, metric)
    if not s:
        return None
    before = [p for p in s if p[0] <= age_h]
    after = [p for p in s if p[0] >= age_h]
    if before and after:
        (a0, v0), (a1, v1) = before[-1], after[0]
        if a1 == a0:
            return v0
        if (a1 - a0) > max(2.0, age_h * 0.5):
            return None  # gap too large to interpolate honestly
        return v0 + (v1 - v0) * (age_h - a0) / (a1 - a0)
    near = min(s, key=lambda p: abs(p[0] - age_h))
    return near[1] if abs(near[0] - age_h) <= max(0.5, age_h * tol) else None


def robust(values: list[float]) -> dict:
    v = sorted(x for x in values if x is not None)
    if not v:
        return {"n": 0}
    med = median(v)
    mad = median([abs(x - med) for x in v]) or (0.1 * med if med else 1.0)
    return {"n": len(v), "median": med, "mad": mad, "p25": v[int(0.25 * (len(v) - 1))], "p75": v[int(0.75 * (len(v) - 1))],
            "min": v[0], "max": v[-1]}


def robust_z(x: float, stats: dict) -> float | None:
    if stats.get("n", 0) < MIN_SAMPLE:
        return None
    return (x - stats["median"]) / (1.4826 * stats["mad"] + 1e-9)


def bootstrap_ratio(a: list[float], b: list[float], iters: int = 1000, seed: int = 7) -> dict | None:
    """Median(a)/median(b) with a 90% bootstrap interval. None if either group < 3."""
    if len(a) < 3 or len(b) < 3:
        return None
    rnd = random.Random(seed)
    ratios = []
    for _ in range(iters):
        sa = [rnd.choice(a) for _ in a]
        sb = [rnd.choice(b) for _ in b]
        mb = median(sb)
        if mb > 0:
            ratios.append(median(sa) / mb)
    if not ratios:
        return None
    ratios.sort()
    mb = median(b)
    return {"ratio": round(median(a) / mb, 3) if mb else None, "ci90": [round(ratios[int(0.05 * len(ratios))], 3),
                                                                     round(ratios[int(0.95 * len(ratios)) - 1], 3)],
            "n_a": len(a), "n_b": len(b)}


def looks_like_trial(m: Media) -> bool:
    """Confirmed Trial Reel, or a reel Instagram reports as not shared to the profile feed that the owner has not
    marked as regular."""
    if m.is_trial:
        return True
    f = m.features or {}
    return m.media_product_type == "REELS" and f.get("is_shared_to_feed") is False and f.get("trial_source") != "owner_not_trial"


def reels(db: Session, account_id: int | None = None, include_trials: bool = False) -> list[Media]:
    """Posts used for baselines and recommendations. Trial Reels are shown to non-followers first, so they (and
    reels that look like trials) are left out unless asked for - mixing them would distort regular-post baselines."""
    q = db.query(Media).filter(Media.is_story.is_(False))
    if account_id:
        q = q.filter(Media.account_id == account_id)
    rows = q.order_by(Media.timestamp.desc()).all()
    return rows if include_trials else [m for m in rows if not looks_like_trial(m)]


MATURE_AGE_H = 720  # 30 days, the last checkpoint: a post's views have mostly settled by then
BASIS_TEXT = {"equal_age": "views at equal post age (72h, else 48h, else 24h)",
              "mature_30d": "lifetime views of posts that were at least 30 days old when measured "
                            "(not enough posts measured at equal age yet)"}


def mature_value(db: Session, m: Media, metric: str = "views") -> float | None:
    row = (db.query(MetricSnapshot.value).filter(MetricSnapshot.media_id == m.id, MetricSnapshot.metric == metric,
                                                 MetricSnapshot.available.is_(True), MetricSnapshot.value.isnot(None),
                                                 MetricSnapshot.age_hours >= MATURE_AGE_H)
           .order_by(MetricSnapshot.captured_at.desc()).first())
    return float(row[0]) if row else None


def comparable(db: Session, posts: list[Media], metric: str = "views") -> tuple[dict[int, tuple[float, float | None]], str]:
    """One fair basis for comparing posts, never a mix of the two: values at equal age when enough posts have
    them, else lifetime values of posts at least 30 days old (an imported history has no equal-age snapshots).
    Returns ({media_id: (value, age_h or None)}, basis)."""
    eq, mat = {}, {}
    for m in posts:
        v, age = performance_index(db, m, metric)
        if v is not None:
            eq[m.id] = (v, age)
        mv = mature_value(db, m, metric)
        if mv is not None:
            mat[m.id] = (mv, None)
    if len(eq) >= 2 * MIN_SAMPLE or len(eq) >= len(mat):
        return eq, "equal_age"
    return mat, "mature_30d"


def companion(db: Session, m: Media, metric: str, age: float | None) -> float | None:
    """A second metric on the same basis as comparable(): at the same age, or the mature lifetime value."""
    return value_at_age(db, m.id, metric, age) if age else mature_value(db, m, metric)


def performance_index(db: Session, m: Media, metric: str = "views", ages=(72, 48, 24)) -> tuple[float | None, int | None]:
    """Value at the oldest common checkpoint we can honestly read (72h, else 48h, else 24h)."""
    for a in ages:
        v = value_at_age(db, m.id, metric, a)
        if v is not None:
            return v, a
    return None, None


def fmt_conf(n: int) -> str:
    if n >= 30:
        return "high"
    if n >= 12:
        return "medium"
    if n >= MIN_SAMPLE:
        return "low"
    return "insufficient"


def pct(x: float | None) -> str:
    return "N/A" if x is None or math.isnan(x) else f"{x * 100:.0f}%"
