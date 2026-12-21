"""Long YouTube video from the owner's own Reels (2.0.46): the fastest free route to watch hours.

Takes the most liked Reels of the last N days that Instagram still shows (never deleted, trial or
Instagram-music Reels), normalises each to 1080x1920 / 30 fps / AAC 48 kHz, joins them and uploads ONE regular
(long) video with chapters named from his own captions. Over 3 minutes, so YouTube counts it as long-form
(watch hours), not a Short. Runs as the Cross-poster's crosspost_compile job when the owner presses the button
(policy publish_approved). Nothing is invented: names come from his captions, the clips are his.
"""
from __future__ import annotations

import subprocess
from datetime import timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from .. import activity, settings
from ..config import get_config
from ..models import IGAccount, Media, utcnow
from . import core as xp

K_COMPILES = "publishing.crosspost_compilations"
MIN_SECONDS = 181          # 3 minutes or less + vertical = a Short; long-form needs more
TARGET_SECONDS = 12 * 60


def _name(m: Media) -> str:
    body = xp.MENTION.sub(r"\1", xp.HASHTAG.sub("", m.caption or ""))
    first = next((ln.strip() for ln in body.splitlines() if ln.strip()), "")
    return first.replace("<", "").replace(">", "").strip(" -|·•")[:60] or "Clip"


def _probe(path: Path) -> dict:
    from ..media import probe as P
    try:
        return P.summarize_probe(P.ffprobe(path))
    except Exception:  # noqa: BLE001
        return {}


def pick(db: Session, days: int = 30, target: float = TARGET_SECONDS, *, client=None, transport=None) -> list[dict]:
    since = utcnow() - timedelta(days=days)
    rows = (db.query(Media).filter(Media.media_type == "VIDEO", Media.timestamp >= since)
            .order_by(Media.like_count.desc().nullslast()).limit(200).all())
    out, total = [], 0.0
    for m in rows:
        if not xp.is_reel(m) or m.is_trial or xp.deleted(m) or (m.audio_type or "").upper() == "MUSIC" or (xp.child_hold(m) and settings.get(db, xp.K_CHILD_HOLD, False)):
            continue
        try:
            path, _src, _ = xp.source_file(db, m, client=client, transport=transport)
        except Exception:  # noqa: BLE001 - a Reel without a file is simply left out
            continue
        pr = _probe(path)
        dur = float(pr.get("duration") or 0)
        if dur < 3:
            continue
        out.append({"media": m, "path": path, "dur": dur, "audio": bool(pr.get("has_audio", True))})
        total += dur
        if total >= target:
            break
    return out


def build(clips: list[dict], out: Path) -> Path:
    from ..media.probe import ffmpeg_bin
    cmd = [ffmpeg_bin(), "-v", "error", "-y"]
    for c in clips:
        cmd += ["-i", str(c["path"])]
    filters, silent = [], len(clips)
    for i, c in enumerate(clips):
        d = f"{c['dur']:.3f}"
        filters.append(f"[{i}:v]scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=black,"
                       f"setsar=1,fps=30,format=yuv420p,trim=duration={d},setpts=PTS-STARTPTS[v{i}]")
        if c["audio"]:
            src = f"[{i}:a]"
        else:
            cmd += ["-f", "lavfi", "-t", d, "-i", "anullsrc=r=48000:cl=stereo"]
            src = f"[{silent}:a]"
            silent += 1
        filters.append(f"{src}aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,atrim=duration={d},"
                       f"asetpts=PTS-STARTPTS,apad=whole_dur={d}[a{i}]")
    filters.append("".join(f"[v{i}][a{i}]" for i in range(len(clips))) + f"concat=n={len(clips)}:v=1:a=1[v][a]")
    cmd += ["-filter_complex", ";".join(filters), "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "21", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True, capture_output=True, timeout=3000)
    return out


def _stamp(s: float) -> str:
    s = int(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


def texts(db: Session, clips: list[dict], days: int, title: str | None = None) -> dict:
    t, lines, tags = 0.0, [], []
    for c in clips:
        lines.append(f"{_stamp(t)} {_name(c['media'])}")
        t += c["dur"]
        for h in xp.HASHTAG.findall(c["media"].caption or ""):
            if h.lower() not in xp._NOT_TITLE_TAGS and h not in tags:
                tags.append(h)
    acct = db.query(IGAccount).first()
    user = (getattr(acct, "username", None) or "").strip()
    mins = round(t / 60)
    title = (title or f"{'@' + user + ' - ' if user else ''}best of the last {days} days ({mins} min)").strip()[:100]
    desc = (f"The most liked clips from my Instagram in the last {days} days, in one video.\n\n"
            + "\n".join(lines)
            + ("\n\n" + " ".join(f"#{h}" for h in tags[:3]) if tags else "")
            + (f"\n\nInstagram: https://www.instagram.com/{user}/" if user else ""))
    return {"title": title, "youtube_description": desc[:4900], "tags": tags[:8], "notify": True,
            "duration": t, "chapters": len(lines)}


def make(db: Session, days: int = 30, title: str | None = None, *, target: float = TARGET_SECONDS,
         min_seconds: float = MIN_SECONDS, client=None, transport=None) -> dict:
    from . import youtube
    transport = transport or xp.TRANSPORT
    clips = pick(db, days, target, client=client, transport=transport)
    total = sum(c["dur"] for c in clips)
    if total < min_seconds:
        return {"skipped": f"Only {round(total)} s of clips in the last {days} days; a long video needs over 3 minutes. "
                           "Try a longer period."}
    out = build(clips, get_config().sub("compilations") / "compilation_latest.mp4")
    caps = texts(db, clips, days, title)
    res = youtube.publish(db, None, out, caps, transport=transport)
    rec = {"at": utcnow().isoformat(timespec="seconds"), "video_id": res["id"], "url": f"https://youtu.be/{res['id']}",
           "title": caps["title"], "clips": len(clips), "minutes": round(total / 60, 1), "days": days}
    hist = list(settings.get(db, K_COMPILES, []) or [])
    settings.set_(db, K_COMPILES, ([rec] + hist)[:10])
    activity.log(db, "crossposter", f"Long YouTube video posted ({rec['minutes']} min, {len(clips)} clips)", "ok",
                 source="youtube_api", result=rec["url"], evidence=rec, external_write=True)
    activity.notify(db, "crosspost_compilation", "YouTube: your long video is up", rec["url"], level="info")
    return rec
