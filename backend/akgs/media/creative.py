"""Smart covers + non-destructive edit previews (FFmpeg) + OpenTimelineIO export.

Source files are only ever read. All outputs go to the app data directory.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

from .analyze import _decode_frames, _frame_dims, score_frame
from .probe import extract_frame, ffmpeg_bin, run

COVER_CRITERIA = ("sharpness", "contrast", "exposure balance", "colour", "centre detail (survives 3:4 grid & 9:16 crops)",
                  "calm top/bottom bands for text")


def find_covers(src: Path, probe: dict, out_dir: Path, n: int = 5, history_bias: dict | None = None) -> list[dict]:
    dur = probe.get("duration") or 0
    if dur <= 0:
        return []
    fps = min(2.0, max(0.2, 120 / dur))
    fw, fh = _frame_dims(probe)
    frames = _decode_frames(src, fps, fw * 2, fh * 2, max_seconds=min(dur, 900))
    scored = []
    for i, f in enumerate(frames):
        s = score_frame(f)
        t = i / fps
        if history_bias and history_bias.get("night_bonus") and s["brightness"] < 70:
            s["score"] += history_bias["night_bonus"]
        scored.append((s["score"], t, s))
    scored.sort(key=lambda x: -x[0])
    picks: list[tuple[float, float, dict]] = []
    for sc, t, s in scored:
        if all(abs(t - p[1]) >= max(1.5, dur / 20) for p in picks):
            picks.append((sc, t, s))
        if len(picks) >= n:
            break
    out_dir.mkdir(parents=True, exist_ok=True)
    covers = []
    for rank, (sc, t, s) in enumerate(picks, 1):
        full = extract_frame(src, t, out_dir / f"cover_{rank}_{t:.2f}.jpg", width=1080)
        img = Image.open(full).convert("RGB")
        previews = {"reel_9x16": _crop(img, 9 / 16, out_dir / f"cover_{rank}_9x16.jpg"),
                    "grid_3x4": _crop(img, 3 / 4, out_dir / f"cover_{rank}_3x4.jpg"),
                    "feed_4x5": _crop(img, 4 / 5, out_dir / f"cover_{rank}_4x5.jpg")}
        covers.append({"rank": rank, "t": round(t, 2), "path": str(full), "previews": previews, "metrics": s,
                       "criteria": COVER_CRITERIA,
                       "note": "Ranked by documented visual criteria; not a prediction of views."})
    return covers


def _crop(img: Image.Image, ratio: float, out: Path) -> str:
    w, h = img.size
    if w / h > ratio:
        nw = int(h * ratio)
        box = ((w - nw) // 2, 0, (w - nw) // 2 + nw, h)
    else:
        nh = int(w / ratio)
        box = (0, (h - nh) // 2, w, (h - nh) // 2 + nh)
    img.crop(box).save(out, quality=88)
    return str(out)


# --------------------------------------------------------------------------- edit previews
def plan_variants(analysis: dict, probe: dict) -> list[dict]:
    dur = float(probe.get("duration") or analysis.get("duration") or 0)
    if dur <= 2:
        return []
    moments = [m["t"] for m in analysis.get("strongest_moments", [])]
    best = moments[0] if moments else 0
    plans = []

    def seg(a, b):
        a = max(0.0, min(dur - 0.5, a))
        return [round(a, 2), round(max(a + 0.5, min(dur, b)), 2)]

    if best >= 2:
        plans.append({"variant": "stronger_opening", "segments": [seg(best - 0.4, dur)],
                      "rationale": f"Starts 0.4s before the strongest moment ({best}s) instead of at 0s."})
    if dur > 12:
        plans.append({"variant": "short_cut", "segments": [seg(best - 1.0, best + 7.0)],
                      "rationale": "~8s cut around the strongest moment for a tighter Reel."})
    if len(moments) >= 3 and dur > 15:
        segs = [seg(t - 1.0, t + 2.0) for t in sorted(moments[:3])]
        plans.append({"variant": "highlight_compilation", "segments": segs,
                      "rationale": "Top-3 strongest moments back to back (chronological, no reordering of events)."})
    if analysis.get("loop_potential") in ("high", "medium") and dur > 6:
        plans.append({"variant": "loop_version", "segments": [seg(0, min(dur, 10))],
                      "rationale": "First/last frames are similar - trimmed for a seamless loop."})
    w, h = probe.get("width") or 0, probe.get("height") or 0
    if w > h:
        plans.append({"variant": "vertical_9x16", "segments": [seg(0, min(dur, 30))], "crop": "9:16",
                      "rationale": "Centre 9:16 crop of the horizontal source."})
    if probe.get("slow_motion_capable"):
        plans.append({"variant": "slow_motion", "segments": [seg(best - 1, best + 2)], "speed": 0.5,
                      "rationale": f"Source is {probe.get('fps')} fps - real frames allow 0.5x without interpolation."})
    if (analysis.get("audio") or {}).get("heuristic_classes", {}).get("engine_or_exhaust_like", 0) > 0.5:
        plans.append({"variant": "engine_sound", "segments": [seg(best - 1.5, best + 6)],
                      "rationale": "Original engine/exhaust audio kept, centred on the loudest section. No sounds added."})
    return plans


def quality_args(probe: dict, lossless: bool = True) -> list[str]:
    """Owner 2026-12-15/16: 'before and after the edit the video must be 100% as clear as the original, never
    changed'. Default: mathematically LOSSLESS encode (every frame keeps exactly the source pixels), same
    resolution, frame rate, bit depth and colour. lossless=False is only the fallback when a lossless file would
    be too big for Instagram (then CRF 10: still visually identical)."""
    ten_bit = "10" in str(probe.get("pix_fmt") or "") or str(probe.get("bit_depth") or "") == "10" or probe.get("hdr")
    if ten_bit:
        x265 = "lossless=1:log-level=error" if lossless else "log-level=error"
        args = ["-c:v", "libx265", "-preset", "medium", "-pix_fmt", "yuv420p10le", "-tag:v", "hvc1", "-x265-params", x265]
        if not lossless:
            args += ["-crf", "10"]
    else:
        args = ["-c:v", "libx264", "-preset", "medium", "-pix_fmt", "yuv420p"]
        args += ["-qp", "0"] if lossless else ["-crf", "10", "-profile:v", "high"]
    return args + ["-fps_mode", "passthrough", "-map_metadata", "0"]


IG_MAX_BYTES = 950 * 1024 * 1024  # stay under Instagram's 1 GB Reel limit


def render_variant(src: Path, plan: dict, out_dir: Path, probe: dict) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{src.stem}__{plan['variant']}.mp4"
    segs = plan["segments"]
    vf_extra = ""
    if plan.get("crop") == "9:16":
        vf_extra = ",crop='min(iw,ih*9/16)':ih"
    speed = plan.get("speed")
    filters, inputs = [], []
    for i, (a, b) in enumerate(segs):
        v = f"[0:v]trim=start={a}:end={b},setpts=PTS-STARTPTS{vf_extra}"  # no scaling: full source resolution
        if speed:
            v += f",setpts=PTS/{speed}"
        filters.append(v + f"[v{i}]")
        if probe.get("has_audio"):
            au = f"[0:a]atrim=start={a}:end={b},asetpts=PTS-STARTPTS"
            if speed:
                au += f",atempo={max(0.5, speed)}"
            filters.append(au + f"[a{i}]")
            inputs.append(f"[v{i}][a{i}]")
        else:
            inputs.append(f"[v{i}]")
    n = len(segs)
    if probe.get("has_audio"):
        filters.append("".join(inputs) + f"concat=n={n}:v=1:a=1[v][a]")
        maps = ["-map", "[v]", "-map", "[a]"]
    else:
        filters.append("".join(inputs) + f"concat=n={n}:v=1:a=0[v]")
        maps = ["-map", "[v]"]
    def build(lossless: bool) -> list[str]:
        c = [ffmpeg_bin(), "-v", "error", "-y", "-i", str(src), "-filter_complex", ";".join(filters), *maps,
             *quality_args(probe, lossless)]
        if probe.get("has_audio"):
            c += ["-c:a", "aac", "-b:a", "320k", "-ar", str(probe.get("sample_rate") or 48000)]
        return c + ["-movflags", "+faststart", str(out)]
    cmd = build(True)
    r = run(cmd, 3600)
    if r.returncode != 0 and "fps_mode" in r.stderr.decode(errors="ignore"):  # ffmpeg < 5.1 (bundled on Windows)
        i = cmd.index("-fps_mode")
        cmd[i:i + 2] = ["-vsync", "passthrough"]
        r = run(cmd, 3600)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode(errors="ignore")[:400])
    quality = "lossless (identical pixels)"
    if out.stat().st_size > IG_MAX_BYTES:  # too big for Instagram: visually identical instead
        vs = "-vsync" in cmd
        cmd = build(False)
        if vs:
            i = cmd.index("-fps_mode")
            cmd[i:i + 2] = ["-vsync", "passthrough"]
        r = run(cmd, 3600)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.decode(errors="ignore")[:400])
        quality = "visually lossless (CRF 10; lossless was over Instagram's size limit)"
    otio = out.with_suffix(".otio")
    otio.write_text(json.dumps(to_otio(src, plan, probe), indent=2))
    return {"output": str(out), "otio": str(otio), "quality": quality,
            "ffmpeg_cmd": " ".join(c if " " not in c else repr(c) for c in cmd)}


def to_otio(src: Path, plan: dict, probe: dict) -> dict:
    """Minimal OpenTimelineIO (OTIO_SCHEMA Timeline.1) document referencing the untouched source."""
    rate = float(probe.get("fps") or 30)
    clips = []
    for i, (a, b) in enumerate(plan["segments"]):
        clips.append({
            "OTIO_SCHEMA": "Clip.2", "name": f"{plan['variant']}_{i + 1}",
            "source_range": {"OTIO_SCHEMA": "TimeRange.1",
                             "start_time": {"OTIO_SCHEMA": "RationalTime.1", "rate": rate, "value": round(a * rate)},
                             "duration": {"OTIO_SCHEMA": "RationalTime.1", "rate": rate, "value": round((b - a) * rate)}},
            "media_references": {"DEFAULT_MEDIA": {"OTIO_SCHEMA": "ExternalReference.1", "target_url": src.resolve().as_uri()}},
            "active_media_reference_key": "DEFAULT_MEDIA", "effects": [], "markers": [], "metadata": {}})
    return {"OTIO_SCHEMA": "Timeline.1", "name": f"{src.stem} - {plan['variant']}", "metadata": {"akgs": plan},
            "tracks": {"OTIO_SCHEMA": "Stack.1", "name": "tracks", "children": [
                {"OTIO_SCHEMA": "Track.1", "name": "V1", "kind": "Video", "children": clips}]}}


def thumb_from(src: Path, out: Path, probe: dict | None = None) -> str:
    t = 1.0 if (probe or {}).get("duration", 0) and probe["duration"] > 2 else 0.0
    return str(extract_frame(src, t, out, width=480))


def mid_phash(src: Path, probe: dict) -> str | None:
    """Perceptual hash of the midpoint frame (used for duplicate + IG<->local matching)."""
    from .probe import dhash
    dur = probe.get("duration") or 0
    fw, fh = _frame_dims(probe)
    r = run([ffmpeg_bin(), "-v", "error", "-ss", f"{dur / 2:.2f}", "-i", str(src), "-frames:v", "1",
             "-vf", f"scale={fw}:{fh}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], 120)
    if r.returncode != 0 or len(r.stdout) < fw * fh * 3:
        return None
    arr = np.frombuffer(r.stdout, dtype=np.uint8)[: fw * fh * 3].reshape(fh, fw, 3)
    return dhash(Image.fromarray(arr))
