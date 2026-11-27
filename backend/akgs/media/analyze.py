"""Real video/audio/photo analysis computed from decoded pixels and samples.

Everything here is measured from the file itself (never from filenames). Audio "class"
labels (engine/exhaust-like, speech-like, music-like) are signal heuristics and are labelled
as such with a confidence; they are not claims of certainty.
"""
from __future__ import annotations

import math
import subprocess
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from .probe import ffmpeg_bin, run

ANALYSIS_VERSION = 3
W, H = 192, 108  # analysis raster (aspect handled by letterbox-free scaling)


def _decode_frames(path: Path, fps: float, width: int, height: int, max_seconds: float | None = None) -> np.ndarray:
    cmd = [ffmpeg_bin(), "-v", "error", "-i", str(path)]
    if max_seconds:
        cmd += ["-t", f"{max_seconds:.3f}"]
    cmd += ["-vf", f"fps={fps},scale={width}:{height}:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    r = run(cmd, 3600)
    if r.returncode != 0:
        raise RuntimeError(f"frame decode failed: {r.stderr.decode(errors='ignore')[:200]}")
    buf = np.frombuffer(r.stdout, dtype=np.uint8)
    n = buf.size // (width * height * 3)
    return buf[: n * width * height * 3].reshape(n, height, width, 3)


def _decode_audio(path: Path, sr: int = 16000) -> np.ndarray | None:
    r = run([ffmpeg_bin(), "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"], 3600)
    if r.returncode != 0 or not r.stdout:
        return None
    return np.frombuffer(r.stdout, dtype=np.float32).copy()


def _frame_dims(probe: dict) -> tuple[int, int]:
    w, h = probe.get("width") or 16, probe.get("height") or 9
    if w >= h:
        return W, max(2, int(round(W * h / w / 2)) * 2)
    return max(2, int(round(W * w / h / 2)) * 2), W


def frame_metrics(frames: np.ndarray) -> dict[str, np.ndarray]:
    n = len(frames)
    gray = np.stack([cv2.cvtColor(f, cv2.COLOR_RGB2GRAY) for f in frames]).astype(np.float32) if n else np.zeros((0, 1, 1))
    bright = gray.mean(axis=(1, 2)) if n else np.zeros(0)
    contrast = gray.std(axis=(1, 2)) if n else np.zeros(0)
    sharp = np.array([cv2.Laplacian(g, cv2.CV_32F).var() for g in gray]) if n else np.zeros(0)
    motion = np.r_[0.0, np.abs(np.diff(gray, axis=0)).mean(axis=(1, 2))] if n > 1 else np.zeros(n)
    hi = (gray > 250).mean(axis=(1, 2)) if n else np.zeros(0)
    lo = (gray < 6).mean(axis=(1, 2)) if n else np.zeros(0)
    # colourfulness (Hasler & Suesstrunk)
    rgb = frames.astype(np.float32)
    rg = rgb[..., 0] - rgb[..., 1]
    yb = 0.5 * (rgb[..., 0] + rgb[..., 1]) - rgb[..., 2]
    colorful = (np.sqrt(rg.std(axis=(1, 2)) ** 2 + yb.std(axis=(1, 2)) ** 2) +
                0.3 * np.sqrt(rg.mean(axis=(1, 2)) ** 2 + yb.mean(axis=(1, 2)) ** 2)) if n else np.zeros(0)
    # histogram difference for cuts
    hists = [cv2.calcHist([g.astype(np.uint8)], [0], None, [32], [0, 256]).flatten() for g in gray]
    hists = [h / (h.sum() + 1e-9) for h in hists]
    hdiff = np.r_[0.0, [0.5 * np.abs(hists[i] - hists[i - 1]).sum() for i in range(1, n)]] if n > 1 else np.zeros(n)
    # global translation (camera shake / pans)
    shifts = [0.0]
    win = cv2.createHanningWindow(gray.shape[1:][::-1], cv2.CV_32F) if n else None
    for i in range(1, n):
        (dx, dy), _ = cv2.phaseCorrelate(gray[i - 1], gray[i], win)
        shifts.append(math.hypot(dx, dy))
    return {"brightness": bright, "contrast": contrast, "sharpness": sharp, "motion": motion, "highlights": hi,
            "shadows": lo, "colorfulness": colorful, "hist_diff": hdiff, "shift": np.array(shifts), "gray": gray}


def detect_cuts(hdiff: np.ndarray, fps: float) -> list[int]:
    if len(hdiff) < 3:
        return []
    thr = max(0.30, float(hdiff.mean() + 3 * hdiff.std()))
    idx = [i for i in range(1, len(hdiff)) if hdiff[i] > thr]
    out, last = [], -10 ** 9
    for i in idx:
        if i - last >= max(1, int(fps * 0.25)):
            out.append(i)
            last = i
    return out


def audio_features(y: np.ndarray | None, sr: int = 16000) -> dict:
    if y is None or y.size < sr // 2:
        return {"available": False}
    hop = sr // 20  # 50 ms
    n = y.size // hop
    frames = y[: n * hop].reshape(n, hop)
    rms = np.sqrt((frames ** 2).mean(axis=1) + 1e-12)
    db = 20 * np.log10(rms + 1e-9)
    peak = float(np.abs(y).max())
    clip_ratio = float((np.abs(y) >= 0.989).mean())
    # silences >= 0.7 s below -45 dBFS
    silent = db < -45
    silences, start = [], None
    for i, s in enumerate(np.r_[silent, False]):
        if s and start is None:
            start = i
        elif not s and start is not None:
            if (i - start) * 0.05 >= 0.7:
                silences.append([round(start * 0.05, 2), round(i * 0.05, 2)])
            start = None
    # spectral features on 0.5 s windows
    win = sr // 2
    nw = y.size // win
    cent, low_ratio, flat, flux, tonal = [], [], [], [], []
    prev = None
    freqs = np.fft.rfftfreq(win, 1 / sr)
    hann = np.hanning(win)
    for k in range(nw):
        seg = y[k * win:(k + 1) * win] * hann
        mag = np.abs(np.fft.rfft(seg)) + 1e-9
        p = mag ** 2
        cent.append(float((freqs * p).sum() / p.sum()))
        low_ratio.append(float(p[freqs < 300].sum() / p.sum()))
        flat.append(float(np.exp(np.log(mag).mean()) / mag.mean()))
        if prev is not None:
            flux.append(float(np.maximum(mag - prev, 0).sum() / mag.sum()))
        prev = mag
        tonal.append(float(np.sort(p)[-8:].sum() / p.sum()))
    cent, low_ratio, flat, tonal = map(np.array, (cent, low_ratio, flat, tonal))
    flux = np.array(flux) if flux else np.zeros(1)
    # syllabic modulation (speech) via envelope spectrum 3-8 Hz
    env = rms - rms.mean()
    if env.size > 40:
        es = np.abs(np.fft.rfft(env * np.hanning(env.size)))
        ef = np.fft.rfftfreq(env.size, 0.05)
        speech_mod = float(es[(ef >= 3) & (ef <= 8)].sum() / (es[(ef > 0.3) & (ef < 10)].sum() + 1e-9))
        # beat periodicity (music): autocorrelation peak in 0.33-1.0 s lag of onset envelope
        on = np.maximum(np.diff(rms), 0)
        on = (on - on.mean()) / (on.std() + 1e-9)
        ac = np.correlate(on, on, mode="full")[on.size - 1:]
        ac /= ac[0] + 1e-9
        lags = slice(7, 21)
        beat_strength = float(ac[lags].max()) if ac.size > 21 else 0.0
    else:
        speech_mod, beat_strength = 0.0, 0.0
    loud = db > -40
    active = float(loud.mean())
    lowr = float(np.median(low_ratio)) if low_ratio.size else 0
    engine_score = min(1.0, 1.6 * lowr + 0.8 * float(np.percentile(flux, 90) if flux.size else 0) + 0.3 * (1 - float(np.median(flat))) - 0.5 * speech_mod)
    speech_score = min(1.0, 1.8 * speech_mod * (1.0 if 400 < float(np.median(cent)) < 3200 else 0.4))
    music_score = min(1.0, 1.2 * beat_strength + 0.6 * float(np.median(tonal)))
    return {
        "available": True, "duration": round(y.size / sr, 2), "peak": round(peak, 4),
        "clipping_ratio": round(clip_ratio, 6), "clipping": clip_ratio > 0.0005,
        "mean_dbfs": round(float(db[loud].mean()) if loud.any() else -90.0, 1), "active_ratio": round(active, 3),
        "silences": silences[:50], "rms_db_50ms": db.round(1).tolist(),
        "spectral_centroid_hz": round(float(np.median(cent)), 1) if cent.size else None,
        "low_freq_ratio": round(lowr, 3), "flux_p90": round(float(np.percentile(flux, 90)), 3),
        "heuristic_classes": {
            "engine_or_exhaust_like": round(max(0.0, engine_score), 2),
            "speech_like": round(max(0.0, speech_score), 2),
            "music_like": round(max(0.0, music_score), 2),
        },
        "transients": int((flux > max(0.25, float(flux.mean() + 2 * flux.std()))).sum()) if flux.size > 2 else 0,
        "method": "signal heuristics (RMS, spectrum, modulation, onset periodicity) - not a trained classifier",
    }


def _z(a: np.ndarray) -> np.ndarray:
    return (a - a.mean()) / (a.std() + 1e-9) if a.size else a


def analyze_video(path: Path, probe: dict, fps: float = 4.0) -> dict:
    dur = probe.get("duration") or 0
    fw, fh = _frame_dims(probe)
    frames = _decode_frames(path, fps, fw, fh, max_seconds=min(dur, 900) if dur else 900)
    fm = frame_metrics(frames)
    n = len(frames)
    if n == 0:
        raise RuntimeError("no decodable frames")
    # hook window at higher temporal resolution
    hook_frames = _decode_frames(path, 12.0, fw, fh, max_seconds=3.0)
    hm = frame_metrics(hook_frames) if len(hook_frames) else None
    cuts = detect_cuts(fm["hist_diff"], fps)
    y = _decode_audio(path)
    au = audio_features(y)
    t = np.arange(n) / fps
    black = ((fm["brightness"] < 16) & (fm["contrast"] < 8))
    black_ranges = _ranges(black, fps)
    shift = fm["shift"]
    shake = float(np.abs(np.diff(shift)).mean()) if shift.size > 2 else 0.0
    # per-second energy score -> strongest moments
    secs = max(1, int(math.ceil(n / fps)))
    vid_energy = np.array([fm["motion"][int(s * fps):int((s + 1) * fps)].mean() if fm["motion"][int(s * fps):int((s + 1) * fps)].size else 0 for s in range(secs)])
    sharp_s = np.array([fm["sharpness"][int(s * fps):int((s + 1) * fps)].mean() if fm["sharpness"][int(s * fps):int((s + 1) * fps)].size else 0 for s in range(secs)])
    if au.get("available"):
        db = np.array(au["rms_db_50ms"])
        aud = np.array([db[s * 20:(s + 1) * 20].mean() if db[s * 20:(s + 1) * 20].size else -90 for s in range(secs)])
    else:
        aud = np.zeros(secs)
    cut_s = np.zeros(secs)
    for c in cuts:
        cut_s[min(secs - 1, int(c / fps))] += 1
    score = _z(vid_energy) + 0.8 * _z(aud) + 0.3 * _z(sharp_s) + 0.3 * cut_s
    order = np.argsort(-score)
    moments = []
    for s in order:
        if all(abs(int(s) - m["t"]) >= 3 for m in moments):
            moments.append({"t": int(s), "score": round(float(score[s]), 2),
                            "why": _why(vid_energy[s], aud[s], cut_s[s], vid_energy, aud)})
        if len(moments) == 5:
            break
    # opening hook
    hook = {}
    if hm is not None:
        hf = 12.0
        def win(arr, a, b):
            seg = arr[int(a * hf):max(int(a * hf) + 1, int(b * hf))]
            return float(seg.mean()) if seg.size else None
        hook = {
            "motion_0_0.5s": win(hm["motion"], 0, 0.5), "motion_0_1s": win(hm["motion"], 0, 1),
            "motion_0_3s": win(hm["motion"], 0, 3), "brightness_first_frame": float(hm["brightness"][0]),
            "sharpness_first_frame": float(hm["sharpness"][0]),
            "cuts_first_3s": len(detect_cuts(hm["hist_diff"], hf)),
            "black_start": bool(hm["brightness"][0] < 16 and hm["contrast"][0] < 8),
        }
        if au.get("available"):
            db = np.array(au["rms_db_50ms"])
            hook["audio_db_0_1s"] = round(float(db[:20].mean()), 1) if db.size >= 20 else None
            hook["audio_db_median"] = round(float(np.median(db)), 1)
        median_motion = float(np.median(fm["motion"])) or 1e-6
        hook["relative_motion_0_3s"] = round((hook["motion_0_3s"] or 0) / median_motion, 2)
        strongest = moments[0]["t"] if moments else 0
        hook["strongest_moment_s"] = strongest
        verdicts = []
        if hook["black_start"]:
            verdicts.append("starts on a black/near-black frame")
        if hook["relative_motion_0_3s"] < 0.6:
            verdicts.append("first 3s are calmer than the rest of the video (may be slow)")
        if strongest >= 3:
            verdicts.append(f"strongest moment is at {strongest}s - consider opening closer to it")
        if hook["sharpness_first_frame"] < float(np.median(fm["sharpness"])) * 0.5:
            verdicts.append("opening frame is softer than average (visually unclear)")
        hook["assessment"] = verdicts or ["opening is as energetic as the rest of the video"]
    # loop potential: similarity of last vs first frame
    g0, g1 = fm["gray"][0], fm["gray"][-1]
    corr = float(np.corrcoef(g0.flatten(), g1.flatten())[0, 1]) if g0.std() > 1 and g1.std() > 1 else 0.0
    shot_lengths = np.diff([0] + cuts + [n]) / fps
    recs = recommendations(probe, fm, au, hook, moments, cuts, black_ranges, shake, fps, corr)
    return {
        "version": ANALYSIS_VERSION, "kind": "video", "sampled_fps": fps, "frames_analyzed": n,
        "duration": dur,
        "exposure": {"mean_brightness": round(float(fm["brightness"].mean()), 1),
                     "clipped_highlights_pct": round(100 * float(fm["highlights"].mean()), 2),
                     "crushed_shadows_pct": round(100 * float(fm["shadows"].mean()), 2),
                     "night_like": bool(fm["brightness"].mean() < 70)},
        "sharpness": {"median": round(float(np.median(fm["sharpness"])), 1), "p10": round(float(np.percentile(fm["sharpness"], 10)), 1)},
        "motion": {"mean": round(float(fm["motion"].mean()), 2), "p90": round(float(np.percentile(fm["motion"], 90)), 2),
                   "intensity": _bucket(float(fm["motion"].mean()), (4, 10, 20), ("static", "calm", "dynamic", "intense"))},
        "camera_shake": {"jitter_px": round(shake, 3),
                         "assessment": _bucket(shake, (0.6, 1.5, 3.0), ("stable", "slight", "noticeable", "heavy"))},
        "colorfulness": round(float(fm["colorfulness"].mean()), 1),
        "cuts": [round(c / fps, 2) for c in cuts], "cut_count": len(cuts),
        "avg_shot_seconds": round(float(shot_lengths.mean()), 2) if shot_lengths.size else None,
        "editing_rhythm": _bucket(len(cuts) / max(dur, 1) * 10, (1, 3, 6), ("single-take", "relaxed", "moderate", "fast")),
        "black_frames": black_ranges, "loop_similarity": round(corr, 3),
        "loop_potential": "high" if corr > 0.8 else "medium" if corr > 0.55 else "low",
        "hook": hook, "strongest_moments": moments, "audio": {k: v for k, v in au.items() if k != "rms_db_50ms"},
        "timeline": {"t": t[:: max(1, n // 240)].round(2).tolist(),
                     "motion": fm["motion"][:: max(1, n // 240)].round(2).tolist(),
                     "brightness": fm["brightness"][:: max(1, n // 240)].round(1).tolist()},
        "recommendations": recs,
        "text_overlay": "not assessed locally (needs AI vision consent)",
    }


def _why(v, a, c, V, A) -> str:
    parts = []
    if V.size and v >= np.percentile(V, 75):
        parts.append("high motion")
    if A.size and a >= np.percentile(A, 75):
        parts.append("loud audio peak")
    if c:
        parts.append("cut")
    return ", ".join(parts) or "combined energy"


def _ranges(mask: np.ndarray, fps: float) -> list[list[float]]:
    out, start = [], None
    for i, m in enumerate(np.r_[mask, False]):
        if m and start is None:
            start = i
        elif not m and start is not None:
            out.append([round(start / fps, 2), round(i / fps, 2)])
            start = None
    return out


def _bucket(v: float, edges: tuple, labels: tuple) -> str:
    for e, lab in zip(edges, labels):
        if v < e:
            return lab
    return labels[-1]


def recommendations(probe, fm, au, hook, moments, cuts, black, shake, fps, loop_corr) -> list[dict]:
    r: list[dict] = []
    dur = probe.get("duration") or 0
    if hook.get("black_start"):
        r.append({"t": 0, "type": "hook", "text": "Trim the black opening frame(s) so the first frame shows the car."})
    if moments and moments[0]["t"] >= 3:
        r.append({"t": moments[0]["t"], "type": "hook",
                  "text": f"Strongest moment at {moments[0]['t']}s ({moments[0]['why']}). Test opening at ~{max(0, moments[0]['t'] - 0.5):.1f}s."})
    if hook.get("relative_motion_0_3s", 1) < 0.6:
        r.append({"t": 0, "type": "hook", "text": "First 3 seconds are slower than the rest - consider a faster opening shot."})
    for b in black:
        if b[0] > 0.5:
            r.append({"t": b[0], "type": "cleanup", "text": f"Black frames {b[0]}-{b[1]}s."})
    if au.get("available"):
        if au.get("clipping"):
            r.append({"t": None, "type": "audio", "text": f"Audio clipping detected ({au['clipping_ratio'] * 100:.3f}% of samples) - lower gain / limiter."})
        for s in au.get("silences", [])[:3]:
            if s[0] > 0.5 and s[1] < dur - 0.5:
                r.append({"t": s[0], "type": "pacing", "text": f"Silence/pause {s[0]}-{s[1]}s - trim or cover."})
        hc = au.get("heuristic_classes", {})
        if hc.get("engine_or_exhaust_like", 0) > 0.55 and hc.get("music_like", 0) < 0.5:
            r.append({"t": None, "type": "audio", "text": "Engine/exhaust-like original audio is prominent - an original-sound version may suit this clip."})
    else:
        r.append({"t": None, "type": "audio", "text": "No audio track."})
    if shake > 1.5:
        r.append({"t": None, "type": "stability", "text": "Noticeable camera shake - consider stabilization/FlowState reframe."})
    if float(np.percentile(fm["sharpness"], 10)) < float(np.median(fm["sharpness"])) * 0.3:
        r.append({"t": None, "type": "quality", "text": "Some sections are much softer than average (focus/motion blur)."})
    if float(fm["highlights"].mean()) > 0.03:
        r.append({"t": None, "type": "exposure", "text": "Highlights clipping in places - reduce exposure or recover in grade."})
    if dur > 35:
        r.append({"t": None, "type": "length", "text": f"{dur:.0f}s long - a 7-15s cut around the strongest moments is worth testing."})
    if loop_corr > 0.8:
        r.append({"t": None, "type": "loop", "text": "Last frame closely matches the first - good seamless-loop candidate."})
    w, h = probe.get("width") or 0, probe.get("height") or 0
    if w and h and w > h:
        r.append({"t": None, "type": "format", "text": "Horizontal source - a 9:16 vertical crop preview can be generated."})
    if probe.get("spherical_360"):
        r.append({"t": None, "type": "format", "text": "360 equirectangular source - reframe to a flat 9:16 view in Insta360 Studio before analysis-driven edits."})
    return r


def analyze_photo(img: Image.Image) -> dict:
    a = np.asarray(img.convert("RGB").resize((min(1024, img.width), int(min(1024, img.width) * img.height / img.width))))
    g = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY).astype(np.float32)
    sharp = float(cv2.Laplacian(g, cv2.CV_32F).var())
    hi, lo = float((g > 250).mean()), float((g < 6).mean())
    gx, gy = cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1)
    mag = np.hypot(gx, gy)
    ys, xs = np.indices(mag.shape)
    tot = mag.sum() + 1e-9
    cx, cy = float((xs * mag).sum() / tot / mag.shape[1]), float((ys * mag).sum() / tot / mag.shape[0])
    thirds = min(math.hypot(cx - tx, cy - ty) for tx in (1 / 3, 2 / 3) for ty in (1 / 3, 2 / 3))
    rgb = a.astype(np.float32)
    rg = rgb[..., 0] - rgb[..., 1]
    yb = 0.5 * (rgb[..., 0] + rgb[..., 1]) - rgb[..., 2]
    colorful = float(np.sqrt(rg.std() ** 2 + yb.std() ** 2) + 0.3 * np.sqrt(rg.mean() ** 2 + yb.mean() ** 2))
    recs = []
    if hi > 0.03:
        recs.append("Highlights clipped - recover in edit.")
    if lo > 0.15:
        recs.append("Large crushed-shadow areas.")
    if sharp < 60:
        recs.append("Image looks soft at analysis resolution.")
    if thirds > 0.25 and abs(cx - 0.5) > 0.12:
        recs.append("Subject mass is off both centre and thirds - check composition/crop.")
    return {"version": ANALYSIS_VERSION, "kind": "photo", "width": img.width, "height": img.height,
            "sharpness": round(sharp, 1), "mean_brightness": round(float(g.mean()), 1),
            "clipped_highlights_pct": round(100 * hi, 2), "crushed_shadows_pct": round(100 * lo, 2),
            "contrast": round(float(g.std()), 1), "colorfulness": round(colorful, 1),
            "subject_centroid": [round(cx, 3), round(cy, 3)], "thirds_distance": round(thirds, 3),
            "night_like": bool(g.mean() < 70), "recommendations": recs}


def score_frame(img: np.ndarray) -> dict:
    """Cover candidate score from documented criteria (sharpness, contrast, exposure, colour, composition)."""
    g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.float32)
    sharp = float(cv2.Laplacian(g, cv2.CV_32F).var())
    contrast = float(g.std())
    bright = float(g.mean())
    hi = float((g > 250).mean())
    rgb = img.astype(np.float32)
    rg = rgb[..., 0] - rgb[..., 1]
    yb = 0.5 * (rgb[..., 0] + rgb[..., 1]) - rgb[..., 2]
    colorful = float(np.sqrt(rg.std() ** 2 + yb.std() ** 2))
    mag = np.hypot(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1))
    h, w = g.shape
    # centre-weighted detail: subject should survive the 3:4 profile-grid / 9:16 centre crops
    cw = mag[:, int(w * 0.2):int(w * 0.8)].sum() / (mag.sum() + 1e-9)
    # top/bottom thirds calm enough for text overlays
    band_calm = 1.0 - min(1.0, (mag[: h // 5].mean() + mag[-h // 5:].mean()) / (2 * mag.mean() + 1e-9))
    s = (min(1, math.log1p(sharp) / 7) * 0.30 + min(1, contrast / 70) * 0.20 + (1 - abs(bright - 115) / 115) * 0.15
         + min(1, colorful / 60) * 0.15 + cw * 0.15 + band_calm * 0.05 - hi * 2)
    return {"score": round(max(0.0, s), 4), "sharpness": round(sharp, 1), "contrast": round(contrast, 1),
            "brightness": round(bright, 1), "colorfulness": round(colorful, 1), "centre_detail": round(float(cw), 3),
            "text_safe_bands": round(float(band_calm), 3), "clipped": round(hi, 4)}


def subprocess_ok() -> bool:  # pragma: no cover
    try:
        subprocess.run([ffmpeg_bin(), "-version"], capture_output=True, timeout=5)
        return True
    except OSError:
        return False
