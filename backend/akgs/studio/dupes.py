"""Same footage in two Reels, found by sound: the loudness curve (0.25 s bins) of a shared take is the same line, only
shifted in time and in level. Measured on his Reels (2026-12-22): real pairs share 22-31 s with a spread of 0.06-0.17 dB,
different Reels never reached 12 s. Limit: a take whose sound was replaced by a song is not recognised.

Media.features["sound_curve"] = {"db": [...], "file": size}; Media.features["same_footage"] = {"v", "with": {id: seconds}}
(written on both Reels). Used so nothing goes to YouTube twice and no two new edits show the same take."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from sqlalchemy.orm import Session

from ..models import Media

V = 1
BIN = 0.25
WIN = 32                    # 8 s windows
MIN_S = 12.0
MIN_SHARE = 0.6             # of the Reel about to go up: this much was already seen
SD_BEST, SD_WIN = 0.25, 0.75


def _clean(db: list | np.ndarray) -> np.ndarray:
    a = np.asarray(db, float)
    live = np.nonzero(a > -80)[0]
    return a[live[0]: live[-1] + 1] if len(live) else a[:0]


def _overlap(a: np.ndarray, b: np.ndarray, off: int) -> tuple[int, float]:
    """(bins that match, best spread) with b shifted by off."""
    i0 = max(0, off)
    n = min(len(a) - i0, len(b) - (i0 - off))
    if n < WIN:
        return 0, 9.0
    x = a[i0:i0 + n]
    d = x - b[i0 - off:i0 - off + n]

    def spread(v):
        c, c2 = np.cumsum(np.r_[0, v]), np.cumsum(np.r_[0, v * v])
        m = (c[WIN:] - c[:-WIN]) / WIN
        return np.sqrt(np.maximum(0, (c2[WIN:] - c2[:-WIN]) / WIN - m * m))
    sd = spread(d)
    ok = (sd < SD_WIN) & (sd < 0.45 * spread(x))          # a flat, featureless stretch proves nothing
    if not ok.any():
        return 0, 9.0
    cov = np.zeros(n + 1)
    for j in np.nonzero(ok)[0]:
        cov[j] += 1
        cov[j + WIN] -= 1
    return int((np.cumsum(cov)[:n] > 0).sum()), float(sd[ok].min())


def shared_seconds(a, b) -> float:
    """Seconds of the same take in both curves, 0 when it is not the same footage."""
    a, b = _clean(a), _clean(b)
    if min(len(a), len(b)) < MIN_S / BIN:
        return 0.0
    da, db = (np.clip(np.diff(v), -6, 6) for v in (a, b))
    n = 1 << int(np.ceil(np.log2(len(da) + len(db))))
    cc = np.fft.irfft(np.fft.rfft(da, n) * np.conj(np.fft.rfft(db, n)), n)
    best = 0.0
    for k in np.argsort(-cc)[:90]:              # the real shift of a known pair was only 31st: check many, each is cheap
        bins, sd = _overlap(a, b, int(k) if k < len(da) else int(k) - n)
        if sd <= SD_BEST and bins * BIN >= MIN_S:
            best = max(best, bins * BIN)
    return best


def curve_of(m: Media) -> list | None:
    f = m.features or {}
    e = f.get("moments") or {}
    return (e.get("loudness_db_025") if e.get("has_audio") else None) or (f.get("sound_curve") or {}).get("db")


def measure(m: Media, path: Path) -> list | None:
    """The curve of one file (about a second of work), kept on the Reel."""
    got = curve_of(m)
    if got:
        return got
    from ..media.analyze import _decode_audio
    from .moments import SR
    try:
        y = _decode_audio(path, SR)
    except Exception:  # noqa: BLE001 - no readable sound: this check simply has nothing to say
        return None
    hop = int(SR * BIN)
    k = (y.size if y is not None else 0) // hop
    if k < MIN_S / BIN:
        return None
    rms = np.sqrt((y[: k * hop].reshape(k, hop) ** 2).mean(axis=1) + 1e-12)
    db = [round(float(v), 1) for v in 20 * np.log10(rms + 1e-9)][:2400]
    m.features = {**(m.features or {}), "sound_curve": {"db": db}}
    return db


def _library(db: Session) -> list[Media]:
    return db.query(Media).filter(Media.media_type == "VIDEO", Media.is_story.is_(False)).all()


def index(db: Session, m: Media, rows: list[Media]) -> dict[str, float]:
    """Compare one Reel with every other measured Reel and note the pairs on both."""
    mine = curve_of(m)
    if not mine:
        return {}
    found = {}
    for o in rows:
        c = curve_of(o) if o.id != m.id else None
        s = shared_seconds(mine, c) if c else 0.0
        if s:
            found[str(o.id)] = s
            e = dict((o.features or {}).get("same_footage") or {"v": V})
            if (e.get("with") or {}).get(str(m.id)) != s:
                e["with"] = {**(e.get("with") or {}), str(m.id): s}
                o.features = {**(o.features or {}), "same_footage": e}
    m.features = {**(m.features or {}), "same_footage": {"v": V, "with": found}}
    return found


def index_missing(db: Session, limit: int = 40) -> int:
    rows = _library(db)
    todo = [m for m in rows if curve_of(m) and ((m.features or {}).get("same_footage") or {}).get("v") != V][:limit]
    for m in todo:
        index(db, m, rows)
    db.commit()
    return len(todo)


def clusters(rows: list[Media]) -> dict[int, int]:
    """Reel id -> the id that stands for its take (the smallest id of the group)."""
    up = {m.id: m.id for m in rows}

    def root(i):
        while up[i] != i:
            i = up[i]
        return i
    for m in rows:
        for k in ((m.features or {}).get("same_footage") or {}).get("with") or {}:
            if int(k) in up:
                a, b = sorted((root(m.id), root(int(k))))
                up[b] = a
    return {i: root(i) for i in up}


def on_youtube(db: Session, m: Media, path: Path) -> dict | None:
    """Another Reel with (mostly) the same footage that already is on his channel, or None."""
    from ..crosspost import core as xp
    mine = measure(m, path)
    if not mine:
        return None
    length = len(_clean(mine)) * BIN
    for o in _library(db):
        if o.id == m.id:
            continue
        ps = xp.get_ps(o, "youtube")
        vid = (ps.get("remote_id") if ps.get("status") in xp.DONE else None) or ps.get("existing_video_id")
        c = curve_of(o) if vid else None
        s = shared_seconds(mine, c) if c else 0.0
        if s >= MIN_SHARE * length:
            return {"media_id": o.id, "seconds": s, "length": length, "video_id": vid,
                    "url": ps.get("url") or f"https://youtube.com/shorts/{vid}"}
    return None
