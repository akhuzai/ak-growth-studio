"""0-100 "viral potential estimate" per moment and per video, with transparent components.

An ESTIMATE from measured signals and his own past results - never a promise of views. Each component is 0-1 or
unavailable (None, left out of the weighted mean and listed as N/A):
  hook        loudness rise + motion in the first 2 s (of the video / of the moment)
  quality     sharpness, exposure, stability
  sound       loudness peak (original sound only)
  motion      motion energy
  rarity      how rare this car is in his archive (car only from verified facts or his own caption/hashtags)
  past        Instagram views of his Reels with the same car (intel.perf) vs his median, log scale
  fit         audience fit of the moment kind, from the median views of his Reels whose strongest moment has that
              kind (needs >= 3 Reels of the kind, else N/A)
Weights: DEFAULT_WEIGHTS until recalibrate(db) fits them from his real Reels (correlation of each component with
log(views), n >= 8), stored in settings "studio.weights".
"""
from __future__ import annotations

import math
import re
from statistics import median

from sqlalchemy.orm import Session

from .. import settings
from ..models import Media

COMPONENTS = ("hook", "quality", "sound", "motion", "rarity", "past", "fit")
DEFAULT_WEIGHTS = {"hook": 0.25, "quality": 0.15, "sound": 0.2, "motion": 0.15, "rarity": 0.08, "past": 0.1, "fit": 0.07}
K_WEIGHTS = "studio.weights"
NOTE = "estimate from measured signals and your past results - not a promise of views"
HASHTAG = re.compile(r"(?<![\w&])#([\w\u0600-\u06FF]+)")


def weights(db: Session) -> dict:
    w = (settings.get(db, K_WEIGHTS) or {}).get("weights")
    return dict(w) if w else dict(DEFAULT_WEIGHTS)


def car_of(db: Session, m: Media | None) -> dict | None:
    """{'label', 'source'} from a verified fact, else his own hashtags/caption; None when unknown (never guessed)."""
    if m is None:
        return None
    from ..comments.facts import facts_for_media
    f = facts_for_media(db, m).get("car")
    if f and f.strip():
        return {"label": f.strip()[:32], "source": "verified fact"}
    from ..crosspost.cars import _label, car_from_caption, car_from_tags
    cap = m.caption or ""
    car = car_from_tags(HASHTAG.findall(cap))
    if car:
        return {"label": _label(*car), "source": "your hashtags"}
    car = car_from_caption("\n".join(HASHTAG.sub("", cap).splitlines()[:2]))
    if car:
        return {"label": _label(*car), "source": "your caption"}
    return None


def views(db: Session, m: Media) -> float | None:
    from ..intel import perf
    v = perf.latest(db, m.id, "views")
    return v if v and v > 0 else None


class Context:
    """Archive-wide facts computed once per run (car counts, views by car and by kind)."""

    def __init__(self, db: Session, rows: list[Media] | None = None):
        rows = rows if rows is not None else (db.query(Media).filter(Media.media_type == "VIDEO",
                                                                     Media.is_story.is_(False)).all())
        self.cars: dict[int, str | None] = {}
        self.views: dict[int, float | None] = {}
        self.kind: dict[int, str | None] = {}
        for m in rows:
            c = car_of(db, m)
            self.cars[m.id] = c["label"].lower() if c else None
            self.views[m.id] = views(db, m)
            mo = ((m.features or {}).get("moments") or {}).get("moments") or []
            top = max((x for x in mo if x["kind"] != "calm"), key=lambda x: x.get("strength", 0), default=None)
            self.kind[m.id] = top["kind"] if top else None
        vs = [v for v in self.views.values() if v]
        self.median_views = median(vs) if vs else None
        self.n_with_car = sum(1 for c in self.cars.values() if c)

    def rarity(self, car: str | None) -> float | None:
        if not car or not self.n_with_car:
            return None
        n = sum(1 for c in self.cars.values() if c == car.lower())
        return round(1 / max(1, n) ** 0.5, 3)

    def _rel(self, ids: list[int]) -> float | None:
        vs = [self.views[i] for i in ids if self.views.get(i)]
        if len(vs) < 1 or not self.median_views:
            return None
        r = math.log10(median(vs) / self.median_views)          # +1 = 10x his median
        return round(max(0.0, min(1.0, 0.5 + r / 2)), 3)

    def past(self, car: str | None, exclude: int | None = None) -> float | None:
        if not car:
            return None
        return self._rel([i for i, c in self.cars.items() if c == car.lower() and i != exclude])

    def fit(self, kind: str) -> float | None:
        ids = [i for i, k in self.kind.items() if k == kind]
        return self._rel(ids) if len(ids) >= 3 else None


def _quality(s: dict) -> float:
    return round((s.get("sharpness", 0) + s.get("exposure", 0) + s.get("stability", 0)) / 3, 3)


def _hook(s: dict) -> float:
    on = s.get("onset_db")
    rise = min(1.0, max(0.0, on / 15)) if on is not None else 0.0
    return round(0.5 * rise + 0.5 * min(1.0, s.get("motion", 0) * 1.5), 3)


def combine(comp: dict, w: dict) -> int:
    num = sum(w.get(k, 0) * v for k, v in comp.items() if v is not None)
    den = sum(w.get(k, 0) for k, v in comp.items() if v is not None)
    return int(round(100 * num / den)) if den else 0


def event(mo: dict) -> float:
    """How strong the thing that happens is, 0-1. A clean, calm picture of a famous car is not a strong moment."""
    if mo["kind"] == "calm":
        return 0.0
    k = float(mo.get("strength") or 0)
    if mo["kind"] == "highlight":                                # only loud compared with itself: nothing special to see
        return round(0.1 + 0.05 * min(6.0, k), 3)
    full = {"possible_flames": 14.0, "visual": 12.0, "launch": 14.0}.get(mo["kind"], 20.0)
    return round(min(1.0, 0.3 + 0.7 * k / full), 3)


def moment_score(mo: dict, *, car: str | None, ctx: Context | None, w: dict, media_id: int | None = None) -> dict:
    s = mo.get("scores") or {}
    comp = {"hook": _hook(s), "quality": _quality(s), "sound": s.get("sound"), "motion": s.get("motion"),
            "rarity": ctx.rarity(car) if ctx else None, "past": ctx.past(car, media_id) if ctx else None,
            "fit": ctx.fit(mo["kind"]) if ctx else None}
    if mo["kind"] == "calm":
        comp["hook"] = 0.0
    comp["event"] = event(mo)                                    # what happens decides, the rest breaks ties
    return {"score": int(round(70 * comp["event"] + 0.3 * combine(comp, w))), "components": comp, "note": NOTE}


def video_components(entry: dict, *, car: str | None, ctx: Context | None, media_id: int | None = None) -> dict:
    h, v = entry.get("hook") or {}, entry.get("video") or {}
    top = max((m for m in entry.get("moments", []) if m["kind"] != "calm"), key=lambda m: m.get("strength", 0), default=None)
    return {"hook": _hook(h), "quality": _quality(v), "sound": v.get("sound"), "motion": v.get("motion"),
            "rarity": ctx.rarity(car) if ctx else None, "past": ctx.past(car, media_id) if ctx else None,
            "fit": ctx.fit(top["kind"]) if ctx and top else None}


def score_entry(db: Session, entry: dict, *, m: Media | None, ctx: Context | None) -> dict:
    """Adds 'score' to each moment and a 'video_score' block to the entry (in place) and returns it."""
    w = weights(db)
    c = car_of(db, m)
    car = c["label"] if c else None
    from ..office import memory
    liked: dict = {}
    for mo in entry.get("moments", []):
        mo["estimate"] = moment_score(mo, car=car, ctx=ctx, w=w, media_id=m.id if m else None)
        if mo["kind"] != "calm":                                   # what he approves and rejects moves that sort of opening up or down
            if mo["kind"] not in liked:
                liked[mo["kind"]] = max(0.75, min(1.25, memory.weight(db, None, mo["kind"])))
            mo["estimate"]["liked"] = round(liked[mo["kind"]], 2)
            mo["estimate"]["score"] = min(100, int(round(mo["estimate"]["score"] * liked[mo["kind"]])))
    comp = video_components(entry, car=car, ctx=ctx, media_id=m.id if m else None)
    entry["video_score"] = {"score": combine(comp, w), "components": comp, "weights": w, "note": NOTE}
    entry["car"] = c
    return entry


def recalibrate(db: Session, min_n: int = 8) -> dict:
    """Fit weights from his real Reels: Pearson r of each video component with log10(views); weight = max(0.02, r)."""
    rows = db.query(Media).filter(Media.media_type == "VIDEO", Media.is_story.is_(False)).all()
    ctx = Context(db, rows)
    data = []
    for m in rows:
        e = (m.features or {}).get("moments")
        v = ctx.views.get(m.id)
        if not e or not v:
            continue
        c = car_of(db, m)
        data.append((video_components(e, car=c["label"] if c else None, ctx=ctx, media_id=m.id), math.log10(v)))
    if len(data) < min_n:
        return {"updated": False, "n": len(data), "reason": f"needs at least {min_n} analysed Reels with views"}
    r_of, w = {}, {}
    for k in COMPONENTS:
        pts = [(c[k], y) for c, y in data if c.get(k) is not None]
        if len(pts) < min_n:
            r_of[k] = None
            w[k] = DEFAULT_WEIGHTS[k]
            continue
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
        sy = math.sqrt(sum((y - my) ** 2 for y in ys))
        r = sum((x - mx) * (y - my) for x, y in pts) / (sx * sy) if sx and sy else 0.0
        r_of[k] = round(r, 3)
        w[k] = max(0.02, r)
    tot = sum(w.values())
    w = {k: round(v / tot, 3) for k, v in w.items()}
    from ..models import utcnow
    rec = {"weights": w, "r": r_of, "n": len(data), "at": utcnow().isoformat(timespec="seconds"),
           "method": "Pearson r of each component with log10(Instagram views), floored at 0.02, normalised"}
    settings.set_(db, K_WEIGHTS, rec)
    return {"updated": True, **rec}
