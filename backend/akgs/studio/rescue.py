"""Rescue: a NEW, different edit of a strong Reel whose YouTube Short got almost no views.

Why: Shorts uploaded after ~10 others in the same 24 h got next to no views, among them some of his strongest Reels.
The same file is never uploaded again. Per Reel, one new vertical edit from its own file:
  * candidate = its YouTube copy is a public Short, at least 24 h old when the channel was last fully read, with a known
    view count < 50; ranked by Instagram views. Unknown numbers are never treated as low.
  * about three seconds of the strongest measured moment (studio/moments.py), then the complete clip from start to end, uncut (his rule, 22 Dec 2026:
    a race is shown whole; no edits put together from short pieces);
  * original sound, his own words for the first 2.4 s and then nothing (opening.py);
  * refused when the clip is missing a piece in the rendered file, or when the opening looks like the original's;
  * other title and description than the first upload, only from his own caption words / known car.
Files, sidecars, publishing, policy gate and settings are recut.py's (auto-publish off by default).
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
from sqlalchemy.orm import Session

from .. import activity, settings
from ..media import probe as P
from ..models import Media, utcnow
from . import album, eye, logo, moments, opening, qc, recut, score

SERIES = "rescue"
MAX_VIEWS = 50
MIN_AGE_H = 24
MAX_PER_DAY = 4
TRIES_PER_RUN = 6            # a refused Reel must not end the run, nor may a run go through the whole archive
REFUSED_DAYS = 7             # a refused Reel is looked at again after this
MIN_S, MAX_S = 6.0, 93.0
HOOK_S = 3.0                 # the strong seconds in front of the complete clip
TEASER_S = 4.5               # a single cut this early means that the Reel already opened that way
START_MIN_S = 1.0
OPENING_DIFF = 2.0           # mean grey-level difference (0-255) of the first 1.5 s
PRE = 0.3
BAHRAIN = timedelta(hours=3)


class Refused(Exception):
    """No honest, different edit is possible for this Reel; the reason is shown to the owner."""


# --------------------------------------------------------------------------- candidates
def drafts() -> list[dict]:
    return [s for s in recut.all_recuts() if s.get("series") == SERIES]


def room_today() -> int:
    day = (utcnow() + BAHRAIN).date()
    n = sum(1 for s in drafts() if (datetime.fromisoformat(s["created_at"]) + BAHRAIN).date() == day)
    from . import factory
    return max(0, min(MAX_PER_DAY - n, factory.room()))


def _youtube_copy(m: Media, inv: dict, by_id: dict) -> dict | None:
    """The inventory entry of this Reel's Short: from its publish state, else from the inventory's matching."""
    from ..crosspost import core as xp
    ps = xp.get_ps(m, "youtube")
    vid = ps.get("remote_id") or ps.get("existing_video_id") or ((inv.get("matches") or {}).get(str(m.id)) or {}).get("video_id")
    return by_id.get(vid) if vid else None


def _low(v: dict, read_at: datetime | None) -> bool:
    """A public Short >= 24 h old at the time its views were read, with a known count under MAX_VIEWS."""
    from ..crosspost.inventory import parse_ts
    pub = parse_ts(v.get("published_at"))
    return bool(v.get("privacy") == "public" and v.get("is_short") and v.get("views") is not None
                and v["views"] < MAX_VIEWS and pub and read_at and read_at - pub >= timedelta(hours=MIN_AGE_H))


def candidates(db: Session, *, include_refused: bool = False) -> dict:
    from ..crosspost import core as xp
    from ..crosspost import inventory
    inv = inventory.load(db)
    # numbers of older videos are only as new as the last FULL read (a recent-only read updates the newest 50)
    read_at = inventory.parse_ts(inv.get("full_at"))
    if not inv.get("videos") or not read_at:
        return {"items": [], "refused": [], "read_at": None, "note": "The YouTube channel has not been fully read yet"}
    own = recut.published_ids()
    by_id = {v["id"]: v for v in inv["videos"] if v.get("id") and v["id"] not in own}
    done = {s.get("media_id") for s in recut.all_recuts() if s.get("series") in (SERIES, "daily") and not recut.old_cut(s)}
    rows = db.query(Media).filter(Media.media_type == "VIDEO", Media.is_story.is_(False)).all()
    from . import dupes
    group = dupes.clusters(rows)
    done_takes = {group[i] for i in done if i in group}         # another Reel with the same take already got its new edit
    hold_children = settings.get(db, xp.K_CHILD_HOLD, False)
    old = (utcnow() - timedelta(days=REFUSED_DAYS)).isoformat()
    items, refused = [], []
    for m in rows:
        if (group[m.id] in done_takes or not xp.is_reel(m) or xp.deleted(m) or m.is_trial or (m.audio_type or "").upper() == "MUSIC" or m.id in done
                or (hold_children and xp.child_hold(m))):
            continue
        v = _youtube_copy(m, inv, by_id)
        if not v or not _low(v, read_at):
            continue
        ig = score.views(db, m)
        if ig is None:
            continue
        c = {"media_id": m.id, "permalink": m.permalink, "thumbnail_url": m.thumbnail_url,
             "caption": recut._first_line(m.caption), "instagram_views": int(ig),
             "youtube": {k: v.get(k) for k in ("id", "url", "title", "views", "published_at", "duration_s")}}
        no = (m.features or {}).get("rescue_refused") or {}
        if no.get("at", "") > old and no.get("version") == moments.VERSION:      # measured differently now: look again
            c["refused"] = no.get("reason")
            refused.append(c)
            if not include_refused:
                continue
        items.append(c)
    items.sort(key=lambda c: -c["instagram_views"])
    seen: set[int] = set()                                      # one Reel per take, the most watched one
    items = [c for c in items if not (group[c["media_id"]] in seen or seen.add(group[c["media_id"]]))]
    refused.sort(key=lambda c: -c["instagram_views"])
    return {"items": items, "refused": refused, "read_at": inv.get("full_at"), "note": None}


def outdated(db: Session, side: dict) -> str | None:
    """Why a finished rescue should no longer go out by itself (the Reel was deleted, or its Short took off after all)."""
    if side.get("series") != SERIES:
        return None
    from ..crosspost import core as xp
    from ..crosspost import inventory
    m = db.get(Media, side.get("media_id") or 0)
    if m is None or xp.deleted(m):
        return "the Reel was deleted on Instagram"
    vid = (side.get("original") or {}).get("video_id")
    v = next((x for x in inventory.load(db).get("videos") or [] if x.get("id") == vid), None)
    if v and (v.get("views") or 0) >= MAX_VIEWS:
        return f"the first Short has {v['views']} views now"
    return None


# --------------------------------------------------------------------------- planning
def _grid(t: float) -> float:
    return round(round(t * recut.FPS) / recut.FPS, 3)


def _off_cuts(a: float, b: float, cuts: list[float], step: float = 1 / 6) -> tuple[float, float]:
    """Move the ends off a cut of the original that is within 0.35 s, so no flash of another shot stays in.
    A cut measured at c lies between c - step and c (moments are measured at 6 frames/s)."""
    for c in cuts:
        if a < c <= a + 0.35:
            a = c
        if b - 0.35 <= c - step < b or b - 0.35 <= c < b:
            b = c - step
    return a, b


def plan(entry: dict, skip: list[float] | None = None) -> dict:
    """His rule (22 Dec 2026): a race is shown whole. About three strong seconds first, then the complete clip from start to end, uncut.
    {'segments': [{in, out, peak, kind, score, role}], ...}. Raises Refused. skip: openings another version already uses."""
    dur, cuts = float(entry.get("duration") or 0), entry.get("cuts") or []
    if (entry.get("width") or 0) > (entry.get("height") or 0) * 1.05:
        raise Refused("the file is landscape: a vertical crop could cut the car out of the picture")
    if not entry.get("has_audio"):
        raise Refused("the file has no sound")
    # one cut in the first seconds and none after it: the Reel already had such an opening, so the race itself starts at the cut
    start = _grid(cuts[0]) if len(cuts) == 1 and cuts[0] <= TEASER_S else 0.0
    if not MIN_S <= dur - start <= MAX_S - HOOK_S:
        raise Refused(f"the clip is {dur - start:.1f} s long (needs {MIN_S:.0f} to {MAX_S - HOOK_S:.0f} s to be shown whole)")
    strong = sorted((m for m in entry.get("moments") or [] if m["kind"] != "calm"),
                    key=lambda m: (-m["estimate"]["score"], -m.get("strength", 0)))
    if not strong:
        raise Refused("no strong moment was measured in this Reel")
    for m in strong:
        # the loudest instant often comes just after the onset of the same event: open on the onset
        hit = min((x["peak"] for x in strong if 0 <= m["peak"] - x["peak"] <= 1.25), default=m["peak"])
        a = max(0.0, min(hit - PRE, dur - HOOK_S))
        a, b = _off_cuts(a, a + HOOK_S, cuts)
        # not what the viewer sees again a moment later, when the clip starts
        if a >= start + HOOK_S + START_MIN_S and b - a >= HOOK_S - 1 and all(abs(a - x) >= HOOK_S for x in skip or []):
            hook = {"in": _grid(a), "out": _grid(min(b, dur)), "peak": m["peak"], "kind": m["kind"], "score": m["estimate"]["score"], "role": "opening"}
            whole = {"in": start, "out": _grid(dur - 0.05), "peak": m["peak"], "kind": m["kind"], "score": m["estimate"]["score"], "role": "whole"}
            return {"segments": [hook, whole], "duration": round(sum(x["out"] - x["in"] for x in (hook, whole)), 2), "source_duration": dur,
                    "loop": "cut", "strongest_opens": m["peak"] == strong[0]["peak"]}
    raise Refused("its strong moments are already in the first seconds of the clip")


# --------------------------------------------------------------------------- is it really different?
def _opening(path: Path, seconds: float = 1.5) -> np.ndarray:
    """The lower 60 %: car and road, never the words at the top (text must not make a copy look different)."""
    r = P.run([P.ffmpeg_bin(), "-v", "error", "-t", f"{seconds}", "-i", str(path), "-an", "-vf",
               "crop=iw:ih*0.6:0:ih*0.4,fps=6,scale=36:64,format=gray", "-f", "rawvideo", "-"], 300)
    a = np.frombuffer(r.stdout, np.uint8)
    return a[: len(a) // (36 * 64) * 36 * 64].reshape(-1, 64, 36).astype(np.float32)


def difference(out: Path, source: Path, pl: dict) -> tuple[dict, list[tuple[str, bool, str]]]:
    """Measured from the rendered file and the original: (numbers, QC checks)."""
    new_s = float(P.summarize_probe(P.ffprobe(out)).get("duration") or 0)
    old_s = float(P.summarize_probe(P.ffprobe(source)).get("duration") or 0)
    a, b = _opening(out), _opening(source)
    n = min(len(a), len(b))
    look = float(np.abs(a[:n] - b[:n]).mean()) if n else 0.0
    run = best = 0.0
    prev = None
    for s in pl["segments"]:
        run = (run if prev is not None and abs(s["in"] - prev) < 0.05 else 0.0) + s["out"] - s["in"]
        best, prev = max(best, run), s["out"]
    start = pl["segments"][0]["in"]
    d = {"start_in_original_s": round(start, 2), "duration_s": round(new_s, 2), "original_duration_s": round(old_s, 2),
         "opening_difference": round(look, 1), "longest_unchanged_s": round(best, 2)}
    return d, [
        ("different_start", start >= START_MIN_S, f"starts {start:.1f} s into the original"),
        ("different_opening", look >= OPENING_DIFF, f"first 1.5 s differ by {look:.1f} of 255 (needs {OPENING_DIFF})"),
        ("race_shown_whole", old_s - best <= TEASER_S + 0.3, f"{best:.1f} s in one piece, original {old_s:.1f} s"),
    ]


# --------------------------------------------------------------------------- texts
def _similar(a: str, b: str) -> float:
    from ..crosspost.inventory import _norm
    return SequenceMatcher(None, _norm(a), _norm(b), autojunk=False).ratio()


def texts(db: Session, m: Media, first_title: str | None) -> dict:
    """Title/description unlike the first upload's, from his caption lines, his hashtags and the known car only."""
    from ..crosspost import core as xp
    before = xp.captions(db, m)
    used = [t for t in (first_title, xp.get_ps(m, "youtube").get("title"), before["title"]) if t]
    used += [t.split(" | ")[0] for t in used]
    car = (score.car_of(db, m) or {}).get("label")
    tags = list(dict.fromkeys(xp.HASHTAG.findall(m.caption or "")))
    lines = []
    for ln in re.sub(r"@[\w.]*", "", xp.HASHTAG.sub("", m.caption or "")).splitlines():
        ln = recut._first_line(ln)                         # drops credits, dots, < >
        if ln and not xp._weak(ln) and not recut.PROMO.search(ln) and ln not in lines:
            lines.append(ln)
    words = " · ".join(xp._title_words(tags, "", 3))
    options = []
    for ln in lines[1:] + lines[:1]:
        options.append(f"{car} | {ln}" if car and car.lower() not in ln.lower() else ln)
    options += [f"{x} | Sound on 🔊" for x in dict.fromkeys((car, words)) if x]
    options += [f"{ln} | New edit, sound on 🔊" for ln in lines[:1]]      # a one-line caption and no known car ("too close")
    title = next((t[:100] for t in options if t and all(_similar(t, u) < 0.85 for u in used)), None)
    if not title:
        raise Refused("his caption has no other words for a different title")
    keep = [t for t in tags if t.lower() not in recut._NOT_TAGS][:3]
    body = "\n".join(f"• {ln}" for ln in (lines[1:] + lines[:1])[:3])
    desc = "A new edit of my Reel, original sound.\n" + (f"\n{body}\n" if body else "") + \
        "\n" + " ".join(f"#{t}" for t in keep + ["Shorts"])
    if _similar(desc, before["youtube_description"]) >= 0.9:
        raise Refused("the description would be almost the same as the first one")
    return {"title": title, "description": desc, "tags": keep}


# --------------------------------------------------------------------------- making a draft
def make(db: Session, cand: dict, *, width: int = 1080, height: int = 1920, client=None) -> dict:
    """One draft from one candidate. Raises Refused / the source file's own errors."""
    from ..crosspost import core as xp
    m = db.get(Media, cand["media_id"])
    path, source, _ = xp.source_file(db, m, client=client)
    db.commit()                                            # never hold the write lock across FFmpeg work
    entry, _now = moments.for_media(db, m, path=path, source=source)
    db.commit()
    entry = score.score_entry(db, copy.deepcopy(entry), m=m, ctx=None)     # measured signals only
    eye.look(db, f"media:{m.id}", entry, path)
    pl = plan(entry)
    tx = texts(db, m, cand["youtube"].get("title"))
    key = f"media:{m.id}"
    clips = [{**s, "key": key, "media_id": m.id, "asset_id": None, "path": str(path), "has_audio": True, "label": None,
              "car_source": None, "caption": recut._first_line(m.caption)} for s in pl["segments"]]
    sig = json.dumps([SERIES, m.id, width, height, [(c["in"], c["out"]) for c in clips]])
    rid = hashlib.sha1(sig.encode()).hexdigest()[:16]
    out = recut.recuts_dir() / f"{rid}.mp4"
    first_line = opening.line(recut._first_line(m.caption), sound=clips[0]["kind"] in ("rev", "flyby", "highlight"))
    with album.best_file(db, m, path) as (best, better):
        recut.render([{**c, "path": str(best)} for c in clips], out, width=width, height=height, first_line=first_line, mark=not logo.on(best),
                     crf=17 if better else 20)
    diff, checks = difference(out, path, pl)
    bad = [f"{n}: {d}" for n, ok, d in checks if not ok]
    if bad:
        out.unlink(missing_ok=True)
        raise Refused("too close to the original - " + "; ".join(bad))
    yt = cand["youtube"]
    side = {"id": rid, "series": SERIES, "car": (entry.get("car") or {}).get("label"), "media_id": m.id,
            "created_at": utcnow().isoformat(timespec="seconds"), "file": str(out), "width": width, "height": height,
            "duration": diff["duration_s"], "footage": better or "instagram_copy", "loop": pl["loop"], "difference": diff,
            "original": {"video_id": yt["id"], "url": yt.get("url"), "title": yt.get("title"), "views": yt.get("views"),
                         "instagram_views": cand["instagram_views"], "permalink": m.permalink},
            "sources": [{k: c[k] for k in ("key", "media_id", "asset_id", "in", "out", "peak", "kind", "score", "label",
                                            "car_source", "caption", "role")} for c in clips],
            "estimate": round(sum(c["score"] for c in clips) / len(clips)), "estimate_note": score.NOTE,
            **tx, "status": "draft"}
    side["qc"] = qc.check(out, side, width=width, height=height, known_cars={}, limits=(MIN_S, MAX_S), extra=checks)
    side["status"] = "ready" if side["qc"]["passed"] else "draft"
    recut.save(side)
    activity.log(db, "editor", f"Rescue edit ready: {tx['title']}" if side["qc"]["passed"] else f"Rescue draft: {tx['title']}",
                 "ok" if side["qc"]["passed"] else "warn", source="ffmpeg", result=side["status"],
                 evidence={"recut": rid, "media_id": m.id, "first_short": yt.get("url"), "difference": diff,
                           "qc": side["qc"]["reasons"][:5]})
    return side


def _refuse(db: Session, media_id: int, reason: str) -> None:
    m = db.get(Media, media_id)
    db.refresh(m)
    f = dict(m.features or {})
    f["rescue_refused"] = {"at": utcnow().isoformat(timespec="seconds"), "reason": reason[:200], "version": moments.VERSION}
    m.features = f
    db.commit()


def run(db: Session, media_id: int | None = None, *, width: int = 1080, height: int = 1920, client=None) -> dict:
    """The studio_rescue job: the top candidates (or the one the owner chose), at most MAX_PER_DAY drafts a day."""
    room = room_today()
    if not room:
        return {"made": 0, "skipped": "enough new edits are waiting or were made today"}
    found = candidates(db, include_refused=media_id is not None)
    items = found["items"]
    if media_id is not None:
        items = [c for c in items if c["media_id"] == media_id]
        if not items:
            return {"made": 0, "skipped": "this Reel is not a rescue candidate"}
    made, refused = [], []
    for c in items[:TRIES_PER_RUN]:
        if len(made) >= room:
            break
        try:
            made.append(make(db, c, width=width, height=height, client=client))
            db.commit()
        except Exception as e:  # noqa: BLE001 - one Reel without a file / a usable moment must not stop the others
            db.rollback()
            if getattr(e, "retry", False):                  # Instagram did not answer: try again on the next run
                refused.append({"media_id": c["media_id"], "reason": str(e)[:200], "temporary": True})
                continue
            _refuse(db, c["media_id"], str(e) or type(e).__name__)
            refused.append({"media_id": c["media_id"], "reason": str(e)[:200]})
    return {"made": len(made), "drafts": [{k: s[k] for k in ("id", "media_id", "status", "title")} for s in made],
            "refused": refused, "candidates": len(items), "note": found["note"]}


def overview(db: Session, limit: int = 50) -> dict:
    c = candidates(db)
    return {"candidates": c["items"][:limit], "total": len(c["items"]), "refused": c["refused"][:limit],
            "read_at": c["read_at"], "note": c["note"], "left_today": room_today(), "max_per_day": MAX_PER_DAY,
            "auto_publish": bool(settings.get(db, recut.K_AUTO))}
