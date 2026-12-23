"""Instagram-ready copy of a video for upload through the official Graph API.

Meta's published Reels limits for API uploads (developers.facebook.com, IG User media reference): file size 300 MB
max, horizontal resolution 1920 px max, 23-60 fps, H.264/HEVC, AAC audio, video bitrate up to 25 Mbps. A file that
already fits is uploaded untouched (byte for byte). Anything that does not fit gets a separate, visually clean copy
at the largest size that fits; the original and its cuts are never modified."""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Callable

from .probe import ffmpeg_bin, ffprobe, summarize_probe

MAX_BYTES = 280 * 1024 * 1024  # Meta's limit is 300 MB; keep a safety margin
MAX_WIDTH = 1920
MAX_VIDEO_BPS = 24_000_000  # Meta's limit is 25 Mbps
TARGET_BYTES = 255 * 1024 * 1024


def check(probe: dict) -> list[str]:
    """Reasons the file would not be accepted as is (empty list = fits)."""
    why = []
    w = probe.get("width") or 0
    if w > MAX_WIDTH:
        why.append(f"width {w}px is over {MAX_WIDTH}px")
    if (probe.get("size") or 0) > MAX_BYTES:
        why.append(f"{(probe['size'] or 0) // 1048576} MB is over 300 MB")
    if (probe.get("bit_rate") or 0) > MAX_VIDEO_BPS + 192_000:
        why.append(f"bitrate {(probe['bit_rate'] or 0) / 1e6:.0f} Mbps is over 25 Mbps")
    fps = probe.get("fps") or 0
    if fps and not 23 <= fps <= 60:
        why.append(f"{fps} fps is outside 23-60")
    if probe.get("vcodec") not in ("h264", "hevc"):
        why.append(f"codec {probe.get('vcodec')} is not H.264/HEVC")
    if probe.get("has_audio") and probe.get("acodec") != "aac":
        why.append("audio is not AAC")
    return why


def _build(src: Path, dst: Path, probe: dict, crf: int, maxrate: int, portrait: int = 1080) -> list[str]:
    w, h = probe.get("width") or 0, probe.get("height") or 0
    limit = portrait if h >= w else MAX_WIDTH
    vf = f"scale={limit}:-2:flags=lanczos" if w > limit else "scale=trunc(iw/2)*2:trunc(ih/2)*2"
    cmd = [ffmpeg_bin(), "-v", "error", "-y", "-nostats", "-progress", "pipe:1", "-i", str(src),
           "-map", "0:v:0", "-map", "0:a:0?", "-vf", vf,
           "-c:v", "libx264", "-preset", "medium", "-profile:v", "high", "-pix_fmt", "yuv420p", "-crf", str(crf),
           "-maxrate", str(maxrate), "-bufsize", str(maxrate * 2)]
    fps = probe.get("fps") or 0
    if fps > 60:
        cmd += ["-r", "30"]
    elif fps and fps < 23:
        cmd += ["-r", "24"]
    return cmd + ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-map_metadata", "-1", "-map_chapters", "-1",
                  "-movflags", "+faststart", "-f", "mp4", "-brand", "mp42", str(dst)]


def _is_quicktime(path: Path) -> bool:
    try:
        tags = (ffprobe(path).get("format") or {}).get("tags") or {}
    except Exception:
        return False
    return str(tags.get("major_brand", "")).strip().lower() == "qt"


def ensure_api_ready(src: Path, out_dir: Path, name: str, on_progress: Callable[[int, str], None] | None = None,
                     portrait: int = 1080) -> tuple[Path, str | None]:
    """(path to upload, note). Same path and note None when the file already fits. `portrait` = the widest an upright copy may be."""
    probe = summarize_probe(ffprobe(src))
    probe["size"] = probe.get("size") or src.stat().st_size
    why = check(probe)
    if not why and (probe.get("height") or 0) >= (probe.get("width") or 0) > portrait:
        why = [f"width {probe['width']}px is over {portrait}px"]
    out_dir.mkdir(parents=True, exist_ok=True)
    dst = out_dir / f"{name}.mp4"
    if not why:
        if _is_quicktime(src):  # a .MP4 name on a QuickTime container: re-wrap as real MP4, no re-encode
            cmd = [ffmpeg_bin(), "-v", "error", "-y", "-i", str(src), "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy",
                   "-map_metadata", "-1", "-map_chapters", "-1", "-movflags", "+faststart", "-f", "mp4", "-brand", "mp42", str(dst)]
            if subprocess.run(cmd, capture_output=True, text=True).returncode == 0:
                return dst, "QuickTime container re-wrapped as MP4 (no re-encode)"
            dst.unlink(missing_ok=True)
        return src, None
    if dst.exists() and dst.stat().st_mtime >= src.stat().st_mtime and dst.stat().st_size <= MAX_BYTES:
        return dst, "; ".join(why)
    dur = probe.get("duration") or 0
    maxrate = MAX_VIDEO_BPS - 2_000_000  # 22 Mbps: as sharp as the limit allows
    if dur:
        maxrate = int(min(maxrate, TARGET_BYTES * 8 / dur - 200_000))
    maxrate = max(maxrate, 2_000_000)
    for crf in (16, 20, 24):
        cmd = _build(src, dst, probe, crf, maxrate, portrait)
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        for line in proc.stdout:  # type: ignore[union-attr]
            if line.startswith("out_time_us=") and dur and on_progress:
                try:
                    pct = min(99, int(int(line.split("=")[1]) / 1e6 / dur * 100))
                    on_progress(pct, f"making an Instagram-ready copy {pct}% · نجهز نسخة تناسب إنستقرام")
                except ValueError:
                    pass
        err = proc.stderr.read()  # type: ignore[union-attr]
        if proc.wait() != 0:
            dst.unlink(missing_ok=True)
            raise RuntimeError(f"could not make an Instagram-ready copy: {err[-300:]}")
        if dst.stat().st_size <= MAX_BYTES:
            return dst, "; ".join(why)
        maxrate = int(maxrate * 0.8)
    dst.unlink(missing_ok=True)
    raise RuntimeError("could not get the copy under Instagram's 300 MB limit")
