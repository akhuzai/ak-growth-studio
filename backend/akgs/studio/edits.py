"""Finished edits made for the owner outside the app (e.g. by Claude): fetched from the project's own GitHub repo, pinned
to one commit and one sha256, quality-checked, and shown on the Editor page. Nothing is published from here: the
owner's Publish button (or his explicit request) queues studio_publish like every recut."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import httpx
from sqlalchemy.orm import Session

from .. import activity
from ..media import probe as P
from ..models import utcnow
from . import qc, recut

SERIES = "edit"
REPO = "https://raw.githubusercontent.com/akhuzai/ak-growth-studio/"
MAX_BYTES = 99_000_000
LIMITS = (5.0, 180.0)      # YouTube Shorts: up to 3 minutes


def _fetch(url: str, dst: Path, sha256: str, transport=None) -> None:
    h, n, tmp = hashlib.sha256(), 0, dst.with_suffix(".part")
    try:
        with httpx.Client(timeout=120, follow_redirects=False, transport=transport) as http, http.stream("GET", url) as r:
            if r.status_code != 200:
                raise ValueError(f"the file could not be downloaded ({r.status_code})")
            with tmp.open("wb") as f:
                for b in r.iter_bytes(1 << 20):
                    n += len(b)
                    if n > MAX_BYTES:
                        raise ValueError("the file is too large")
                    h.update(b)
                    f.write(b)
        if h.hexdigest() != sha256:
            raise ValueError("the file is not the one that was checked (sha256 differs)")
        tmp.replace(dst)
    finally:
        tmp.unlink(missing_ok=True)


def add(db: Session, *, commit: str, name: str, sha256: str, title: str, description: str, tags: list[str],
        transport=None) -> dict:
    if not (re.fullmatch(r"[0-9a-f]{40}", commit) and re.fullmatch(r"[A-Za-z0-9_-]{1,60}\.mp4", name)
            and re.fullmatch(r"[0-9a-f]{64}", sha256)):
        raise ValueError("bad commit, file name or sha256")
    rid = sha256[:16]
    if recut._side_path(rid).is_file():
        return {**recut.load(rid), "existing": True}       # the same file is only ever added (and published) once
    out = recut.recuts_dir() / f"{rid}.mp4"
    _fetch(f"{REPO}{commit}/{name}", out, sha256, transport)
    pr = P.summarize_probe(P.ffprobe(out))
    side = {"id": rid, "series": SERIES, "car": None, "created_at": utcnow().isoformat(timespec="seconds"), "file": str(out),
            "width": pr.get("width"), "height": pr.get("height"), "duration": round(float(pr.get("duration") or 0), 2),
            "sources": [], "title": title.strip(), "description": description.strip(), "tags": [t.lstrip("#") for t in tags][:15],
            "status": "draft"}
    side["qc"] = qc.check(out, side, width=1080, height=1920, known_cars={}, limits=LIMITS, extra=[])
    side["status"] = "ready" if side["qc"]["passed"] else "draft"
    recut.save(side)
    activity.log(db, "editor", f"Finished edit added: {side['title']}", "ok" if side["qc"]["passed"] else "warn",
                 result=side["status"], evidence={"recut": rid, "commit": commit, "file": name})
    return side
