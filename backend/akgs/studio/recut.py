"""NEW vertical Shorts (1080x1920, 15-45 s) engineered from his best moments across DIFFERENT Reels.

Series: engine_sound ("Pure Engine Sound": loudest revs/flybys), launches ("Best Launches"), flames
(possible_flames), car ("<Car> moments": one car from 3-5 Reels). Rules:
  * strongest moment first (its peak lands at ~0.5 s: hook in second 1), cuts land just before audio peaks,
    the second-strongest moment closes the cut (loop-friendly);
  * original sound only, loudness normalised (EBU R128 loudnorm, -14 LUFS); no music, no added sounds;
  * a small car label only when the car is known (verified fact or his own caption/hashtags) - never guessed;
  * never a near-duplicate: one source Reel must stay below 80 % of the duration (qc.MAX_SHARE);
  * the files he filmed are only read; outputs go to <data>/studio/recuts/<id>.mp4 + <id>.json (sidecar).
Publishing (YouTube, notifySubscribers false) is off by default: settings studio.auto_publish_recuts /
studio.recuts_per_day, or the owner presses Publish. It runs only as the editor's studio_publish job through
policy (publish_approved, owner_approved=True) and is idempotent (sidecar status + video id).
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from .. import activity, settings
from ..config import get_config
from ..media import probe as P
from ..models import LocalAsset, Media, utcnow
from . import logo, opening, qc, score

SERIES = {
    "engine_sound": {"title": "Pure engine sound 🔊", "kinds": ("rev", "flyby", "highlight"), "key": "sound"},
    "launches": {"title": "Best launches 🚀", "kinds": ("launch",), "key": None},
    "flames": {"title": "Flames 🔥", "kinds": ("possible_flames",), "key": None},
    "car": {"title": "{car} moments 🔥", "kinds": ("launch", "rev", "flyby", "possible_flames", "highlight"), "key": None},
}
K_AUTO = "studio.auto_publish_recuts"
K_PER_DAY = "studio.recuts_per_day"
K_PER_RUN = "studio.recuts_per_run"
MAX_PER_SOURCE = 2
CLIP_MIN, CLIP_MAX = 2.5, 6.0
TARGET_S = 24.0
PRE_ROLL = 0.5
FPS = 30
FADE_S = 0.012           # per clip: a hard cut in a loud engine sound is an audible click
STALE_UPLOAD_H = 2       # an 'uploading' state older than this was interrupted
TRANSPORT = None   # tests inject an httpx mock transport for YouTube here
_NOT_TAGS = {"insta360", "insta360x6", "insta360x5", "insta360x4", "insta360x3", "theghostmount", "ghostmount",
             "risingtalents", "reels", "reel", "reelsinstagram", "explore", "explorepage", "viral", "fyp", "foryou",
             "foryoupage", "trending", "instagood", "shorts", "youtubeshorts"}
MENTION = re.compile(r"(?<![\w.])@[A-Za-z0-9_.]{2,30}")
HASHTAG = re.compile(r"(?<![\w&])#([\w\u0600-\u06FF]+)")
# lines that advertise something: they belong to that one post, never into the title of a new edit
PROMO = re.compile(r"\b(?:promo|discount|coupon|giveaway|sponsored|use (?:my|the|this) code|(?:with|my|this) code|code\s*[:=]|grab your|order now|link in (?:my )?bio|% off)\b|كود|خصم|رابط في البايو", re.I)
FLAME_WORDS = re.compile(r"flame|backfire|afterfire|spit\w* fire|لهب|\bنار\b", re.I)


def recuts_dir() -> Path:
    d = get_config().sub("studio") / "recuts"
    d.mkdir(parents=True, exist_ok=True)
    return d


# --------------------------------------------------------------------------- the moments library
def _first_line(caption: str | None) -> str:
    body = MENTION.sub("", HASHTAG.sub("", caption or ""))
    for ln in body.splitlines():
        ln = re.sub(r"\s+", " ", ln).strip(" -|·•.")
        if ln and not ln.lower().startswith(("camera", "mount", "owner", "note", "code")):
            return ln.replace("<", "").replace(">", "")[:80]
    return ""


def library(db: Session, ctx: score.Context | None = None) -> list[dict]:
    """Every analysed moment (Reels + Library videos) with its estimate, strongest first."""
    rows = db.query(Media).filter(Media.media_type == "VIDEO", Media.is_story.is_(False)).all()
    from ..crosspost import core as xp
    ctx = ctx or score.Context(db, rows)
    out: list[dict] = []
    for m in rows:
        e = (m.features or {}).get("moments")
        if not e or xp.deleted(m) or m.is_trial or (m.audio_type or "").upper() == "MUSIC":
            continue
        e = score.score_entry(db, dict(e), m=m, ctx=ctx)
        car = e.get("car")
        for mo in e.get("moments", []):
            out.append({"key": f"media:{m.id}", "media_id": m.id, "asset_id": None, "path": e.get("path"),
                        "duration": e.get("duration"), "has_audio": e.get("has_audio"),
                        "start": mo["start"], "end": mo["end"], "peak": mo["peak"], "kind": mo["kind"],
                        "score": mo["estimate"]["score"], "components": mo["estimate"]["components"],
                        "sound": (mo.get("scores") or {}).get("sound"), "car": car["label"] if car else None,
                        "car_source": car["source"] if car else None, "caption": _first_line(m.caption),
                        "tags": HASHTAG.findall(m.caption or ""), "permalink": m.permalink,
                        "views": ctx.views.get(m.id), "video_score": e["video_score"]["score"]})
    from ..comments.facts import facts_for_asset
    for a in db.query(LocalAsset).filter(LocalAsset.kind == "video", LocalAsset.status != "missing").all():
        e = (a.analysis or {}).get("studio_moments")
        if not e or (a.published_media_id and db.get(Media, a.published_media_id) is not None
                     and ((db.get(Media, a.published_media_id).features or {}).get("moments"))):
            continue  # the same video is already in the library as a Reel
        e = score.score_entry(db, dict(e), m=None, ctx=ctx)
        car = (facts_for_asset(db, a.id).get("car") or "").strip()[:32] or None
        for mo in e.get("moments", []):
            out.append({"key": f"asset:{a.id}", "media_id": None, "asset_id": a.id, "path": e.get("path"),
                        "duration": e.get("duration"), "has_audio": e.get("has_audio"),
                        "start": mo["start"], "end": mo["end"], "peak": mo["peak"], "kind": mo["kind"],
                        "score": mo["estimate"]["score"], "components": mo["estimate"]["components"],
                        "sound": (mo.get("scores") or {}).get("sound"), "car": car,
                        "car_source": "verified fact" if car else None, "caption": "", "tags": [], "permalink": None,
                        "views": None, "video_score": e["video_score"]["score"]})
    out.sort(key=lambda c: -c["score"])
    return out


def known_cars(db: Session, keys: list[str]) -> dict[str, str | None]:
    from ..comments.facts import facts_for_asset
    out = {}
    for k in keys:
        kind, i = k.split(":")
        if kind == "media":
            c = score.car_of(db, db.get(Media, int(i)))
            out[k] = c["label"] if c else None
        else:
            out[k] = (facts_for_asset(db, int(i)).get("car") or "").strip()[:32] or None
    return out


# --------------------------------------------------------------------------- planning
def _clip(c: dict, length: float) -> dict:
    dur = float(c.get("duration") or c["end"])
    a = max(0.0, c["peak"] - PRE_ROLL)
    b = min(dur, a + length)
    a = max(0.0, min(a, b - CLIP_MIN))
    return {"key": c["key"], "media_id": c["media_id"], "asset_id": c["asset_id"], "path": c["path"],
            "in": round(a, 2), "out": round(b, 2), "peak": c["peak"], "kind": c["kind"], "score": c["score"],
            "has_audio": c.get("has_audio"), "label": c["car"], "car_source": c.get("car_source"),
            "caption": c["caption"], "tags": c["tags"]}


def plan(cands: list[dict], series: str, car: str | None = None, *, target: float = TARGET_S) -> dict:
    spec = SERIES[series]
    pool = [c for c in cands if c["kind"] in spec["kinds"] and c.get("path") and Path(c["path"]).is_file()]
    if series == "car":
        if not car:
            return {"skipped": "choose a car"}
        pool = [c for c in pool if (c["car"] or "").lower() == car.lower()]
    if spec["key"] == "sound":
        pool.sort(key=lambda c: -((c.get("sound") or 0) * 100 + c["score"] * 0.2))
    picked, per, used = [], Counter(), []
    for c in pool:
        if per[c["key"]] >= MAX_PER_SOURCE or any(u[0] == c["key"] and abs(u[1] - c["peak"]) < CLIP_MAX for u in used):
            continue
        if series == "car" and len(per) >= 5 and c["key"] not in per:
            continue
        picked.append(c)
        per[c["key"]] += 1
        used.append((c["key"], c["peak"]))
        if len(picked) >= 10:
            break
    need = 3 if series == "car" else 2
    if len(per) < need:
        return {"skipped": f"not enough material: {len(per)} Reel(s) with this kind of moment (needs {need})"}
    length = max(CLIP_MIN, min(CLIP_MAX, target / len(picked)))
    clips = [_clip(c, length) for c in picked]
    total = sum(c["out"] - c["in"] for c in clips)
    while total > 45.0 and len(clips) > need:
        clips.pop()
        total = sum(c["out"] - c["in"] for c in clips)
    if total < 15.0:
        for c, src in zip(clips, picked):          # longer clips around the same peaks, still his footage only
            dur = float(src.get("duration") or src["end"])
            c["out"] = round(min(dur, c["in"] + CLIP_MAX + 1.5), 2)
        total = sum(c["out"] - c["in"] for c in clips)
    if total < 15.0:
        return {"skipped": f"only {total:.1f} s of strong moments (a Short needs 15 s)"}
    # near-duplicate guard: drop clips of a dominant Reel until it is below 80 %
    while not qc.diversity_ok(clips):
        share_key = Counter({k: 0.0 for k in {c["key"] for c in clips}})
        for c in clips:
            share_key[c["key"]] += c["out"] - c["in"]
        top = share_key.most_common(1)[0][0]
        idx = max((i for i, c in enumerate(clips) if c["key"] == top), default=None)
        if idx is None or len(clips) <= 2:
            return {"skipped": "one Reel would fill 80 % or more of the cut (near-duplicate)"}
        clips.pop(idx)
        if sum(c["out"] - c["in"] for c in clips) < 15.0:
            return {"skipped": "after the near-duplicate rule there is not enough material"}
    order = sorted(clips, key=lambda c: -c["score"])
    if len(order) > 2:
        order = [order[0]] + order[2:] + [order[1]]      # strongest first, second strongest closes (loop)
    return {"clips": order, "duration": round(sum(c["out"] - c["in"] for c in order), 2)}


# --------------------------------------------------------------------------- texts
def texts(series: str, car: str | None, clips: list[dict]) -> dict:
    spec = SERIES[series]
    cars = list(dict.fromkeys(c["label"] for c in clips if c.get("label")))
    title = spec["title"].format(car=car or "")
    if series == "flames" and not any(FLAME_WORDS.search(" ".join([c.get("caption") or "", *(c.get("tags") or [])]))
                                      for c in clips):
        title = "Best moments 🔥"          # "possible_flames" is only a signal: flames are claimed when he said so
    if series != "car" and cars:
        title += " | " + " · ".join(cars[:2])
    title = MENTION.sub("", title).replace("#", "").strip()[:100]
    lines = list(dict.fromkeys(c["caption"] for c in clips if c.get("caption")))[:5]
    tags = Counter(t for c in clips for t in dict.fromkeys(c.get("tags") or []) if t.lower() not in _NOT_TAGS)
    hashtags = [f"#{t}" for t, _ in tags.most_common(3)] + ["#Shorts"]
    desc = "Moments from my Reels, original sound only.\n"
    if lines:
        desc += "\n" + "\n".join(f"• {ln}" for ln in lines) + "\n"
    desc += "\n" + " ".join(hashtags)
    desc = MENTION.sub("", desc).replace("<", "").replace(">", "")
    return {"title": title, "description": desc[:4900], "tags": [h.lstrip("#") for h in hashtags if h != "#Shorts"][:8]}


# --------------------------------------------------------------------------- rendering
def _label_png(text: str, out: Path, width: int) -> Path:
    from PIL import Image, ImageDraw, ImageFont
    size = max(10, width // 22)
    try:
        font = ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10.1
        font = ImageFont.load_default()
    d = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    l, t, r, b = d.textbbox((0, 0), text, font=font)
    pad = max(4, size // 3)
    img = Image.new("RGBA", (r - l + 2 * pad, b - t + 2 * pad), (0, 0, 0, 140))
    ImageDraw.Draw(img).text((pad - l, pad - t), text, font=font, fill=(255, 255, 255, 235))
    img.save(out)
    return out


def render(clips: list[dict], out: Path, *, width: int = 1080, height: int = 1920, first_line: str = "", mark: bool = False, crf: int = 20, fps: int = FPS) -> Path:
    cmd = [P.ffmpeg_bin(), "-v", "error", "-y"]
    # whole frames only, so picture and sound of every clip have exactly the same length (no drift at the cuts)
    frames = [max(1, round((c["out"] - c["in"]) * fps)) for c in clips]
    for c, nf in zip(clips, frames):
        cmd += ["-ss", f"{c['in']:.3f}", "-t", f"{nf / fps + 0.2:.3f}", "-i", str(c["path"])]
    n = len(clips)
    extra = n
    filters = []
    for i, c in enumerate(clips):
        d = f"{frames[i] / fps:.5f}"
        filters.append(f"[{i}:v]scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},"
                       f"setsar=1,fps={fps},format=yuv420p,setpts=PTS-STARTPTS,"
                       f"tpad=stop_mode=clone:stop_duration=0.2,trim=end_frame={frames[i]},setpts=PTS-STARTPTS[v{i}]")
        if c.get("has_audio"):
            src = f"[{i}:a]"
        else:
            cmd += ["-f", "lavfi", "-t", d, "-i", "anullsrc=r=48000:cl=stereo"]
            src = f"[{extra}:a]"
            extra += 1
        filters.append(f"{src}aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,atrim=duration={d},"
                       f"asetpts=PTS-STARTPTS,apad=whole_dur={d},afade=t=in:d={FADE_S},"
                       f"afade=t=out:st={frames[i] / fps - FADE_S:.5f}:d={FADE_S}[a{i}]")
    filters.append("".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[vc][ac]")
    # loudnorm pads its output to 100 ms blocks: cut the sound back to the length of the picture.
    # The layout is stated on both sides: newer FFmpeg could not choose one itself on his Mac (Reel 304, 2026-12-22)
    filters.append(f"[ac]aformat=sample_fmts=fltp:channel_layouts=stereo,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000,"
                   f"aformat=sample_fmts=fltp:channel_layouts=stereo,atrim=duration={sum(frames) / fps:.5f}[ao]")
    last, t = "vc", 0.0
    for i, c in enumerate(clips):
        d = frames[i] / fps
        if c.get("label"):
            png = _label_png(c["label"], out.with_suffix(f".label{i}.png"), width)
            cmd += ["-i", str(png)]
            filters.append(f"[{last}][{extra}:v]overlay=x={width // 24}:y=H-h-{height // 4}:"
                           f"enable='between(t,{t:.3f},{t + d:.3f})'[o{i}]")
            last = f"o{i}"
            extra += 1
        t += d
    if mark:                                               # the Insta360 word, where his camera app puts it
        cmd += ["-i", str(logo.png())]
        filters.append(f"[{extra}:v]scale={round(width * logo.W)}:-1[mk];[{last}][mk]overlay=x={round(width * logo.X)}:y={round(height * logo.Y)}[om]")
        last = "om"
        extra += 1
    if first_line:                                         # his words for the first seconds, then nothing more
        cmd += ["-loop", "1", "-framerate", str(fps), "-t", str(opening.SECONDS), "-i",
                str(opening.png(first_line, out.with_suffix(".label_open.png"), width))]
        filters.append(f"[{extra}:v]format=rgba,fade=t=out:st={opening.SECONDS - opening.FADE}:d={opening.FADE}:alpha=1[op];"
                       f"[{last}][op]overlay=x=(W-w)/2:y=H*0.19:eof_action=pass:enable='lt(t,{opening.SECONDS})'[ov]")
        last = "ov"
    cmd += ["-filter_complex", ";".join(filters), "-map", f"[{last}]", "-map", "[ao]", "-c:v", "libx264",
            "-preset", "veryfast" if crf >= 20 else "medium", "-crf", str(crf), "-pix_fmt", "yuv420p", "-r", str(fps), "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", str(out)]
    r = P.run(cmd, 1800)
    for png in out.parent.glob(out.stem + ".label*.png"):
        png.unlink(missing_ok=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode(errors="ignore")[:400])
    return out


# --------------------------------------------------------------------------- sidecars
def _side_path(rid: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{16}", rid or ""):
        raise ValueError("unknown recut")
    return recuts_dir() / f"{rid}.json"


def load(rid: str) -> dict:
    p = _side_path(rid)
    if not p.is_file():
        raise ValueError("unknown recut")
    return json.loads(p.read_text())


def save(side: dict) -> dict:
    side["updated_at"] = utcnow().isoformat(timespec="seconds")
    p = _side_path(side["id"])
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(side, ensure_ascii=False, indent=1))
    tmp.replace(p)
    return side


def all_recuts() -> list[dict]:
    out = []
    for p in recuts_dir().glob("*.json"):
        try:
            out.append(json.loads(p.read_text()))
        except (OSError, ValueError):
            continue
    out.sort(key=lambda s: s.get("created_at", ""), reverse=True)
    return out


def make(db: Session, series: str, car: str | None = None, *, width: int = 1080, height: int = 1920,
         cands: list[dict] | None = None, target: float = TARGET_S) -> dict:
    if series not in SERIES:
        raise ValueError(f"unknown series '{series}'")
    cands = cands if cands is not None else library(db)
    pl = plan(cands, series, car, target=target)
    if "skipped" in pl:
        return pl
    clips = pl["clips"]
    sig = json.dumps([series, (car or "").lower(), width, height, [(c["key"], c["in"], c["out"]) for c in clips]])
    rid = hashlib.sha1(sig.encode()).hexdigest()[:16]
    if _side_path(rid).is_file():
        return {**load(rid), "existing": True}            # same selection = same recut (idempotent)
    out = recuts_dir() / f"{rid}.mp4"
    known = known_cars(db, [c["key"] for c in clips])
    for c in clips:                                        # a label is drawn only when a fact/caption backs it
        if c.get("label") and c["label"] != known.get(c["key"]):
            c["label"] = None
    tx = texts(series, car, clips)
    from . import factory
    tx["title"] = factory.new_title(tx["title"])
    render(clips, out, width=width, height=height,
           first_line=opening.line(None, sound=series == "engine_sound"))
    side = {"id": rid, "series": series, "car": car, "created_at": utcnow().isoformat(timespec="seconds"),
            "file": str(out), "width": width, "height": height, "duration": pl["duration"],
            "sources": [{k: c[k] for k in ("key", "media_id", "asset_id", "in", "out", "peak", "kind", "score", "label",
                                            "car_source", "caption")} for c in clips],
            "estimate": round(sum(c["score"] for c in clips) / len(clips)), "estimate_note": score.NOTE,
            **tx, "status": "draft"}
    side["qc"] = qc.check(out, side, width=width, height=height, known_cars=known)
    side["status"] = "ready" if side["qc"]["passed"] else "draft"
    save(side)
    activity.log(db, "editor", f"New recut: {tx['title']}", "ok" if side["qc"]["passed"] else "warn",
                 source="ffmpeg", result=side["status"],
                 evidence={"recut": rid, "sources": len({c['key'] for c in clips}), "qc": side["qc"]["reasons"][:5]})
    return side


def old_cut(side: dict) -> bool:
    """A thrown away edit in the format he no longer wants (short pieces of one race): the Reel itself may be used again."""
    return side.get("status") == "discarded" and bool(side.get("sources")) and (
        not any(c.get("role") == "whole" for c in side["sources"]) or bool(PROMO.search(side.get("title") or "")))


def discard(rid: str) -> dict:
    side = load(rid)
    if side.get("status") in ("published", "uploading"):
        raise ValueError(f"this recut is {side['status']}")
    if side.get("publish_item_id"):
        raise ValueError("take this video back first")
    side["status"] = "discarded"
    Path(side["file"]).unlink(missing_ok=True)
    Path(side["file"]).with_suffix(".plain.mp4").unlink(missing_ok=True)      # the same video with its number plate (studio/plate.py)
    return save(side)


# --------------------------------------------------------------------------- publishing (studio_publish job only)
def published_today() -> int:
    today = utcnow().date().isoformat()
    return sum(1 for s in all_recuts() if s.get("status") == "published" and str(s.get("published_at", "")).startswith(today))


_IDS: dict = {"key": None, "ids": frozenset()}


def published_ids() -> frozenset:
    """YouTube ids of the editor's own uploads (new edits, so never "the copy" of a Reel). Cached by folder mtime."""
    d = get_config().sub("studio") / "recuts"
    try:
        key = (str(d), d.stat().st_mtime_ns)
    except OSError:
        return frozenset()
    if _IDS["key"] != key:
        _IDS.update(key=key, ids=frozenset(s["video_id"] for s in all_recuts() if s.get("video_id")))
    return _IDS["ids"]


def auto_due(db: Session) -> list[dict]:
    if not settings.get(db, K_AUTO):
        return []
    room = max(0, int(settings.get(db, K_PER_DAY) or 0)) - published_today()
    from . import plate, rescue
    # his standing approval (2026-12-22, in chat): YouTube takes everything by itself; Instagram videos never pass here
    ready = sorted((s for s in all_recuts() if s.get("status") == "ready" and s.get("target") != "instagram"
                    and s.get("series") not in SERIES              # stitched from short pieces: only when he presses it himself (22 Dec 2026)
                    and not PROMO.search(s.get("title") or "") and not plate.busy(s) and not rescue.outdated(db, s)), key=lambda s: (s.get("series") != "edit", -(s.get("estimate") or 0)))
    return ready[:max(0, room)]


def request_publish(db: Session, rid: str, *, owner: bool) -> dict:
    """Queue the studio_publish job (the only path that uploads)."""
    from ..jobs.core import enqueue
    side = load(rid)
    if side.get("target") == "instagram":
        raise ValueError("this video is for Instagram")
    if side.get("status") == "published":
        return {"already": True, "url": side.get("url")}
    if side.get("status") != "ready":
        raise ValueError("only a recut that passed QC can be published: " + "; ".join(side.get("qc", {}).get("reasons", [])[:3]))
    enqueue(db, "studio_publish", {"recut_id": rid, "owner": bool(owner)}, priority=4, dedupe_key=f"studio_pub:{rid}",
            trigger="owner" if owner else "schedule")
    return {"queued": True}


def _find_uploaded(db: Session, side: dict, transport) -> str | None:
    """An earlier upload of this recut was interrupted: is it on the channel after all? (same title, newer than its start)"""
    from ..crosspost import core as xp
    from ..crosspost import youtube
    from ..crosspost.inventory import parse_ts
    uploads = (settings.get(db, xp.K_YT_CHANNEL) or {}).get("uploads")
    if not uploads:
        raise xp.PublishError("Could not check YouTube for the interrupted upload", retry=True, delay_s=3600)
    since = datetime.fromisoformat(side["upload_started_at"]) - timedelta(minutes=5)
    j = youtube._get(db, "playlistItems", {"part": "snippet,contentDetails", "playlistId": uploads, "maxResults": 50}, transport)
    for it in j.get("items") or []:
        sn = it.get("snippet") or {}
        at = parse_ts(sn.get("publishedAt"))
        vid = (sn.get("resourceId") or {}).get("videoId") or (it.get("contentDetails") or {}).get("videoId")
        if vid and at and at >= since and (sn.get("title") or "").strip() == side["title"].strip() \
                and vid not in published_ids():
            return vid
    return None


def _published(db: Session, side: dict, video_id: str, url: str | None) -> dict:
    side.update(status="published", video_id=video_id, url=url or f"https://youtube.com/shorts/{video_id}", error=None,
                published_at=utcnow().isoformat(timespec="seconds"))
    save(side)
    activity.log(db, "editor", f"Recut published on YouTube: {side['title']}", "ok", source="youtube_api",
                 result=side["url"], evidence={"recut": side["id"], "video_id": video_id}, external_write=True)
    return {"published": True, "video_id": video_id, "url": side["url"]}


def publish(db: Session, rid: str, *, owner: bool = False, transport=None) -> dict:
    from ..crosspost import core as xp
    from ..crosspost import youtube
    transport = transport or TRANSPORT
    side = load(rid)
    if side.get("target") == "instagram":
        return {"skipped": "this video is for Instagram"}
    if side.get("status") == "published" and side.get("video_id"):
        return {"already": True, "video_id": side["video_id"], "url": side.get("url")}
    if side.get("status") not in ("ready", "uploading") or not (side.get("qc") or {}).get("passed"):
        return {"skipped": "not QC-passed"}
    started = side.get("upload_started_at")
    if side["status"] == "uploading" and not started:        # written before upload times were kept: cannot be checked
        return {"busy": "an earlier upload of this recut was interrupted - check YouTube Studio before trying again"}
    if started:                                              # an earlier try failed or was cut off: look before any retry
        vid = _find_uploaded(db, side, transport)
        if vid:
            return _published(db, side, vid, None)
        left = datetime.fromisoformat(started) + timedelta(hours=STALE_UPLOAD_H) - utcnow()
        if side["status"] == "uploading" and left.total_seconds() > 0:
            raise xp.PublishError("an earlier upload was interrupted; checking YouTube again before retrying",
                                  retry=True, delay_s=int(left.total_seconds()) + 60)
    if not xp.upload_room(db, utcnow(), old=not owner):      # pacing (crosspost.core); he presses = only the hard cap
        raise xp.Gate("enough videos went up on YouTube for now - this one waits")
    side["status"], side["upload_started_at"] = "uploading", utcnow().isoformat(timespec="seconds")
    save(side)                                               # survives a crash mid-upload: never uploaded twice
    caps = {"title": side["title"], "youtube_description": side["description"], "tags": side.get("tags", []), "notify": False}
    try:
        res = youtube.publish(db, None, Path(side["file"]), caps, transport=transport)
    except Exception as e:
        side["status"], side["error"] = "ready", str(e)[:300]
        save(side)
        raise
    return _published(db, side, res["id"], res.get("url"))

