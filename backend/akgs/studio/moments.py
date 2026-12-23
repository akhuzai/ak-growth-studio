"""Moments: measured features of a video file -> moments [{start, end, kind, scores}].

All numbers are measured from decoded pixels/samples (downscaled frames ~320 px at 4-8 fps, 16 kHz mono audio):
  loudness  RMS dBFS per 0.25 s bin          onset   rise of loudness vs the previous 0.5 s (dB)
  motion    mean abs frame difference        sharp   Laplacian variance
  exposure  mean brightness, clipped share   stability  1 - global-motion jitter (phase correlation)
  cuts      histogram jumps (media.analyze.detect_cuts)
Kinds (signal heuristics, not a trained classifier - labelled as such):
  launch           a sudden loudness rise (>= 8 dB) followed within 1.5 s by more motion than before
  rev              a loud peak (>= median + 6 dB) with little motion (car standing / revving)
  flyby            a loud peak together with high motion (car passing the camera)
  possible_flames  a clear bright orange/yellow burst: >= 1.5 % of pixels bright (V>=200), orange-yellow hue
                   (R>=200, B<=120, R>G>B, G-B>=40), at least 4x the clip's median share and >= 2 % absolute,
                   lasting <= 1.5 s, together with a loudness peak OR rise. Only "possible": never claimed as fact.
  highlight        only when a file has fewer than 3 of the events above (an onboard is loud from start to end): its own
                   highest points - louder / faster rising / more motion than the REST OF THE SAME FILE (robust z)
  calm             the quietest, steadiest stretch (used as a contrast / never as a hook)
Cache: Media.features["moments"] / LocalAsset.analysis["studio_moments"], keyed by VERSION + file size/mtime, so an
unchanged file is never analysed again.
"""
from __future__ import annotations

import math
import os
import time
from pathlib import Path

import numpy as np

from ..media.analyze import _decode_audio, _decode_frames, detect_cuts, frame_metrics
from ..media import probe as P

VERSION = 3
BIN = 0.25
SR = 16000


def _sig(path: Path) -> dict:
    st = path.stat()
    return {"size": st.st_size, "mtime": int(st.st_mtime)}


def _dims(pr: dict, width: int) -> tuple[int, int]:
    w, h = pr.get("width") or 9, pr.get("height") or 16
    if w >= h:
        return width, max(2, int(round(width * h / w / 2)) * 2)
    return max(2, int(round(width * w / h / 2)) * 2), width


def _flame_share(frames: np.ndarray) -> np.ndarray:
    f = frames.astype(np.int16)
    r, g, b = f[..., 0], f[..., 1], f[..., 2]
    mask = (r >= 200) & (b <= 120) & (r > g) & (g > b) & (g - b >= 40)
    return mask.mean(axis=(1, 2)) if len(frames) else np.zeros(0)


def _sight(frames: np.ndarray) -> dict[str, np.ndarray]:
    """What the eye notices behind the car, per frame, each compared with the rest of the same video (his camera is always
    behind the car, so the road half of the picture is where flames, smoke, kerbs and slides show):
      fire   yellow or blue glow on the road that is not there most of the time
      seen   how different the road half looks from how it usually looks (smoke, kerb, slide, a tunnel)"""
    n, h, w = frames.shape[:3]
    road = frames[:, int(h * 0.5):int(h * 0.86), int(w * 0.12):int(w * 0.88)][:, ::2, ::2].astype(np.int16)
    r, g, b = road[..., 0], road[..., 1], road[..., 2]
    hot, cold = (r >= 215) & (g >= 110) & (r - b >= 90) & (g - b >= 25) & (b >= 20), (b >= 190) & (b - r >= 125) & (b - g >= 35)
    k = road.shape[1]
    near, far = slice(0, int(k * 0.6)), slice(int(k * 0.8), None)                # right behind the car / the end of the picture
    night = frames[:, :int(h * 0.3), ::4].mean(axis=(1, 2, 3)) < 75
    c0, c1 = int(road.shape[2] * 0.2), int(road.shape[2] * 0.8)

    def flicker(x):
        """Only heat that comes and goes: a yellow or blue car keeps its colour, a flame does not."""
        if np.median(x[:, near, c0:c1].mean(axis=(1, 2))) > 0.012:
            return np.zeros_like(x[:, near, c0:c1])
        x = x[:, near, c0:c1]
        c = np.concatenate([np.zeros((1, *x.shape[1:]), np.float32), np.cumsum(x, axis=0, dtype=np.float32)])
        a, b = np.maximum(0, np.arange(n) - 6), np.minimum(n, np.arange(n) + 7)
        return x & ((c[b] - c[a]) / (b - a)[:, None, None] < 0.6)
    end = road[:, far]
    paint = ((end.max(axis=3) - end.min(axis=3)) > 80).mean(axis=(1, 2)) > 0.04   # a coloured kerb or run-off area runs on to the end of the picture
    paint = np.convolve(np.pad(paint, 4), np.ones(9), mode="valid") > 0           # ... and is there just before and after
    warm, blue = ((flicker(x).mean(axis=(1, 2)) * ~paint * night) for x in (hot, cold))
    low = [np.maximum(0, x - np.percentile(x, 30)) for x in (warm, blue)]       # a yellow or blue car is there all the time
    fire = np.maximum(low[0], low[1] * 1.5)
    ys, xs = (np.linspace(0, road.shape[k], 6 if k == 1 else 5).astype(int) for k in (1, 2))
    grid = np.stack([road[:, ys[i]:ys[i + 1], xs[j]:xs[j + 1]].mean(axis=(1, 2)) for i in range(5) for j in range(4)], axis=1)   # n, 20, 3
    light = grid.mean(axis=(1, 2), keepdims=True)
    grid = grid - 0.7 * (light - np.median(light))                               # a passing lamp is not an event
    d = np.abs(grid - np.median(grid, axis=0)).mean(axis=2)
    return {"fire": fire, "seen": np.sort(d, axis=1)[:, -8:].mean(axis=1)}


def _bins(arr: np.ndarray, fps: float, n: int, how=np.mean) -> np.ndarray:
    out = np.zeros(n)
    for i in range(n):
        a, b = int(i * BIN * fps), max(int(i * BIN * fps) + 1, int((i + 1) * BIN * fps))
        seg = arr[a:b] if a < len(arr) else arr[-1:]
        out[i] = float(how(seg)) if len(seg) else 0.0
    return out


def features(path: Path, *, fps: float = 6.0, width: int = 320) -> dict:
    """Per-0.25 s measured curves of one file."""
    pr = P.summarize_probe(P.ffprobe(path))
    dur = float(pr.get("duration") or 0)
    fw, fh = _dims(pr, width)
    frames = _decode_frames(path, fps, fw, fh, max_seconds=min(dur, 600) if dur else 600)
    if not len(frames):
        raise RuntimeError("no decodable frames")
    fm = frame_metrics(frames)
    dur = dur or len(frames) / fps
    n = max(1, int(math.ceil(dur / BIN)))
    y = _decode_audio(path, SR) if pr.get("has_audio") else None
    if y is not None and y.size >= SR // 4:
        hop = int(SR * BIN)
        k = y.size // hop
        rms = np.sqrt((y[: k * hop].reshape(k, hop) ** 2).mean(axis=1) + 1e-12)
        db = 20 * np.log10(rms + 1e-9)
        db = np.r_[db, np.full(max(0, n - k), -90.0)][:n]
        peak = float(np.abs(y).max())
        clip = float((np.abs(y) >= 0.989).mean())
        audio = True
    else:
        db, peak, clip, audio = np.full(n, -90.0), 0.0, 0.0, False
    shift = fm["shift"]
    jit = np.r_[0.0, np.abs(np.diff(shift))] if len(shift) > 1 else np.zeros(len(shift))
    return {
        "probe": pr, "n": n, "dur": dur, "fps": fps, "audio": audio, "peak": peak, "clip_ratio": clip,
        "db": db, "motion": _bins(fm["motion"], fps, n), "sharp": _bins(fm["sharpness"], fps, n),
        "bright": _bins(fm["brightness"], fps, n), "hi": _bins(fm["highlights"], fps, n),
        "jitter": _bins(jit, fps, n), "flame": _bins(_flame_share(frames), fps, n, np.max),
        **{k: _bins(v, fps, n) for k, v in _sight(frames).items()},
        "cuts": [round(c / fps, 2) for c in detect_cuts(fm["hist_diff"], fps)],
    }


def _clip01(x: float) -> float:
    return float(max(0.0, min(1.0, x)))


def _window_scores(f: dict, a: int, b: int) -> dict:
    db, mo = f["db"][a:b], f["motion"][a:b]
    med_mo = float(np.median(f["motion"])) + 1e-6
    br = float(f["bright"][a:b].mean())
    return {
        "loudness_db": round(float(db.max()), 1) if f["audio"] else None,
        "sound": round(_clip01((float(db.max()) + 50) / 45), 3) if f["audio"] else None,
        "onset_db": round(float(_onset(f["db"])[a:b].max()), 1) if f["audio"] else None,
        "motion": round(_clip01(float(mo.mean()) / 25), 3),
        "motion_rel": round(float(mo.mean()) / med_mo, 2),
        "sharpness": round(_clip01(math.log1p(float(f["sharp"][a:b].mean())) / 7), 3),
        "exposure": round(_clip01(1 - abs(br - 115) / 115 - 2 * float(f["hi"][a:b].mean())), 3),
        "stability": round(_clip01(1 - float(f["jitter"][a:b].mean()) / 4), 3),
        "flame_share": round(float(f["flame"][a:b].max()), 4),
    }


def _onset(db: np.ndarray) -> np.ndarray:
    prev = np.array([db[max(0, i - 2):i].mean() if i else db[0] for i in range(len(db))])
    return db - prev


def _z(x: np.ndarray, floor: float) -> np.ndarray:
    """Robust z; floor = the smallest spread that counts, so noise in a flat file never looks like a peak."""
    med = float(np.median(x))
    return np.clip((x - med) / max(floor, 1.4826 * float(np.median(np.abs(x - med)))), -3, 3)


def highlights(f: dict, taken: list[float], limit: int = 6) -> list[tuple[int, str, float]]:
    """The strongest points of a file compared with itself: throttle back on after a lift, a loud pull, a fast stretch."""
    n, db = f["n"], f["db"]
    if n < 12 or not f["audio"]:
        return []
    live = db > -60                                           # padding / silence never counts
    if live.sum() < 12 or float(np.median(db[live])) < -35:    # nothing loud in this file at all
        return []
    smooth = np.convolve(np.pad(db, 1, mode="edge"), np.ones(3) / 3, mode="valid")
    dip = np.array([smooth[i] - smooth[max(0, i - 6):i + 1].min() for i in range(n)])
    mo = np.convolve(np.pad(f["motion"], 2, mode="edge"), np.ones(5) / 5, mode="valid")
    c = _z(smooth, 0.7) + _z(dip, 0.7) + 0.7 * _z(mo, max(0.5, 0.08 * float(np.median(mo)))) + 0.3 * _z(np.log1p(f["sharp"]), 0.1)
    c[~live] = -99
    out: list[tuple[int, str, float]] = []
    for i in np.argsort(-c):
        t = i * BIN
        if len(out) >= limit or c[i] <= 1.5:
            break
        if t > f["dur"] - 1.5 or any(abs(t - x) < 3.0 for x in taken) or any(abs(i - o[0]) * BIN < 3.0 for o in out):
            continue
        out.append((int(i), "highlight", round(min(5.9, float(c[i])), 2)))   # below every absolute event (>= 6)
    return out


def sights(f: dict) -> list[tuple[int, str, float]]:
    """Events the eye sees. Strength 6-20 for fire, 6-14 for everything else that stands out from the rest of the video."""
    n, out = f["n"], []
    fire, seen = f.get("fire"), f.get("seen")
    if fire is None or n < 8:
        return []
    cut = np.zeros(n, bool)                                      # another shot looks different because it is another shot
    edges = [0.0, *f["cuts"], f["dur"]]
    main = max(zip(edges, edges[1:]), key=lambda e: e[1] - e[0])
    for i in range(n):
        cut[i] = not main[0] - 0.1 <= i * BIN <= main[1]
    fire = np.where(f["motion"] >= 0.5 * np.median(f["motion"]), fire, 0)   # standing at the start: hands and jackets, no flames
    smooth = np.convolve(np.pad(fire, 1, mode="edge"), np.ones(3) / 3, mode="valid")
    for i in np.argsort(-smooth):
        if len(out) >= 4 or smooth[i] < 0.012:
            break
        if all(abs(int(i) - o[0]) * BIN >= 2.5 for o in out) and i * BIN <= f["dur"] - 2:
            out.append((int(i), "possible_flames", round(min(20.0, 6 + 14 * float(smooth[i]) / 0.05), 2)))
    look = np.convolve(np.pad(seen, 1, mode="edge"), np.ones(3) / 3, mode="valid")
    base = look[~cut] if (~cut).any() else look
    med = float(np.median(base))
    z = (look - med) / max(3.0, 1.4826 * float(np.median(np.abs(base - med))))
    k = 0
    for i in np.argsort(-np.where(cut, -9, z)):
        if k >= 4 or z[i] < 2.2 or cut[i]:
            break
        if all(abs(int(i) - o[0]) * BIN >= 2.5 for o in out) and i * BIN <= f["dur"] - 2:
            out.append((int(i), "visual", round(min(14.0, 4 + float(z[i])), 2)))
            k += 1
    return out


def detect(f: dict) -> list[dict]:
    n, db, mo, fl = f["n"], f["db"], f["motion"], f["flame"]
    med_db = float(np.median(db))
    med_mo = float(np.median(mo)) + 1e-6
    on = _onset(db)
    events: list[tuple[int, str, float]] = []
    if f["audio"]:
        for i in range(n):
            loud_peak = db[i] >= med_db + 6 and db[i] >= -40 and db[i] == db[max(0, i - 2):i + 3].max()
            after = float(mo[i:i + 6].mean()) if i < n else 0
            before = float(mo[max(0, i - 4):i].mean()) if i else float(mo[0])
            if on[i] >= 8 and db[i] >= -40 and after > max(1.3 * before, 1.1 * med_mo) and after > 1.0:
                events.append((i, "launch", float(on[i])))
            elif loud_peak:
                kind = "flyby" if mo[max(0, i - 2):i + 3].mean() >= 1.5 * med_mo and mo[i] > 3 else "rev"
                events.append((i, kind, float(db[i] - med_db)))
    med_fl = float(np.median(fl))
    for i in range(n):
        if fl[i] >= 0.02 and fl[i] >= 4 * med_fl and fl[i] == fl[max(0, i - 2):i + 3].max():
            j = i
            while j < n and fl[j] >= 0.015:
                j += 1
            k = i
            while k > 0 and fl[k - 1] >= 0.015:
                k -= 1
            sound_hit = f["audio"] and (db[k:j + 2].max() >= med_db + 4 or on[k:j + 2].max() >= 6)
            if (j - k) * BIN <= 1.5 and sound_hit:
                events.append((i, "possible_flames", float(fl[i]) * 100))
    events += sights(f)
    if len(events) < 3:
        events += highlights(f, [e[0] * BIN for e in events])
    events.sort(key=lambda e: -e[2])
    out: list[dict] = []
    for i, kind, strength in events:
        t = i * BIN
        if any(m["kind"] == kind and abs(m["peak"] - t) < 2.0 for m in out):
            continue
        a, b = max(0, i - 4), min(n, i + 10)
        out.append({"start": round(a * BIN, 2), "end": round(min(f["dur"], b * BIN), 2), "peak": round(t, 2),
                    "kind": kind, "strength": round(strength, 2), "scores": _window_scores(f, a, b)})
        if len(out) >= 12:
            break
    # one calm stretch (quiet + steady) for contrast
    w = min(n, 12)
    if n >= w and w >= 4:
        energy = np.convolve((db - db.min()) / 45 + mo / (med_mo * 4), np.ones(w) / w, mode="valid")
        i = int(np.argmin(energy))
        if not any(m["start"] < (i + w) * BIN and m["end"] > i * BIN for m in out):
            out.append({"start": round(i * BIN, 2), "end": round((i + w) * BIN, 2), "peak": round((i + w / 2) * BIN, 2),
                        "kind": "calm", "strength": 0.0, "scores": _window_scores(f, i, i + w)})
    out.sort(key=lambda m: m["start"])
    return out


def analyze_file(path: Path, *, fps: float = 6.0, width: int = 320) -> dict:
    t0 = time.process_time()
    f = features(path, fps=fps, width=width)
    first = max(1, int(2 / BIN))
    return {
        "version": VERSION, "file": _sig(path), "path": str(path), "duration": round(f["dur"], 2),
        "width": f["probe"].get("width"), "height": f["probe"].get("height"), "has_audio": f["audio"],
        "audio_peak": round(f["peak"], 4), "clipping": f["clip_ratio"] > 0.0005, "cuts": f["cuts"][:40],
        "hook": _window_scores(f, 0, first), "video": _window_scores(f, 0, f["n"]),
        "loudness_db_025": [round(float(x), 1) for x in f["db"][:2400]],
        "moments": detect(f), "method": "signal heuristics on downscaled frames + RMS audio (not a trained classifier)",
        "cpu_s": round(time.process_time() - t0, 2), "analysed_at": int(time.time()),
    }


def cached(entry: dict | None, path: Path) -> bool:
    try:
        return bool(entry) and entry.get("version") == VERSION and entry.get("file") == _sig(path)
    except OSError:
        return False


def for_media(db, m, *, path: Path | None = None, source: str = "", fps: float = 6.0, width: int = 320) -> tuple[dict, bool]:
    """(moments entry, analysed_now). The file comes from crosspost.core.source_file unless given."""
    feats = dict(m.features or {})
    if path is None:
        from ..crosspost import core as xp
        path, source, _ = xp.source_file(db, m)
    if cached(feats.get("moments"), path):
        return feats["moments"], False
    entry = analyze_file(path, fps=fps, width=width)
    entry["source"] = source or "file"
    feats = dict(m.features or {})
    feats["moments"] = entry
    m.features = feats
    db.flush()
    return entry, True


def for_asset(db, a, *, fps: float = 6.0, width: int = 320) -> tuple[dict, bool]:
    path = Path(a.path)
    an = dict(a.analysis or {})
    if cached(an.get("studio_moments"), path):
        return an["studio_moments"], False
    entry = analyze_file(path, fps=fps, width=width)
    entry["source"] = "library_original"
    an = dict(a.analysis or {})
    an["studio_moments"] = entry
    a.analysis = an
    db.flush()
    return entry, True


def cpu_count() -> int:
    return os.cpu_count() or 1
