"""Never the same car on the same outing twice (his complaints of 23 and 24 Dec 2026). The sound finds the same clip (dupes.py); two clips
of one drive have different sound. So every video gets a look, once: a small typical picture, and what a free model on his own computer
sees (maker, colour, place, light). A new video that repeats one he already got - approved, waiting, published or REJECTED - is refused
for good, before its 4K original is downloaded. When the model has to wait, nothing is offered yet: no video is better than a repeat."""
from __future__ import annotations

import json
import os
import subprocess
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from sqlalchemy.orm import Session

from ..config import get_config
from ..models import Media, utcnow
from . import album, recut

V = 1
W, H, N = 54, 96, 16
SAME, NEAR = 0.9, 0.8           # likeness on its own / of the same car on another day
RECENT_D = 120                  # his own Reels that count as "just seen"
MAKERS = ("porsche", "ferrari", "lamborghini", "mclaren", "nissan", "toyota", "bmw", "mercedes", "audi", "chevrolet", "ford", "dodge", "lotus", "honda",
          "mitsubishi", "lexus", "aston martin", "bentley", "rolls-royce", "maserati", "volkswagen", "subaru", "mazda", "hyundai", "other", "unknown")
COLOURS = ("black", "white", "silver or grey", "red", "blue", "green", "yellow", "orange", "purple", "brown", "unknown")
PLACES = ("race circuit", "drag strip", "public road", "car park", "indoor", "other")
LIGHTS = ("daylight", "sunset or dusk", "night", "indoor")
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["maker", "colour", "place", "light"], "properties": {
    "maker": {"type": "string", "enum": list(MAKERS)}, "colour": {"type": "string", "enum": list(COLOURS)},
    "place": {"type": "string", "enum": list(PLACES)}, "light": {"type": "string", "enum": list(LIGHTS)}}}
SYSTEM = ("You describe the main car of a short video from four pictures in a row. The main car is the one in the middle that the camera follows. "
          "Read the maker from the badge, the lights and the shape. When you cannot tell, answer unknown: never guess.")


class Wait(Exception):
    """The model cannot look right now (battery, memory, he is chatting): try again at the next run."""


def _file(key: str) -> Path:
    d = get_config().sub("studio") / "alike"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{key.replace(':', '-')}.json"


def known(key: str) -> dict | None:
    try:
        d = json.loads(_file(key).read_text("utf-8"))
        return d if d.get("v") == V else None
    except (OSError, ValueError):
        return None


def _frames(path: Path) -> np.ndarray | None:
    from ..media import probe as P
    dur = float((P.ffprobe(path).get("format") or {}).get("duration") or 0)
    if dur <= 0:
        return None
    w, h = W * 5, H * 5
    r = subprocess.run([P.ffmpeg_bin(), "-v", "error", "-i", str(path), "-an", "-vf", f"fps={N / dur:.5f},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}",
                        "-frames:v", str(N), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, timeout=300)
    n = len(r.stdout) // (w * h * 3)
    return np.frombuffer(r.stdout[: n * w * h * 3], np.uint8).reshape(n, h, w, 3) if n >= 4 else None


def _describe(db: Session, fr: np.ndarray) -> dict | None:
    """None when this computer has no free model that can see."""
    import cv2

    from ..ai import router
    from ..ai.providers import ImageInput
    route = router.resolve_route(db, "image_analysis")
    if not route or route[0] != "ollama":
        return None
    pic = np.hstack([fr[int(len(fr) * k)] for k in (0.2, 0.4, 0.6, 0.8)])
    jpg = cv2.imencode(".jpg", cv2.cvtColor(pic, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()
    try:
        d = router.call(db, agent="editor", purpose="image_analysis", system=SYSTEM, user="Describe the main car, where it drives and the light.", schema=SCHEMA,
                        images=[ImageInput(jpg)], max_tokens=200).data or {}
    except router.AIUnavailable as e:
        raise Wait(str(e)[:160]) from e
    ok = {"maker": MAKERS, "colour": COLOURS, "place": PLACES, "light": LIGHTS}
    return {k: d[k] if d.get(k) in v else "unknown" for k, v in ok.items()}


def look(db: Session, key: str, path: Path, day: str | None = None) -> dict | None:
    got = known(key)
    if got:
        return got
    import cv2
    fr = _frames(path)
    if fr is None:
        return None
    typical = np.median(np.stack([cv2.resize(f, (W, H), interpolation=cv2.INTER_AREA) for f in fr]), axis=0).astype(np.uint8)
    d = {"v": V, "day": day, "pic": typical.reshape(-1).tolist(), "see": _describe(db, fr)}
    tmp = _file(key).with_suffix(".tmp")
    tmp.write_text(json.dumps(d), "utf-8")
    os.replace(tmp, _file(key))
    db.commit()
    return d


def likeness(a: dict, b: dict) -> float:
    x, y = (np.asarray(d["pic"], float) - np.mean(d["pic"]) for d in (a, b))
    n = float(np.linalg.norm(x) * np.linalg.norm(y))
    return float(x @ y) / n if n else 0.0


def repeats(a: dict, b: dict) -> bool:
    s, p, q = likeness(a, b), a.get("see"), b.get("see")
    if not p or not q:
        return s >= SAME

    def both(k):
        return "unknown" not in (p[k], q[k])
    if s >= 0.95 and p["colour"] == q["colour"]:                  # the same picture: the model misread one of the makers
        return True
    if any(both(k) and p[k] != q[k] for k in ("maker", "colour")):
        return False
    if s >= SAME:
        return True
    if not (both("maker") and both("colour")) or "other" in (p["maker"], q["maker"]):
        return p["colour"] == q["colour"] and p["place"] == q["place"] and p["light"] == q["light"] and s >= NEAR
    close = bool(a.get("day") and b.get("day")) and abs((date.fromisoformat(a["day"]) - date.fromisoformat(b["day"])).days) <= 1
    return close or (p["place"] == q["place"] and p["light"] == q["light"]) or s >= NEAR


# --------------------------------------------------------------------------- everything he already got
def key_of(side: dict) -> str | None:
    return f"album:{side['album_id']}" if side.get("album_id") else f"media:{side['media_id']}" if side.get("media_id") else None


def look_album(db: Session, rid: str) -> dict | None:
    """From Apple's small copy: a few megabytes instead of gigabytes."""
    got = known(f"album:{rid}")
    if got:
        return got
    tmp = album._dir() / f"small-{rid}.mp4"
    try:
        album._fetch(db, rid, "small", tmp)
        return look(db, f"album:{rid}", tmp, (album.load()["items"].get(rid) or {}).get("day"))
    finally:
        tmp.unlink(missing_ok=True)


def given(db: Session, rows: list[Media]) -> dict[str, dict]:
    """{key: look} of every video that was ever offered to him, also the rejected ones, and of his Reels of the last months. Raises Wait."""
    out: dict[str, dict] = {}
    for s in recut.all_recuts():
        k = key_of(s)
        if s.get("series") not in ("daily", "trial") or not k or k in out:
            continue
        f = Path(s.get("file") or "/-")
        try:
            d = known(k) or (look(db, k, f, (album.load()["items"].get(s.get("album_id")) or {}).get("day")) if f.is_file() else look_album(db, s["album_id"]) if s.get("album_id") else None)
        except album.Unusable:                                    # he took it out of the album
            d = None
        if d:
            out[k] = d
    for m in rows:
        p = Path(m.local_cache_path) if m.local_cache_path else None
        if m.timestamp and m.timestamp > utcnow() - timedelta(days=RECENT_D) and f"media:{m.id}" not in out:
            d = known(f"media:{m.id}") or (look(db, f"media:{m.id}", p) if p and p.is_file() else None)
            if d:
                out[f"media:{m.id}"] = d
    return out


def twin(d: dict, others: dict[str, dict], own: str) -> str | None:
    return next((k for k, o in others.items() if k != own and repeats(d, o)), None)
