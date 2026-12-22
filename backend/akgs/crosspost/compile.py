"""Long-video factory v2: the owner's own Reels -> regular (long) YouTube videos, the free route to watch hours.

One run = one themed story, not a pile:
  * themes come from his own data only: a car (his hashtags/captions/verified facts), a format (flames, drag /
    launch / rolling race, sound) or a period (best of last year, best of last month, last N days);
  * clips are ranked by Instagram views (perf.latest 'views'), then likes; ordered hook first (2nd best), build up,
    best clip last; a clip used in another long video in the last 60 days is not used again (best-of-year may);
  * never deleted, trial, story or Instagram-music Reels, nor any Reel core.source_file can't give a file for;
    a possibly-child caption is left out only when the owner's child-hold switch (core.K_CHILD_HOLD) is on;
  * 8-12 min target, skipped when less than 4 min is available.

Render (FFmpeg; no music, no added sounds - only the clips' own engine sound): 1920x1080 landscape, each vertical
clip centred over the same clip scaled to cover and blurred (blur at quarter size), 30 fps, yuv420p, x264 crf 20
veryfast. Every clip becomes a segment (exact frame count, PCM audio padded to the same length); segments are joined
without re-encoding the picture and the joined audio is loudness-normalised once (EBU R128 I -14, TP -1.5, LRA 11:
measured first, then applied linearly) -> AAC 160k 48 kHz, faststart. A small lower-left label with the car name for
the first 3 s of a clip, only when his caption/hashtags/verified facts name the car (Pillow PNG + overlay).

Text: English title <= 70 chars from words his clips support ("Bahrain" only if they say it); description with a
plain intro line, chapters named from his captions (00:00 first, >= 3, each >= 10 s), "Filmed on Insta360" only if
his captions say insta360, links to the Reels used, 3 of his hashtags. Thumbnail 1280x720 JPEG from the sharpest of
8 frames of the best clip, set with thumbnails.set; a refused thumbnail never fails the video (the reason is kept).

QC before any upload (a failure = no upload, reasons kept): length within 1 s of the plan, frame size, audio,
no clip under 3 s, valid chapters, title (non-empty, no '@', no car name his data does not support).

Schedule: settings publishing.youtube_long_schedule {"days": ["tue", "fri"], "hour_bh": 18} (Bahrain time);
schedule_tick() runs from core.scan() and queues the next theme of the rotation once per slot.
History: settings publishing.crosspost_compilations (newest first, last 50).
"""
from __future__ import annotations

import copy
import json
import math
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median

from sqlalchemy.orm import Session

from .. import activity, settings
from ..config import get_config
from ..models import Fact, IGAccount, LocalAsset, Media, utcnow
from . import core as xp
from .cars import (_fits_maker, _fold, _is_car_word, _label, _same_or_part, _split_label, _tag_words,
                   car_from_caption, car_from_tags)

K_COMPILES = "publishing.crosspost_compilations"
K_SCHEDULE = "publishing.youtube_long_schedule"
K_STATE = "publishing.youtube_long_state"           # internal: {"next": rotation index, "slots": [done slot keys]}

BH = timedelta(hours=3)                              # Asia/Bahrain: UTC+3 all year (no DST)
FPS = 30
MIN_SECONDS = 240                                    # less than 4 min available -> no video
TARGET_SECONDS = 600                                 # aim for ~10 min (8-12)
MAX_SECONDS = 720
MIN_CLIP_S = 3.0
MAX_CANDIDATES = 80                                  # files looked at per theme (bounds downloads)
REUSE_DAYS = 60
HISTORY_MAX = 50
GRACE_H = 6                                          # a slot may still start this long after its time
STALE_SLOT_H = 24                                    # a scheduled run that waited longer than this is dropped
LABEL_S = 3.0
CHAPTER_MIN_S = 10.0
TITLE_MAX = 70
THUMB_SIZE = (1280, 720)
THUMB_MAX_BYTES = 2_000_000
LOUDNORM = "loudnorm=I=-14:TP=-1.5:LRA=11"
THREADS = 0                                          # x264 threads (0 = auto); tests may lower it
DAY_KEYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DEFAULT_SCHEDULE = {"days": ["tue", "fri"], "hour_bh": 18}
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")


class Busy(Exception):
    """Another long video is being made right now."""


class RenderError(Exception):
    pass


# =========================================================================== themes
@dataclass(frozen=True)
class Theme:
    key: str
    kind: str          # car | format
    label: str         # for the owner's screen only (never published)
    pattern: str = ""
    weak: str = ""     # a weaker sign (e.g. a 🔥 emoji): only fills a video up to 8 minutes


_FLAME = r"flame|\bfire\b|fiery|backfire|afterfire|spitting"
_DRAG = r"\bdrag|launch|rolling ?race|roll ?rac|rollrac|\b400 ?m\b|quarter ?mile|1/4 ?mile"
_SOUND = r"sound|🔊|symphony|\blisten|volume|\bscream|flat ?(?:6|six)\b"
THEMES: dict[str, Theme] = {t.key: t for t in (
    Theme("porsche_gt", "car", "Porsche GT3 RS / GT2 RS", r"\bgt[234] ?rs\b|\bgt[234]\b|porsche ?gt|\b911 ?gt"),
    Theme("ferrari", "car", "Ferrari (488 Pista / Challenge ...)",
          r"ferrari|\b488|\bpista\b|\bf8\b|\bf40\b|\bf50\b|\bf80\b|\bsf90\b|\b812\b|\b296\b|\bf?430\b|\b458\b|scuderia"),
    Theme("lamborghini", "car", "Lamborghini (Revuelto, Huracan ...)",
          r"lamborghini|\blambo\b|revuelto|huracan|aventador|\burus\b|\bsvj\b|\blp ?\d{3}"),
    Theme("gtr", "car", "Nissan GT-R (drag / rolling)", r"\bgt-?r\b|\bgtr ?(?:3[2-5])?\b|\br3[2-5]\b|nissan|skyline|godzilla"),
    Theme("flames", "format", "Flames", _FLAME, "🔥"),
    Theme("drag", "format", "Drag, launch and rolling races", _DRAG),
    Theme("sound", "format", "Sound", _SOUND),
    Theme("audi_r8", "car", "Audi R8", r"\br8\b|\baudi ?r8|\br8 ?v10\b|\br8v10\b"),
    Theme("supra", "car", "Toyota Supra", r"\bsupra\b|toyota ?supra|supra ?mk ?[45v]"),
    Theme("bmw_m", "car", "BMW M", r"\bbmw\b|\bbmw ?m\d?\b|\bm[2-8] ?(?:cs|csl|competition)?\b|m ?performance"),
    Theme("corvette", "car", "Corvette", r"corvette|\bc[678]\b|\bz06\b|\bzr1\b"),
)}
# owner (21 Dec): the first themes are his strongest proven content (ig_top_reels.tsv), then formats and periods
ROTATION = ["porsche_gt", "ferrari", "lamborghini", "gtr", "flames", "drag", "sound", "best_of_month",
            "best_of_last_year", "audi_r8", "supra", "bmw_m", "corvette"]
PERIOD_ALIASES = {"best_of_month": "Best of last month", "best_of_last_year": "Best of last year"}


def resolve(key: str | None, now: datetime, days: int | None = None) -> str:
    """Theme key -> concrete key ('best_of_last_year' -> 'year:2025'; no key + days -> 'recent:30')."""
    key = (key or "").strip().lower()
    bh = now + BH
    if key == "best_of_last_year":
        return f"year:{bh.year - 1}"
    if key == "best_of_month":
        prev = bh.replace(day=1) - timedelta(days=1)
        return f"month:{prev.year}-{prev.month:02d}"
    if key == "recent" or (not key and days):
        return f"recent:{max(7, min(365, int(days or 30)))}"
    return key


def valid_key(key: str) -> bool:
    if key in THEMES or key in PERIOD_ALIASES or key == "recent":
        return True
    return bool(re.fullmatch(r"year:20\d\d|month:20\d\d-(0[1-9]|1[0-2])|recent:\d{1,3}", key or ""))


def theme_label(key: str) -> str:
    if key in THEMES:
        return THEMES[key].label
    if key in PERIOD_ALIASES:
        return PERIOD_ALIASES[key]
    if key.startswith("year:"):
        return f"Best of {key[5:]}"
    if key.startswith("month:"):
        y, mo = key[6:].split("-")
        return f"Best of {MONTHS[int(mo) - 1]} {y}"
    if key.startswith("recent:"):
        return f"Best of the last {key[7:]} days"
    return key


def _kind(key: str) -> str:
    if key in THEMES:
        return THEMES[key].kind
    return "recent" if key.startswith("recent") else "period"


# =========================================================================== the clips (his data)
@dataclass
class Clip:
    m: Media
    tags: list[str]
    blob: str                      # folded caption + tags (+ readable tag words) + verified facts, for matching
    vocab: set[str]                # every word his caption/tags/facts contain (title words must be among these)
    label: str | None              # the car, only when his caption/hashtags/verified facts name it
    views: float | None
    likes: int
    bh: datetime | None            # posted, Bahrain time
    seconds: float | None = None   # known length
    path: Path | None = None
    audio: bool = True
    frames: int = 0
    tier: int = 1                  # 1 = clearly this theme, 0 = weaker sign (filler)

    @property
    def score(self) -> tuple:
        return (self.views if self.views is not None else -1.0, self.likes)

    @property
    def secs(self) -> float:
        return self.frames / FPS if self.frames else float(self.seconds or 0.0)


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9\u0600-\u06ff]+", _fold(text))


def _vocab(caption: str, tags: list[str], facts: dict) -> set[str]:
    v = set(_words(xp.HASHTAG.sub(" ", caption)))
    for t in tags:
        v.add(_fold(t))
        mk, ws = _tag_words(t)
        v.update(_words(" ".join(([mk] if mk else []) + ws)))
        v.update(_words(xp._pretty_tag(t)))
    for val in facts.values():
        v.update(_words(val))
    return v


def _verified_facts(db: Session, rows: list[Media]) -> dict[int, dict]:
    """car/location per post, with the precedence of comments.facts.facts_for_media (post > asset > tags)."""
    keys = ("car", "location")
    by_media: dict[int, dict] = {}
    for f in db.query(Fact).filter(Fact.verified.is_(True), Fact.key.in_(keys), Fact.media_id.isnot(None)):
        by_media.setdefault(f.media_id, {})[f.key] = f.value
    by_asset: dict[int, dict] = {}
    for f in db.query(Fact).filter(Fact.verified.is_(True), Fact.key.in_(keys), Fact.asset_id.isnot(None)):
        by_asset.setdefault(f.asset_id, {})[f.key] = f.value
    out = {}
    for m in rows:
        d = dict(by_media.get(m.id) or {})
        for k, v in (by_asset.get(m.local_asset_id) or {}).items() if m.local_asset_id else ():
            d.setdefault(k, v)
        for k in keys:
            t = (m.tags or {}).get(k)
            if isinstance(t, dict) and t.get("verified") and t.get("value"):
                d.setdefault(k, str(t["value"]))
        out[m.id] = d
    return out


def _known_seconds(db: Session, m: Media) -> float | None:
    d = ((m.features or {}).get("probe") or {}).get("duration")
    if d:
        return float(d)
    if m.local_asset_id:
        a = db.get(LocalAsset, m.local_asset_id)
        if a and (a.probe or {}).get("duration"):
            return float(a.probe["duration"])
    return None


def usable(db: Session, m: Media) -> tuple[bool, str]:
    if not xp.is_reel(m):
        return False, "not a Reel"
    if m.is_trial:
        return False, "trial reel"
    if xp.deleted(m):
        return False, "deleted on Instagram"
    if (m.audio_type or "").upper() == "MUSIC":
        return False, "uses Instagram music"
    if settings.get(db, xp.K_CHILD_HOLD, False) and xp.child_hold(m):
        return False, "may show a child (child hold is on)"
    return True, ""


def catalog(db: Session) -> list[Clip]:
    """Every Reel that may go into a long video, with what his own data says about it."""
    from ..intel import perf
    rows = (db.query(Media).filter(Media.media_type == "VIDEO", Media.is_story.is_(False))
            .order_by(Media.timestamp.desc()).limit(3000).all())
    rows = [m for m in rows if usable(db, m)[0]]
    facts = _verified_facts(db, rows)
    out = []
    for m in rows:
        cap = m.caption or ""
        tags = list(dict.fromkeys(xp.HASHTAG.findall(cap)))
        f = facts.get(m.id) or {}
        pretty = " ".join(" ".join(([mk] if mk else []) + ws) for mk, ws in (_tag_words(t) for t in tags))
        blob = " ".join([_fold(cap), " ".join(_fold(t) for t in tags), _fold(pretty), _fold(" ".join(f.values()))])
        if f.get("car"):
            label = _label(None, f["car"].strip())
        else:
            car = car_from_tags(tags)
            said = car_from_caption("\n".join(xp.HASHTAG.sub("", cap).splitlines()[:2]))
            if car and not car[0] and said and said[0] and said[1] and _same_or_part(car[1], said[1]):
                car = (said[0], max(car[1], said[1], key=len))      # "#488Challenge" + "Ferrari 488 Challenge ..."
            car = car or said
            label = _label(*car) if car else None
        out.append(Clip(m=m, tags=tags, blob=blob, vocab=_vocab(cap, tags, f), label=label or None,
                        views=perf.latest(db, m.id, "views"), likes=int(m.like_count or 0),
                        bh=(m.timestamp + BH) if m.timestamp else None, seconds=_known_seconds(db, m)))
    return out


def _member(c: Clip, key: str, now: datetime) -> int | None:
    """None = not in this theme; 1 = clearly in it; 0 = weaker sign (only fills up to 8 minutes)."""
    if key in THEMES:
        t = THEMES[key]
        if re.search(t.pattern, c.blob):
            return 1
        if t.weak and t.weak in c.blob:
            return 0
        return None
    if c.bh is None:
        return None
    if key.startswith("year:"):
        return 1 if c.bh.year == int(key[5:]) else None
    if key.startswith("month:"):
        y, mo = key[6:].split("-")
        return 1 if (c.bh.year, c.bh.month) == (int(y), int(mo)) else None
    if key.startswith("recent:"):
        return 1 if c.m.timestamp >= now - timedelta(days=int(key[7:])) else None
    return None


# =========================================================================== history / state
def history(db: Session) -> list[dict]:
    # a deep copy: the stored JSON must never be changed in place (an equal value would not be saved)
    return [r for r in copy.deepcopy(settings.get(db, K_COMPILES, []) or []) if isinstance(r, dict)]


def _find(db: Session, run: str) -> dict | None:
    return next((r for r in history(db) if r.get("run") == run), None)


def _record(db: Session, run: str, **kw) -> dict:
    hist = history(db)
    cur = next((r for r in hist if r.get("run") == run), None)
    if cur is None:
        cur = {"run": run}
        hist.insert(0, cur)
    cur.update(kw)
    cur["updated"] = utcnow().isoformat(timespec="seconds")
    settings.set_(db, K_COMPILES, hist[:HISTORY_MAX])
    return dict(cur)


def recently_used(db: Session, now: datetime, *, skip_run: str | None = None) -> set[int]:
    since = now - timedelta(days=REUSE_DAYS)
    used: set[int] = set()
    for r in history(db):
        if r.get("run") == skip_run or r.get("status") not in ("published", "uploading", "retrying"):
            continue
        try:
            at = datetime.fromisoformat(str(r.get("at", "")).replace("Z", ""))
        except ValueError:
            continue
        if at >= since:
            used.update(int(i) for i in r.get("clip_media_ids") or [])
    return used


def _state(db: Session) -> dict:
    st = copy.deepcopy(settings.get(db, K_STATE, {}) or {})
    st.setdefault("next", 0)
    st.setdefault("slots", [])
    return st


def get_schedule(db: Session) -> dict:
    raw = settings.get(db, K_SCHEDULE) or {}
    days = [d for d in (str(x).lower()[:3] for x in (raw.get("days") or [])) if d in DAY_KEYS]
    try:
        hour = max(0, min(23, int(raw.get("hour_bh", 18))))
    except (TypeError, ValueError):
        hour = 18
    rot = [k for k in (raw.get("rotation") or ROTATION) if valid_key(str(k)) and k != "recent"] or list(ROTATION)
    return {"days": sorted(set(days), key=DAY_KEYS.index), "hour_bh": hour,
            "enabled": raw.get("enabled", True) is not False, "rotation": rot}


# =========================================================================== plan
@dataclass
class Plan:
    theme: str
    label: str
    kind: str
    clips: list[Clip] = field(default_factory=list)       # in video order
    total: float = 0.0                                     # seconds of the clips with a known length
    unknown: int = 0                                       # preview only: clips with no known length yet
    estimate: float | None = None
    enough: bool = False
    why: str = ""
    looked_at: int = 0
    left_out: dict = field(default_factory=dict)


def order(clips: list[Clip]) -> list[Clip]:
    """Hook first (2nd best), then build up (weakest -> stronger), best clip last."""
    s = sorted(clips, key=lambda c: c.score, reverse=True)
    if len(s) < 3:
        return s[::-1]
    return [s[1]] + sorted(s[2:], key=lambda c: c.score) + [s[0]]


def _probe(path: Path) -> dict:
    from ..media import probe as P
    try:
        return P.summarize_probe(P.ffprobe(path))
    except Exception:  # noqa: BLE001
        return {}


def _skip(p: Plan, why: str) -> None:
    p.left_out[why] = p.left_out.get(why, 0) + 1


def plan(db: Session, key: str, *, now: datetime | None = None, days: int | None = None, fetch: bool = False,
         cat: list[Clip] | None = None, run: str | None = None, target: float = TARGET_SECONDS,
         min_seconds: float = MIN_SECONDS, max_seconds: float = MAX_SECONDS, client=None, transport=None) -> Plan:
    """The clips of one theme. fetch=False (preview): lengths known so far, no downloads.
    fetch=True (making the video): every clip's file comes from core.source_file and is measured."""
    now = now or utcnow()
    key = resolve(key, now, days)
    p = Plan(theme=key, label=theme_label(key), kind=_kind(key))
    if not valid_key(key):
        p.why = f"Unknown theme '{key}'"
        return p
    cat = cat if cat is not None else catalog(db)
    used = set() if key.startswith("year:") else recently_used(db, now, skip_run=run)   # best-of-year may reuse
    since = now - timedelta(days=days) if days and not key.startswith("recent:") else None
    members = []
    for c in cat:
        tier = _member(c, key, now)
        if tier is None or (since and (not c.m.timestamp or c.m.timestamp < since)):
            continue
        if c.m.id in used:
            _skip(p, "used_in_last_60_days")
            continue
        c.tier = tier
        members.append(c)
    members.sort(key=lambda c: (c.tier,) + c.score, reverse=True)
    known = [c.seconds for c in members if c.seconds]
    if not known:                                     # no length known in this theme: judge by his other Reels
        known = [c.seconds for c in cat if c.seconds]
    typical = median(known) if known else None
    picked: list[Clip] = []
    total = 0.0
    for c in members[:MAX_CANDIDATES]:
        if total >= target or len(picked) >= 120:
            break
        if c.tier == 0 and total >= min(target, max(min_seconds, 480)):
            break
        p.looked_at += 1
        if fetch:
            try:
                path, _src, _ = xp.source_file(db, c.m, client=client, transport=transport)
            except Exception:  # noqa: BLE001 - no file = left out
                _skip(p, "no_file")
                continue
            finally:
                db.commit()                           # never hold the database while fetching the next file
            pr = _probe(path)
            dur = float(pr.get("duration") or 0)
            if not pr.get("width") or dur < MIN_CLIP_S:
                _skip(p, "too_short_or_unreadable")
                continue
            c.path, c.audio, c.seconds = path, bool(pr.get("has_audio")), dur
        dur = c.seconds or None
        if dur is not None and dur < MIN_CLIP_S:
            _skip(p, "too_short_or_unreadable")
            continue
        if dur is None:
            p.unknown += 1
            c.frames = 0
            total += typical or 0.0
        else:
            frames = int(math.floor(dur * FPS))
            if total + frames / FPS > max_seconds:
                _skip(p, "would_pass_12_min")
                continue
            c.frames = frames
            total += frames / FPS
        picked.append(c)
    p.clips = order(picked)
    p.total = round(sum(c.frames for c in p.clips) / FPS, 3)
    p.estimate = round(total, 1) if (not p.unknown or typical) else None
    have = p.total if fetch else (p.estimate or 0.0)
    p.enough = have >= min_seconds and len(p.clips) >= 3
    if not p.enough:
        p.why = (f"Only {round(have)} s in {len(p.clips)} clip(s) for '{p.label}'"
                 f" - a long video needs at least {round(min_seconds / 60, 1):g} min and 3 clips")
    return p


# =========================================================================== text
_GENERIC = {"compilation", "best", "of", "the", "and", "last", "days", "clips", "top", "my", "on", "in", "at", "vs",
            "part"}
_MONTHS_LOW = {m.lower() for m in MONTHS}


def _supported(word: str, vocab: set[str]) -> bool:
    w = _fold(word)
    if not w or w in _GENERIC or w in _MONTHS_LOW or re.fullmatch(r"\d{1,4}", w):
        return True
    forms = {w}
    if len(w) > 3 and w.endswith("s"):
        forms.add(w[:-1])
    if len(w) > 4 and w.endswith("es"):
        forms.add(w[:-2])
    return bool(forms & vocab)


def unsupported_words(text: str, vocab: set[str]) -> list[str]:
    return [w for w in re.findall(r"[A-Za-z0-9\u00C0-\u024F]+", text or "") if not _supported(w, vocab)]


def _vocab_of(clips: list[Clip]) -> set[str]:
    return set().union(*(c.vocab for c in clips)) if clips else set()


def _cars(clips: list[Clip], key: str | None = None, n: int = 3) -> list[str]:
    """Distinct car names in the clips (strongest first); for a car theme only that theme's cars."""
    pat = THEMES[key].pattern if key in THEMES and THEMES[key].kind == "car" else None
    out: list[str] = []
    for c in sorted(clips, key=lambda c: c.score, reverse=True):
        if not c.label or (pat and not re.search(pat, _fold(c.label))):
            continue
        hit = next((i for i, o in enumerate(out)
                    if _same_or_part(_split_label(o)[1] or o, _split_label(c.label)[1] or c.label)
                    or _same_or_part(o, c.label)), None)                # "Ferrari" is part of "Ferrari 488 Pista"
        if hit is not None:
            if len(c.label) > len(out[hit]) and _same_or_part(out[hit], c.label):
                out[hit] = c.label                       # keep the fuller name ("GTR35" -> "Nissan GTR35")
            continue
        out.append(c.label)
        if len(out) == n:
            break
    return out


def _subject(cars: list[str]) -> tuple[str, str]:
    """(title subject, short name for the thumbnail) from his car names, e.g. ('Porsche GT2 RS & GT3 RS', 'GT2 RS'),
    ('Ferrari 488 Pista & Challenge', '488 Pista'), ('Audi R8', 'R8') - only his words, shortened, never added."""
    if not cars:
        return "", ""
    m1, r1 = _split_label(cars[0])
    if len(cars) == 1:
        return cars[0], r1 or cars[0]
    m2, r2 = _split_label(cars[1])
    if m2 and m1 and m2 != m1:
        return f"{cars[0]} & {cars[1]}", r1 or cars[0]
    mk = m1 or m2
    if mk and not (_fits_maker(mk, r1) and _fits_maker(mk, r2)):
        return f"{cars[0]} & {cars[1]}", r1 or cars[0]
    w1, w2 = r1.split(), r2.split()
    if w1 and w2 and _fold(w1[0]) == _fold(w2[0]):                    # same model family
        rest1, rest2 = " ".join(w1[1:]), " ".join(w2[1:])
        if len(w1) == 2 and len(w2) == 2:
            return " ".join(x for x in (mk, w1[0], f"{rest1} & {rest2}") if x), r1  # Corvette C7 & C8
        return " ".join(x for x in (mk, w1[0]) if x), w1[0]                    # Audi R8, Toyota Supra
    if mk and r1 and r2:
        return f"{mk} {r1} & {r2}", r1
    return f"{cars[0]} & {cars[1]}", r1 or cars[0]


def _share(clips: list[Clip], pat: str) -> float:
    return sum(1 for c in clips if re.search(pat, c.blob)) / max(1, len(clips))


def _flavor(clips: list[Clip], vocab: set[str]) -> str:
    """The format most of these clips share, in words his captions use ('Sound', 'Flames', 'Drag Races')."""
    opts = [(_share(clips, _SOUND), 0, "Sound"), (_share(clips, _FLAME), 1, "Flames"), (_share(clips, _DRAG), 2, "Drag Races")]
    for share, _i, word in sorted(opts, key=lambda o: (-o[0], o[1])):
        if share >= 0.3 and not unsupported_words(word, vocab):
            return word
    return ""


def _format_word(key: str, vocab: set[str]) -> str:
    choices = {"flames": ["Exhaust Flames", "Flames", "Fire"],
               "drag": ["Drag Races & Rolling Races", "Drag Races", "Rolling Races", "Launches", "Launch"],
               "sound": ["Sound"]}.get(key, [])
    return next((w for w in choices if not unsupported_words(w, vocab)), "")


def _period_words(key: str) -> str:
    if key.startswith("year:"):
        return f"Best of {key[5:]}"
    if key.startswith("month:"):
        y, mo = key[6:].split("-")
        return f"Best of {MONTHS[int(mo) - 1]} {y}"
    return f"Best of the Last {key[7:]} Days"


def make_title(p: Plan) -> tuple[str, str]:
    """(title, thumbnail words). Only words his clips support; 'Bahrain' only if they say it."""
    vocab = _vocab_of(p.clips)
    place = " | Bahrain" if "bahrain" in vocab else ""
    cands: list[str] = []
    thumb = ""
    if p.kind == "car":
        cars = _cars(p.clips, p.theme, 2)
        fl = _flavor(p.clips, vocab)
        subject, short = _subject(cars)
        for subj in dict.fromkeys(s for s in (subject, cars[0] if cars else "") if s):
            for f in ([fl] if fl else []) + [""]:
                core = " ".join(x for x in (subj, f, "Compilation") if x)
                cands += [core + place, core]
        brand = THEMES[p.theme].label.split()[0] if p.theme in THEMES else ""
        cands += [f"{brand} Compilation{place}", f"{brand} Compilation"] if brand else []
        first = cars[0] if cars and len(cars[0].split()) <= 3 else short
        thumb = f"{short} Sounds" if fl == "Sound" and short else f"{short} Flames" if fl == "Flames" and short else \
            (first or brand)
    elif p.kind == "format":
        fw = _format_word(p.theme, vocab)
        cars = _cars(p.clips, None, 3)
        for k in (3, 2, 1, 0):
            lst = ", ".join(cars[:k])
            core = f"{fw} Compilation" + (f" | {lst}" if lst else "") if fw else (f"{lst} Compilation" if lst else "")
            cands += [core + place, core] if core else []
        thumb = {"Drag Races & Rolling Races": "Drag Races"}.get(fw, fw)
        if p.theme == "sound" and cars:
            thumb = f"{_split_label(cars[0])[1] or cars[0]} Sounds"
    else:
        head = _period_words(p.theme)
        cars = _cars(p.clips, None, 3)
        cands += [head + (f" | {', '.join(cars[:k])}" if k else "") for k in (3, 2, 1, 0)]
        thumb = head if p.theme.startswith("year:") else head.rsplit(" ", 1)[0] if p.theme.startswith("month:") \
            else f"Best of {p.theme[7:]} Days"
    title = next((t for t in cands if t and len(t) <= TITLE_MAX and not unsupported_words(t, vocab)), "")
    words = [w for w in thumb.upper().split() if w not in ("|", "&")][:4]
    if not words or unsupported_words(" ".join(words), vocab):
        words = ["BEST", "CLIPS"]
    return title, " ".join(words)


def clip_name(c: Clip, i: int) -> str:
    """Chapter name from his caption's first line (no hashtags, no @-syntax); his car name if the line says nothing."""
    body = xp.MENTION.sub(r"\1", xp.HASHTAG.sub("", c.m.caption or ""))
    body = re.sub(r"https?://\S+", "", body)
    first = next((ln.strip() for ln in body.splitlines() if ln.strip()), "")
    first = re.sub(r"\s+", " ", first.replace("<", "").replace(">", "")).strip(" -|·•:")
    if len(first) > 60:
        first = first[:57].rstrip() + "..."
    if xp._weak(first):
        emo = "".join(xp._EMOJI.findall(first)[:2])
        if c.label:
            return f"{c.label} {emo}".strip()
        return first or f"Clip {i}"
    return first


def stamp(s: float) -> str:
    s = int(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


def chapters(clips: list[Clip]) -> list[dict]:
    """One chapter per clip; a short clip joins the chapter before, so every chapter lasts >= 10 s."""
    out: list[dict] = []
    t = 0.0
    for i, c in enumerate(clips):
        d = c.secs
        if out and out[-1]["seconds"] < CHAPTER_MIN_S:
            out[-1]["seconds"] += d
            out[-1]["clips"] += 1
        else:
            out.append({"start": t, "seconds": d, "name": clip_name(c, i + 1), "clips": 1})
        t += d
    if len(out) > 1 and out[-1]["seconds"] < CHAPTER_MIN_S:
        last = out.pop()
        out[-1]["seconds"] += last["seconds"]
        out[-1]["clips"] += last["clips"]
    return out


def _fit_bytes(head: str, links: list[str], tail: str, limit: int = 4900) -> str:
    while True:
        block = ("\n\nInstagram Reels in this video:\n" + "\n".join(links)) if links else ""
        s = head + block + tail
        if len(s.encode("utf-8")) <= limit or not links:
            return s.encode("utf-8")[:limit].decode("utf-8", "ignore")
        links = links[:-1]


def texts(db: Session, p: Plan, title_override: str | None = None) -> dict:
    title, thumb = make_title(p)
    owner = bool((title_override or "").strip())
    if owner:
        title = title_override.strip().replace("<", "").replace(">", "")[:100]
    chs = chapters(p.clips)
    n = len(p.clips)
    if p.kind == "car":
        what = _subject(_cars(p.clips, p.theme, 2))[0] or THEMES[p.theme].label.split()[0]
        intro = f"My top {n} {what} clips from Instagram in one video."
    elif p.kind == "format":
        what = (_format_word(p.theme, _vocab_of(p.clips)) or "").lower()
        intro = f"My top {n} {what + ' ' if what else ''}clips from Instagram in one video."
    elif p.theme.startswith("recent:"):
        intro = f"My top {n} Instagram clips of the last {p.theme[7:]} days in one video."
    else:
        intro = f"My top {n} Instagram clips of {_period_words(p.theme)[8:]} in one video."
    lines = [f"{stamp(c['start'])} {c['name']}" for c in chs]
    insta360 = any("insta360" in _fold(c.m.caption or "") for c in p.clips)
    counts: dict[str, int] = {}
    seen: dict[str, int] = {}
    for c in sorted(p.clips, key=lambda c: c.score, reverse=True):      # his most common tags, strongest clip first
        for t in c.tags:
            k = _fold(t)
            if k in xp._NOT_TITLE_TAGS or k in xp._GENERIC_TAGS or len(k) < 3:
                continue
            same = next((x for x in counts if _fold(x) == k), t)
            counts[same] = counts.get(same, 0) + 1
            seen.setdefault(same, len(seen))
    ranked = sorted(counts, key=lambda t: (-counts[t], seen[t]))
    hashtags: list[str] = []
    for t in ranked:                                                    # #gt3rs next to #PorscheGT3rs says it twice
        if len(hashtags) < 3 and not any(_same_or_part(t, h) for h in hashtags):
            hashtags.append(t)
    acct = db.query(IGAccount).first()
    user = (getattr(acct, "username", None) or "").strip()
    head = intro + "\n\n" + "\n".join(lines) + ("\n\nFilmed on Insta360" if insta360 else "")
    links = [c.m.permalink for c in p.clips if c.m.permalink]
    tail = (f"\n\nInstagram: https://www.instagram.com/{user}/" if user else "") + \
           ("\n\n" + " ".join(f"#{h}" for h in hashtags) if hashtags else "")
    desc = _fit_bytes(head.replace("<", "").replace(">", ""), links, tail.replace("<", "").replace(">", ""))
    tags, size = [], 0
    for t in ranked:
        if size + len(t) + 1 > 450 or len(tags) == 8:
            break
        tags.append(t)
        size += len(t) + 1
    return {"title": title, "youtube_description": desc, "tags": tags, "notify": True, "chapters": chs,
            "thumbnail_words": thumb, "hashtags": hashtags, "insta360": insta360, "owner_title": owner}


# =========================================================================== render
def _font(size: int):
    from PIL import ImageFont
    for path, idx in (("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 0), ("/System/Library/Fonts/Helvetica.ttc", 1),
                      ("/Library/Fonts/Arial Bold.ttf", 0), ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 0),
                      ("/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf", 0), ("C:/Windows/Fonts/arialbd.ttf", 0)):
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size, index=idx)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10.1
        return ImageFont.load_default()


def label_png(text: str, out: Path, height: int) -> Path:
    """A small clean label: white bold text on a dark rounded box with a thin red bar (transparent PNG)."""
    from PIL import Image, ImageDraw
    fs = max(10, round(height * 0.034))
    font = _font(fs)
    x0, y0, x1, y1 = ImageDraw.Draw(Image.new("RGBA", (4, 4))).textbbox((0, 0), text, font=font)
    padx, pady, bar = round(fs * 0.6), round(fs * 0.4), max(2, round(fs * 0.16))
    w, h = (x1 - x0) + 2 * padx + bar, (y1 - y0) + 2 * pady
    w, h = w + w % 2, h + h % 2
    from PIL import ImageChops
    img = Image.new("RGBA", (w, h), (10, 10, 12, 165))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, bar - 1, h - 1), fill=(225, 6, 0, 255))
    d.text((bar + padx - x0, pady - y0), text, font=font, fill=(255, 255, 255, 255))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=max(2, round(fs * 0.22)), fill=255)
    img.putalpha(ImageChops.multiply(img.getchannel("A"), mask))
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return out


def _even(x: float) -> int:
    n = max(2, int(round(x)))
    return n - n % 2


def _ff(cmd: list[str], timeout: int) -> subprocess.CompletedProcess:
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        raise RenderError(f"FFmpeg took too long ({timeout} s)") from e
    if r.returncode != 0:
        raise RenderError(f"FFmpeg failed: {r.stderr.decode(errors='ignore')[-400:]}")
    return r


def _segment(c: Clip, out: Path, width: int, height: int, label: Path | None) -> None:
    from ..media.probe import ffmpeg_bin
    n = c.frames
    samples = n * 48000 // FPS
    bw, bh = _even(width / 4), _even(height / 4)          # blur at quarter size, then scaled up
    lr = max(1, bh // 12)
    cr = max(1, lr // 2)
    cmd = [ffmpeg_bin(), "-v", "error", "-y", "-i", str(c.path)]
    idx, lab_in = 1, None
    if label:
        cmd += ["-loop", "1", "-framerate", str(FPS), "-t", f"{min(LABEL_S, n / FPS):.3f}", "-i", str(label)]
        lab_in, idx = idx, idx + 1
    if c.audio:
        a_src = "[0:a:0]"
    else:
        cmd += ["-f", "lavfi", "-t", f"{n / FPS + 0.5:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
        a_src = f"[{idx}:a]"
    v = (f"[0:v:0]fps={FPS},setsar=1,split=2[f][b];"
         f"[b]scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},"
         f"boxblur=luma_radius={lr}:luma_power=2:chroma_radius={cr}:chroma_power=2,scale={width}:{height},setsar=1[bg];"
         f"[f]scale={width}:{height}:force_original_aspect_ratio=decrease,setsar=1[fg];"
         f"[bg][fg]overlay=(W-w)/2:(H-h)/2[c0];")
    last = "[c0]"
    if lab_in is not None:
        x, y = max(2, round(width * 0.035)), f"H-h-{max(2, round(height * 0.07))}"
        fade_out = max(0.0, min(LABEL_S, n / FPS) - 0.4)
        v += (f"[{lab_in}:v]format=rgba,fade=t=in:st=0:d=0.25:alpha=1,fade=t=out:st={fade_out:.2f}:d=0.4:alpha=1[lb];"
              f"[c0][lb]overlay=x={x}:y={y}:eof_action=pass[c1];")
        last = "[c1]"
    v += f"{last}tpad=stop_mode=clone:stop_duration=3,trim=end_frame={n},setpts=PTS-STARTPTS,format=yuv420p[v]"
    a = (f"{a_src}aresample=48000,aformat=sample_fmts=s16:channel_layouts=stereo,apad,"
         f"atrim=end_sample={samples},asetpts=PTS-STARTPTS[a]")
    cmd += ["-filter_complex", f"{v};{a}", "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS), "-g", str(2 * FPS), "-c:a", "pcm_s16le"]
    if THREADS:
        cmd += ["-threads", str(THREADS)]
    _ff(cmd + ["-f", "mov", str(out)], 1800)


def _measure(lst: Path) -> dict | None:
    from ..media.probe import ffmpeg_bin
    try:
        r = subprocess.run([ffmpeg_bin(), "-hide_banner", "-nostats", "-f", "concat", "-safe", "0", "-i", str(lst),
                            "-map", "0:a:0", "-af", LOUDNORM + ":print_format=json", "-f", "null", "-"],
                           capture_output=True, timeout=1800)
    except subprocess.TimeoutExpired:
        return None
    m = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr.decode(errors="ignore"))
    if r.returncode != 0 or not m:
        return None
    try:
        d = json.loads(m[-1])
        vals = {k: float(d[k]) for k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")}
    except (ValueError, KeyError):
        return None
    return vals if all(math.isfinite(v) for v in vals.values()) else None


def render(clips: list[Clip], out: Path, work: Path, width: int = 1920, height: int = 1080) -> dict:
    """Segments (exact length, label PNG overlay) -> one MP4: picture copied, joined audio loudness-normalised once."""
    from ..media.probe import ffmpeg_bin
    work.mkdir(parents=True, exist_ok=True)
    segs, labels = [], []
    for i, c in enumerate(clips):
        lab = label_png(c.label, work / f"label_{i:03d}.png", height) if c.label else None
        if lab:
            labels.append(lab.name)
        seg = work / f"seg_{i:03d}.mov"
        _segment(c, seg, width, height, lab)
        segs.append(seg)
    lst = work / "list.txt"
    lst.write_text("".join("file '" + str(s.resolve()).replace("'", "'\\''") + "'\n" for s in segs))
    meas = _measure(lst)
    af = LOUDNORM
    if meas:
        af += (f":measured_I={meas['input_i']}:measured_TP={meas['input_tp']}:measured_LRA={meas['input_lra']}"
               f":measured_thresh={meas['input_thresh']}:offset={meas['target_offset']}:linear=true")
    tmp = out.with_name(out.stem + ".part.mp4")
    _ff([ffmpeg_bin(), "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-map", "0:v:0", "-map", "0:a:0",
         "-c:v", "copy", "-af", af + ",aresample=48000", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
         "-movflags", "+faststart", str(tmp)], 3600)
    tmp.replace(out)
    return {"file": str(out), "segments": len(segs), "labels": labels, "loudness": "two-pass" if meas else "one-pass"}


# =========================================================================== thumbnail
def thumbnail(c: Clip, words: str, out: Path, work: Path) -> dict:
    """1280x720 JPEG < 2 MB: the sharpest of ~8 frames of the best clip, blurred-cover layout, big outlined words."""
    import cv2
    import numpy as np
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

    from ..media.probe import ffmpeg_bin
    fdir = work / "thumb"
    fdir.mkdir(parents=True, exist_ok=True)
    dur = max(0.5, c.seconds or c.secs or 1.0)
    _ff([ffmpeg_bin(), "-v", "error", "-y", "-i", str(c.path), "-vf", f"fps={8 / dur:.5f},scale=-2:720",
         "-frames:v", "8", str(fdir / "f_%02d.png")], 600)
    best, best_v, best_i = None, -1.0, 0
    for i, f in enumerate(sorted(fdir.glob("f_*.png"))):
        g = cv2.imread(str(f), cv2.IMREAD_GRAYSCALE)
        if g is None:
            continue
        v = float(cv2.Laplacian(g, cv2.CV_64F).var())
        if float(np.mean(g)) < 25:          # a black frame is no thumbnail
            v *= 0.1
        if v > best_v:
            best, best_v, best_i = f, v, i
    if best is None:
        raise RenderError("no frame could be read for the thumbnail")
    W, H = THUMB_SIZE
    fr = Image.open(best).convert("RGB")
    scale = max(W / fr.width, H / fr.height)
    bg = fr.resize((max(W, round(fr.width * scale)), max(H, round(fr.height * scale))))
    left, top = (bg.width - W) // 2, (bg.height - H) // 2
    bg = ImageEnhance.Brightness(bg.crop((left, top, left + W, top + H)).filter(ImageFilter.GaussianBlur(22))).enhance(0.7)
    if fr.width / fr.height < 1.2:                     # vertical: the frame on the right, words on the left
        fg = fr.resize((round(fr.width * H / fr.height), H))
        x = min(W - fg.width, round(W * 0.73 - fg.width / 2))
        bg.paste(fg, (x, 0))
        area = x - round(W * 0.08)
    else:
        bg = fr.resize((W, H))
        area = round(W * 0.6)
    shade = Image.new("L", (W, H), 0)
    sd = ImageDraw.Draw(shade)
    for xx in range(W // 2):
        sd.line([(xx, 0), (xx, H)], fill=int(150 * (1 - xx / (W / 2))))
    bg = Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), bg, shade)
    ws = words.split()
    half = math.ceil(len(ws) / 2)
    lines = [" ".join(ws)] if len(" ".join(ws)) <= 10 or len(ws) == 1 else [" ".join(ws[:half]), " ".join(ws[half:])]
    d = ImageDraw.Draw(bg)
    size = 170
    while True:
        font = _font(size)
        sw = max(3, size // 13)
        boxes = [d.textbbox((0, 0), ln, font=font, stroke_width=sw) for ln in lines]
        if size <= 40 or (max(b[2] - b[0] for b in boxes) <= area and sum(b[3] - b[1] for b in boxes) * 1.15 <= H * 0.7):
            break
        size -= 6
    gap = round(size * 0.15)
    y = (H - (sum(b[3] - b[1] for b in boxes) + gap * (len(lines) - 1))) // 2
    for ln, b in zip(lines, boxes):
        d.text((round(W * 0.05) - b[0], y - b[1]), ln, font=font, fill=(255, 255, 255), stroke_width=sw,
               stroke_fill=(0, 0, 0))
        y += (b[3] - b[1]) + gap
    out.parent.mkdir(parents=True, exist_ok=True)
    q = 90
    while True:
        bg.save(out, "JPEG", quality=q, optimize=True, progressive=True)
        if out.stat().st_size < THUMB_MAX_BYTES or q <= 40:
            break
        q -= 10
    return {"status": "made", "frame": best_i, "sharpness": round(best_v, 1), "bytes": out.stat().st_size}


# =========================================================================== QC
def qc(p: Plan, caps: dict, out: Path | None, *, width: int, height: int) -> dict:
    problems: list[str] = []
    pr = _probe(out) if out and out.exists() else {}
    dur = float(pr.get("duration") or 0)
    checks: dict = {"duration": {"planned": p.total, "actual": round(dur, 3)}, "size": [pr.get("width"), pr.get("height")],
                    "audio": bool(pr.get("has_audio"))}
    if not pr:
        problems.append("the video file is missing or unreadable")
    else:
        if abs(dur - p.total) > 1.0:
            problems.append(f"length {dur:.1f} s is not the planned {p.total:.1f} s")
        if (pr.get("width"), pr.get("height")) != (width, height):
            problems.append(f"frame size {pr.get('width')}x{pr.get('height')} is not {width}x{height}")
        if not pr.get("has_audio"):
            problems.append("no audio")
    short = [c.m.id for c in p.clips if c.secs < MIN_CLIP_S]
    if short:
        problems.append(f"{len(short)} clip(s) shorter than {MIN_CLIP_S:g} s")
    chs = caps.get("chapters") or []
    checks["chapters"] = len(chs)
    if len(chs) < 3:
        problems.append("fewer than 3 chapters")
    elif chs[0]["start"] != 0 or any(c["seconds"] < CHAPTER_MIN_S for c in chs) or \
            any(b["start"] <= a["start"] for a, b in zip(chs, chs[1:])):
        problems.append("chapters are not valid (first at 00:00, each at least 10 s, in order)")
    title = (caps.get("title") or "").strip()
    checks["title"] = title
    if not title:
        problems.append("empty title")
    if "@" in title:
        problems.append("'@' in the title")
    if "#" in title:
        problems.append("a hashtag in the title")
    if title and not caps.get("owner_title"):
        vocab = _vocab_of(p.clips)
        if len(title) > TITLE_MAX:
            problems.append(f"title longer than {TITLE_MAX} characters")
        bad = unsupported_words(title, vocab)
        cars = [w for w in bad if _is_car_word(w)]
        if cars:
            problems.append(f"car name not from his captions/hashtags/facts: {', '.join(cars)}")
        if [w for w in bad if not _is_car_word(w)]:
            problems.append(f"title words his clips don't support: {', '.join(w for w in bad if not _is_car_word(w))}")
    for c in p.clips:
        if c.label and unsupported_words(c.label, c.vocab):
            problems.append(f"label '{c.label}' is not from that clip's caption/hashtags/facts")
    return {"ok": not problems, "problems": problems, "checks": checks}


# =========================================================================== make + upload
_LOCK = threading.Lock()


def _safe(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", s)[:60]


def _rotation_keys(db: Session, start: str | None) -> list[str]:
    rot = get_schedule(db)["rotation"]
    i = rot.index(start) if start in rot else _state(db)["next"] % len(rot)
    return [rot[(i + k) % len(rot)] for k in range(len(rot))]


def _advance(db: Session, used_key: str) -> None:
    rot = get_schedule(db)["rotation"]
    if used_key in rot:
        st = _state(db)
        st["next"] = (rot.index(used_key) + 1) % len(rot)
        settings.set_(db, K_STATE, st)


def _find_uploaded(db: Session, title: str, transport=None) -> str | None:
    """After an interrupted upload: is a video with this exact title among the channel's newest uploads?"""
    from . import youtube
    ch = settings.get(db, xp.K_YT_CHANNEL) or {}
    if not ch.get("uploads"):
        return None
    j = youtube._get(db, "playlistItems", {"part": "snippet", "playlistId": ch["uploads"], "maxResults": 15}, transport)
    for it in j.get("items") or []:
        sn = it.get("snippet") or {}
        if (sn.get("title") or "").strip() == title.strip():
            return (sn.get("resourceId") or {}).get("videoId")
    return None


def _prune(out_dir: Path, keep: int = 3) -> None:
    """Only files this factory made: the newest few long videos are kept."""
    for f in sorted(out_dir.glob("long_*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)[keep:]:
        f.unlink(missing_ok=True)
        f.with_suffix(".jpg").unlink(missing_ok=True)


def make(db: Session, theme: str | None = None, *, days: int | None = None, title: str | None = None,
         run: str | None = None, auto: bool = False, slot: str | None = None, now: datetime | None = None,
         width: int = 1920, height: int = 1080, target: float = TARGET_SECONDS, min_seconds: float = MIN_SECONDS,
         max_seconds: float = MAX_SECONDS, client=None, transport=None) -> dict:
    if not _LOCK.acquire(blocking=False):
        raise Busy("Another long video is being made right now")
    try:
        return _make(db, theme, days=days, title=title, run=run, auto=auto, slot=slot, now=now, width=width,
                     height=height, target=target, min_seconds=min_seconds, max_seconds=max_seconds, client=client,
                     transport=transport)
    finally:
        _LOCK.release()


def _make(db: Session, theme, *, days, title, run, auto, slot, now, width, height, target, min_seconds, max_seconds,
          client, transport) -> dict:
    from . import youtube
    now = now or utcnow()
    transport = transport or xp.TRANSPORT
    run = run or f"owner:{now.isoformat(timespec='seconds')}"
    trigger = "schedule" if auto else "owner"
    prev = _find(db, run)
    if prev and prev.get("status") == "published":
        return {"already": "published", **prev}
    if auto and slot:
        try:
            late = now - datetime.fromisoformat(slot)
        except ValueError:
            late = timedelta(0)
        if late > timedelta(hours=STALE_SLOT_H):
            why = f"the {slot} UTC slot passed {round(late.total_seconds() / 3600)} h ago (app off or paused)"
            _record(db, run, at=now.isoformat(timespec="seconds"), trigger=trigger, slot=slot, status="skipped", reason=why)
            return {"skipped": why}
    if not theme and days and not auto:
        theme = "recent"                           # v1 button: the best of the last N days
    from_rotation = auto or not theme or theme == "next"
    keys = _rotation_keys(db, theme if theme and theme != "next" else None)[:4] if from_rotation else [theme]
    cat = catalog(db)
    tried, p = [], None
    for k in keys:
        cand = plan(db, k, now=now, days=days, fetch=True, cat=cat, run=run, target=target, min_seconds=min_seconds,
                    max_seconds=max_seconds, client=client, transport=transport)
        if from_rotation:
            _advance(db, k)
        if cand.enough:
            p = cand
            break
        tried.append({"theme": cand.theme, "reason": cand.why, "left_out": cand.left_out})
    base = {"at": now.isoformat(timespec="seconds"), "trigger": trigger, "slot": slot, "days": days, "tried": tried}
    if not p:
        reason = tried[-1]["reason"] if tried else "no theme"
        _record(db, run, status="skipped", reason=reason, theme=resolve(keys[0], now, days) if keys else None, **base)
        db.commit()
        activity.log(db, "crossposter", "Long YouTube video skipped: not enough clips", "ok", evidence={"tried": tried})
        return {"skipped": reason, "tried": tried}
    caps = texts(db, p, title)
    ids = [c.m.id for c in p.clips]
    sig = f"{p.theme}|{width}x{height}|" + ",".join(map(str, ids))
    out_dir = get_config().sub("compilations")
    work = out_dir / f"work_{_safe(run)}"
    _record(db, run, status="rendering", theme=p.theme, theme_label=p.label, title=caps["title"], clip_media_ids=ids,
            clips=len(ids), seconds=p.total, minutes=round(p.total / 60, 1), chapters=len(caps["chapters"]),
            plan_sig=sig, left_out=p.left_out, **base)
    db.commit()                                    # nothing is written to the database while FFmpeg works
    reuse = bool(prev and prev.get("plan_sig") == sig and prev.get("file") and Path(prev["file"]).is_file()
                 and (prev.get("qc") or {}).get("ok"))
    out = Path(prev["file"]) if reuse else out_dir / f"long_{(now + BH).strftime('%Y%m%d_%H%M%S')}_{_safe(p.theme)}.mp4"
    try:
        info = {"file": str(out), "reused": True} if reuse else render(p.clips, out, work, width, height)
    except RenderError as e:
        shutil.rmtree(work, ignore_errors=True)
        _record(db, run, status="failed", reason=str(e)[:400])
        db.commit()
        activity.log(db, "crossposter", "Long YouTube video could not be made", "failed", error=str(e)[:400])
        return {"failed": str(e)[:400]}
    tpath = out.with_suffix(".jpg")
    thumb: dict = {"status": "made", "file": str(tpath)} if reuse and tpath.is_file() else {}
    if not thumb:
        try:
            best = max(p.clips, key=lambda c: c.score)
            thumb = {**thumbnail(best, caps["thumbnail_words"], tpath, work), "file": str(tpath)}
        except Exception as e:  # noqa: BLE001 - a missing thumbnail never stops the video
            thumb = {"status": "not_made", "reason": f"thumbnail not made: {e}"[:300]}
    shutil.rmtree(work, ignore_errors=True)        # segments and frames: only the final video and thumbnail stay
    check = qc(p, caps, out, width=width, height=height)
    rec = _record(db, run, file=str(out), qc=check, render=info,
                  thumbnail={**{k: v for k, v in thumb.items() if k != "file"}, "words": caps["thumbnail_words"]})
    if not check["ok"]:
        why = "; ".join(check["problems"])[:500]
        _record(db, run, status="qc_failed", reason=why)
        db.commit()
        activity.log(db, "crossposter", "Long YouTube video stopped by QC (not uploaded)", "failed", error=why,
                     evidence={"run": run, "theme": p.theme})
        activity.notify(db, "crosspost_compilation_qc", "Long video not uploaded (quality check)", why[:300],
                        level="warning", dedupe_key=f"xpost_long_qc:{run}")
        return {"qc_failed": check["problems"], "run": run}
    # ---- upload, never twice
    vid = _find_uploaded(db, caps["title"], transport) if prev and prev.get("status") in ("uploading", "retrying") else None
    if not vid:
        youtube.access_token(db, transport)        # a fresh token now: no database write during the long upload
        _record(db, run, status="uploading")
        db.commit()
        try:
            res = youtube.publish(db, None, out, caps, transport=transport)
        except xp.NotConnected:
            _record(db, run, status="retrying", reason="YouTube needs reconnecting")
            db.commit()
            raise
        except xp.PublishError as e:
            _record(db, run, status="retrying" if e.retry else "failed", reason=str(e)[:400])
            db.commit()
            if e.retry:
                raise
            activity.notify(db, "crosspost_compilation_failed", "YouTube refused the long video", str(e)[:200],
                            level="warning", dedupe_key=f"xpost_long_fail:{run}")
            return {"failed": str(e)[:400]}
        vid = res["id"]
    rec = _record(db, run, status="published", video_id=vid, url=f"https://youtu.be/{vid}", reason=None,
                  published_at=utcnow().isoformat(timespec="seconds"))
    db.commit()
    if thumb.get("file") and Path(thumb["file"]).is_file():
        try:
            t = youtube.set_thumbnail(db, vid, Path(thumb["file"]), transport=transport)
        except Exception as e:  # noqa: BLE001 - the video stays up whatever happens to its thumbnail
            t = {"status": "failed", "reason": str(e)[:300]}
        rec = _record(db, run, thumbnail={**rec.get("thumbnail", {}), **t})
        db.commit()
    _prune(out_dir)
    activity.log(db, "crossposter", f"Long YouTube video posted ({rec['minutes']} min, {rec['clips']} clips, {p.label})",
                 "ok", source="youtube_api", result=rec["url"], external_write=True,
                 evidence={"run": run, "theme": p.theme, "clips": ids, "thumbnail": rec.get("thumbnail", {}).get("status")})
    activity.notify(db, "crosspost_compilation", "YouTube: your long video is up", f"{rec['title']} - {rec['url']}",
                    level="info", dedupe_key=f"xpost_long_ok:{run}")
    return rec


# =========================================================================== schedule
def due_slot(sch: dict, now: datetime) -> datetime | None:
    """The slot (UTC) due now: a scheduled Bahrain weekday at hour_bh, at most GRACE_H hours ago."""
    if not sch.get("enabled") or not sch.get("days"):
        return None
    now_bh = now + BH
    for back in (0, 1):
        d = (now_bh - timedelta(days=back)).date()
        s = datetime(d.year, d.month, d.day, sch["hour_bh"])
        if DAY_KEYS[s.weekday()] in sch["days"] and s <= now_bh < s + timedelta(hours=GRACE_H):
            return s - BH
    return None


def next_slot(sch: dict, now: datetime) -> datetime | None:
    if not sch.get("enabled") or not sch.get("days"):
        return None
    now_bh = now + BH
    for i in range(8):
        d = (now_bh + timedelta(days=i)).date()
        s = datetime(d.year, d.month, d.day, sch["hour_bh"])
        if DAY_KEYS[s.weekday()] in sch["days"] and s > now_bh:
            return s - BH
    return None


def next_theme(db: Session, now: datetime, cat: list[Clip] | None = None) -> tuple[str, Plan | None, list[dict]]:
    """The next rotation theme with enough clips (by what is known now), and the themes passed over with why."""
    cat = cat if cat is not None else catalog(db)
    keys = _rotation_keys(db, None)
    skipped = []
    for k in keys:
        p = plan(db, k, now=now, cat=cat)
        if p.enough:
            return k, p, skipped
        skipped.append({"theme": k, "label": p.label, "reason": p.why})
    return keys[0], None, skipped


def active(db: Session) -> tuple[bool, str | None]:
    try:
        xp.gate(db, "youtube")
    except xp.Gate as e:
        return False, str(e)
    return True, None


def schedule_tick(db: Session, now: datetime | None = None) -> dict:
    """From core.scan() every 10 min: when a slot is due, queue the next rotation theme once (idempotent)."""
    try:
        from ..jobs.core import enqueue
        now = now or utcnow()
        sch = get_schedule(db)
        slot = due_slot(sch, now)
        if slot is None:
            nxt = next_slot(sch, now)
            return {"next_slot": nxt.isoformat(timespec="minutes") if nxt else None}
        key = slot.isoformat(timespec="minutes")
        st = _state(db)
        if key in st["slots"] or _find(db, f"slot:{key}"):
            return {"done": key}
        ok, why = active(db)
        if not ok:
            return {"waiting": why, "slot": key}
        theme, _p, skipped = next_theme(db, now)
        job = enqueue(db, "crosspost_compile", {"theme": theme, "run": f"slot:{key}", "auto": True, "slot": key},
                      priority=3, dedupe_key=f"xpost_long:{key}", trigger="schedule")
        st["slots"] = ([key] + [s for s in st["slots"] if s != key])[:20]
        settings.set_(db, K_STATE, st)
        if job:
            activity.log(db, "crossposter", f"Long YouTube video queued for the {(slot + BH).strftime('%a %H:%M')} "
                         f"Bahrain slot ({theme_label(theme)})", "ok",
                         evidence={"slot": key, "theme": theme, "passed_over": skipped})
        return {"queued": key, "theme": theme, "job": getattr(job, "id", None)}
    except Exception as e:  # noqa: BLE001 - the Shorts scan must never fail because of the long-video schedule
        return {"error": f"{type(e).__name__}: {e}"[:200]}


# =========================================================================== for the owner's screen
def _clip_row(c: Clip) -> dict:
    from ..api.deps import iso
    first = next((ln.strip() for ln in xp.HASHTAG.sub("", c.m.caption or "").splitlines() if ln.strip()), "")
    return {"media_id": c.m.id, "permalink": c.m.permalink, "thumbnail_url": c.m.thumbnail_url,
            "caption": first[:120], "label": c.label, "views": c.views, "likes": c.likes,
            "seconds": round(c.secs, 1) if (c.frames or c.seconds) else None, "timestamp": iso(c.m.timestamp)}


def preview(db: Session, theme: str | None = None, now: datetime | None = None) -> dict:
    now = now or utcnow()
    cat = catalog(db)
    skipped: list[dict] = []
    if theme:
        p = plan(db, theme, now=now, cat=cat)
    else:
        _k, p, skipped = next_theme(db, now, cat)
        if p is None:
            p = plan(db, _rotation_keys(db, None)[0], now=now, cat=cat)
    title, words = make_title(p) if p.clips else ("", "")
    return {"theme": p.theme, "label": p.label, "kind": p.kind, "enough": p.enough, "why_not": p.why or None,
            "clips": [_clip_row(c) for c in p.clips], "clip_count": len(p.clips),
            "known_seconds": round(sum(c.frames for c in p.clips) / FPS, 1), "unknown_clips": p.unknown,
            "estimated_seconds": p.estimate, "estimated_minutes": round(p.estimate / 60, 1) if p.estimate else None,
            "title_preview": title or None, "thumbnail_words": words or None, "skipped_themes": skipped,
            "left_out": p.left_out}


def overview(db: Session, theme: str | None = None, now: datetime | None = None) -> dict:
    now = now or utcnow()
    sch = get_schedule(db)
    ok, why = active(db)
    nxt = next_slot(sch, now)
    rot = sch["rotation"]
    on = sch["enabled"] and bool(sch["days"])
    return {
        "schedule": {"days": sch["days"], "hour_bh": sch["hour_bh"], "enabled": sch["enabled"]},
        "rotation": [{"key": k, "label": theme_label(k)} for k in rot],
        "rotation_next": rot[_state(db)["next"] % len(rot)],
        "themes": [{"key": k, "label": theme_label(k), "kind": _kind(k)} for k in list(THEMES) + list(PERIOD_ALIASES)],
        "active": ok and on, "why_not": None if ok and on else (why or "Long videos are switched off"),
        "next_slot": {"at": nxt.isoformat(timespec="minutes") + "Z", "at_bh": (nxt + BH).isoformat(timespec="minutes"),
                      "day": DAY_KEYS[(nxt + BH).weekday()]} if nxt else None,
        "limits": {"min_seconds": MIN_SECONDS, "target_seconds": TARGET_SECONDS, "max_seconds": MAX_SECONDS,
                   "reuse_days": REUSE_DAYS},
        "next": preview(db, theme, now),
        "history": history(db),
    }


def save_schedule(db: Session, body: dict) -> dict:
    """The owner's long-video settings; raises ValueError on a bad value (nothing is saved then)."""
    cur = copy.deepcopy(settings.get(db, K_SCHEDULE) or DEFAULT_SCHEDULE)
    for k, v in (body or {}).items():
        if k == "days":
            if not isinstance(v, list):
                raise ValueError("days must be a list like ['tue', 'fri']")
            days = []
            for d in v:
                d3 = str(d).strip().lower()[:3]
                if d3 not in DAY_KEYS:
                    raise ValueError(f"'{d}' is not a day")
                days.append(d3)
            cur["days"] = sorted(set(days), key=DAY_KEYS.index)
        elif k == "hour_bh":
            if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 23:
                raise ValueError("hour_bh must be 0 to 23 (Bahrain time)")
            cur["hour_bh"] = v
        elif k == "enabled":
            if not isinstance(v, bool):
                raise ValueError("enabled must be true or false")
            cur["enabled"] = v
        elif k == "rotation":
            if not isinstance(v, list) or not v or not all(isinstance(x, str) and valid_key(x) and x != "recent" for x in v):
                raise ValueError("rotation must be a list of theme keys")
            cur["rotation"] = v
        else:
            raise ValueError(f"Unknown long-video setting '{k}'")
    settings.set_(db, K_SCHEDULE, cur)
    return cur
