"""His own finished long videos to YouTube: a copy of the file waits in Movies/AK Studio/YouTube and goes up as it is, never re-encoded.

Only a file that is complete goes up: the size he (or Claude for him) named, unchanged for a while, readable to its last second. One file goes up once.
After it is on YouTube only the copy in that folder is removed; the file he exported is never touched."""
from __future__ import annotations

import re
import subprocess
import time
from pathlib import Path

from sqlalchemy.orm import Session

from .. import activity, settings
from ..media import probe as P
from ..models import utcnow

KEY = "crosspost.own_videos"
QUIET_S = 60
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._()-]{0,120}\.(mp4|mov)", re.I)


def folder() -> Path:
    home = Path.home()
    return next((home / n for n in ("Movies", "Videos") if (home / n).is_dir()), home) / "AK Studio" / "YouTube"


def rows(db: Session) -> dict[str, dict]:
    return dict(settings.get(db, KEY) or {})


def _save(db: Session, name: str, **k) -> dict:
    all_ = rows(db)
    all_[name] = {**all_.get(name, {}), **k, "at": utcnow().isoformat(timespec="seconds")}
    settings.set_(db, KEY, all_)
    db.commit()
    return all_[name]


def file_of(name: str) -> Path:
    if not NAME.fullmatch(name or ""):
        raise ValueError("unknown file name")
    f = folder() / name
    if f.is_symlink() or not f.is_file():
        raise ValueError("this file is not in AK Studio/YouTube")
    return f


def whole(f: Path) -> bool:
    """Every part that the mp4 names is there to its last byte (a file cut short can still open and play)."""
    size, at, seen = f.stat().st_size, 0, set()
    with f.open("rb") as fh:
        while at < size:
            fh.seek(at)
            head = fh.read(16)
            if len(head) < 8:
                return False
            n, kind = int.from_bytes(head[:4], "big"), head[4:8]
            if n == 1:
                n = int.from_bytes(head[8:16], "big")
            elif n == 0:                                         # "to the end": an export that is still being written
                return False
            if n < 8 or at + n > size:
                return False
            seen.add(kind)
            at += n
    return {b"moov", b"mdat"} <= seen


def complete(f: Path, size: int) -> dict:
    """The file is whole, or ValueError says why not."""
    st = f.stat()
    if st.st_size != size:
        raise ValueError(f"the file has {st.st_size} of {size} bytes")
    if time.time() - st.st_mtime < QUIET_S:
        raise ValueError("the file was written a moment ago")
    if not whole(f):
        raise ValueError("the file is cut short: the export is not finished")
    pr = P.summarize_probe(P.ffprobe(f))
    if not (pr.get("duration") or 0) > 1 or not pr.get("width"):
        raise ValueError("the file is not a finished video")
    r = subprocess.run([P.ffmpeg_bin(), "-v", "error", "-sseof", "-3", "-i", str(f), "-map", "0:v:0", "-frames:v", "1", "-f", "null", "-"], capture_output=True, timeout=300)
    if r.returncode != 0 or r.stderr.strip():
        raise ValueError("the end of the file cannot be read")
    return pr


def ask(db: Session, name: str, size: int, title: str, description: str, tags: list[str], again: bool = False) -> dict:
    """`again`: somebody looked at the channel, and an upload that broke off is not there."""
    from ..jobs.core import enqueue
    f = file_of(name)
    if rows(db).get(name, {}).get("state") in (("published",) if again else ("queued", "uploading", "published", "unsure")):
        raise ValueError(f"this file is already {rows(db)[name]['state']}")
    title = title.strip()
    if not title or len(title) > 100 or re.search(r"[<>@]", title + description) or len(description.encode()) > 4900:
        raise ValueError("title up to 100 characters, description up to 4,900 bytes, no < > @")
    if len(tags) > 20 or sum(len(t) + 1 for t in tags) > 450:
        raise ValueError("too many tags")
    complete(f, size)
    row = _save(db, name, state="queued", size=size, title=title, description=description, tags=tags, error=None, url=None)
    enqueue(db, "crosspost_own", {"name": name}, priority=8, dedupe_key=f"crosspost_own:{name}", trigger="owner", max_attempts=1)
    db.commit()
    return row


def upload(db: Session, name: str, transport=None) -> dict:
    from . import youtube
    from .core import PublishError
    row = rows(db).get(name) or {}
    if row.get("state") != "queued":
        return {"skipped": row.get("state")}
    try:
        f = file_of(name)
        pr = complete(f, row["size"])
    except ValueError as e:
        _save(db, name, state="failed", error=str(e))
        return {"failed": str(e)}
    _save(db, name, state="uploading")
    caps = {"title": row["title"], "youtube_description": row["description"], "tags": row["tags"], "notify": True}
    try:
        r = youtube.publish(db, None, f, caps, transport=transport)
    except Exception as e:
        db.rollback()
        # refused = nothing is up; a connection that broke at the end may have finished on their side: he (or Claude) looks first
        _save(db, name, state="failed" if isinstance(e, PublishError) and not e.retry else "unsure", error=str(e)[:300])
        activity.log(db, "crossposter", f"Long video did not go up: {row['title']}", "failed", source="youtube_data_api", error=str(e)[:300])
        db.commit()
        raise
    url = f"https://www.youtube.com/watch?v={r['id']}"
    _save(db, name, state="published", id=r["id"], url=url, error=None)
    cover = f.with_suffix(".jpg")
    thumb = youtube.set_thumbnail(db, r["id"], cover, transport=transport) if cover.is_file() and cover.stat().st_size < 2_000_000 else None
    activity.log(db, "crossposter", f"Long video on YouTube: {row['title']}", "ok", source="youtube_data_api", external_write=True,
                 evidence={"id": r["id"], "url": url, "file": name, "seconds": round(pr["duration"]), "size": f"{pr['width']}x{pr['height']}", "thumbnail": thumb})
    activity.notify(db, "youtube_long", "نزل الفيديو الطويل على اليوتيوب", row["title"], dedupe_key=f"youtube_own:{r['id']}")
    db.commit()
    for x in (f, cover):                                         # the copies in this folder only
        x.unlink(missing_ok=True)
    return {"published": r["id"], "url": url}
