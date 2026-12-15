"""FFprobe metadata, file classification, thumbnails, proxies, perceptual hashing."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image

VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".mts", ".m2ts", ".mxf", ".webm"}
PHOTO_EXT = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".tif", ".tiff"}
RAW_EXT = {".dng", ".cr2", ".cr3", ".arw", ".nef", ".raf", ".orf", ".rw2"}
PROPRIETARY = {".insv": "Insta360 video - export to MP4 (flat reframe or 360 equirect) in Insta360 Studio first",
               ".insp": "Insta360 photo - export to JPG in Insta360 Studio first",
               ".lrv": "Insta360/GoPro low-res proxy - ignored (original is analysed instead)",
               ".thm": "camera thumbnail sidecar - ignored", ".braw": "Blackmagic RAW - export to MOV/MP4 first",
               ".r3d": "RED RAW - export to MOV/MP4 first"}
MAX_FILE_BYTES = 200 * 1024 ** 3  # 200 GB sanity cap


def _bundled(name: str) -> str | None:
    """ffmpeg/ffprobe shipped inside the app (PyInstaller sidecar: <bundle>/ffbin)."""
    import sys
    base = getattr(sys, "_MEIPASS", None)
    if not base:
        return None
    p = Path(base) / "ffbin" / (name + (".exe" if os.name == "nt" else ""))
    return str(p) if p.exists() else None


def _pick(env: str, name: str) -> str:
    v = os.environ.get(env)
    if v and Path(v).exists():
        return v
    return _bundled(name) or shutil.which(name) or next(
        (c for c in (f"/opt/homebrew/bin/{name}", f"/usr/local/bin/{name}") if Path(c).exists()), name)


def ffmpeg_bin() -> str:
    return _pick("AKGS_FFMPEG", "ffmpeg")


def ffprobe_bin() -> str:
    return _pick("AKGS_FFPROBE", "ffprobe")


def tools_available() -> dict:
    out = {}
    for name, b in (("ffmpeg", ffmpeg_bin()), ("ffprobe", ffprobe_bin())):
        try:
            r = subprocess.run([b, "-version"], capture_output=True, text=True, timeout=10)
            out[name] = r.stdout.splitlines()[0] if r.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired):
            out[name] = None
    return out


def classify(path: Path) -> tuple[str | None, str | None]:
    ext = path.suffix.lower()
    if ext in VIDEO_EXT:
        return "video", None
    if ext in PHOTO_EXT:
        return "photo", None
    if ext in RAW_EXT:
        return "photo", "raw"
    if ext in PROPRIETARY:
        return None, PROPRIETARY[ext]
    return None, None


def run(cmd: list[str], timeout: int = 600) -> subprocess.CompletedProcess:
    # Never shell=True; paths are passed as argv, so filenames cannot inject commands.
    return subprocess.run(cmd, capture_output=True, timeout=timeout)


def ffprobe(path: Path) -> dict:
    r = run([ffprobe_bin(), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)], 120)
    if r.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {r.stderr.decode(errors='ignore')[:300]}")
    return json.loads(r.stdout or b"{}")


def summarize_probe(p: dict) -> dict:
    fmt = p.get("format", {})
    v = next((s for s in p.get("streams", []) if s.get("codec_type") == "video"), {})
    a = next((s for s in p.get("streams", []) if s.get("codec_type") == "audio"), {})
    fps = None
    if v.get("avg_frame_rate") and v["avg_frame_rate"] != "0/0":
        n, d = v["avg_frame_rate"].split("/")
        fps = round(float(n) / float(d), 3) if float(d) else None
    w, h = v.get("width"), v.get("height")
    rot = 0
    for sd in v.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = int(sd["rotation"])
    if abs(rot) in (90, 270) and w and h:
        w, h = h, w
    spherical = any(sd.get("side_data_type", "").lower().startswith("spherical") for sd in v.get("side_data_list", []) or [])
    equirect_like = bool(w and h and abs(w / h - 2.0) < 0.02 and w >= 2880)
    tags = {**(fmt.get("tags") or {}), **(v.get("tags") or {})}
    created = tags.get("creation_time") or tags.get("com.apple.quicktime.creationdate")
    make = tags.get("com.apple.quicktime.make") or tags.get("make") or tags.get("encoder")
    model = tags.get("com.apple.quicktime.model") or tags.get("model")
    return {
        "duration": float(fmt["duration"]) if fmt.get("duration") else None,
        "width": w, "height": h, "fps": fps, "vcodec": v.get("codec_name"), "pix_fmt": v.get("pix_fmt"),
        "bit_depth": v.get("bits_per_raw_sample"), "color_transfer": v.get("color_transfer"),
        "hdr": v.get("color_transfer") in ("smpte2084", "arib-std-b67"),
        "acodec": a.get("codec_name"), "audio_channels": a.get("channels"), "sample_rate": a.get("sample_rate"),
        "has_audio": bool(a), "size": int(fmt.get("size", 0) or 0), "bit_rate": int(fmt.get("bit_rate", 0) or 0),
        "creation_time": created, "device_make": make, "device_model": model,
        "spherical_360": spherical or equirect_like,
        "aspect": round(w / h, 4) if w and h else None,
        "slow_motion_capable": bool(fps and fps >= 100),
    }


def parse_creation(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def content_hash(path: Path, chunk: int = 4 * 1024 * 1024) -> str:
    """Fast identity hash: size + first/middle/last 4 MB (full hashing of 4K files is too slow)."""
    size = path.stat().st_size
    h = hashlib.sha256(str(size).encode())
    with path.open("rb") as f:
        for off in (0, max(0, size // 2 - chunk // 2), max(0, size - chunk)):
            f.seek(off)
            h.update(f.read(chunk))
    return h.hexdigest()


def dhash(img: Image.Image, size: int = 8) -> str:
    g = img.convert("L").resize((size + 1, size), Image.Resampling.LANCZOS)
    a = np.asarray(g, dtype=np.int16)
    bits = (a[:, 1:] > a[:, :-1]).flatten()
    return "%016x" % int("".join("1" if b else "0" for b in bits), 2)


def hamming(a: str | None, b: str | None) -> int:
    if not a or not b:
        return 64
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def extract_frame(path: Path, t: float, out: Path, width: int = 720) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    r = run([ffmpeg_bin(), "-v", "error", "-y", "-ss", f"{max(0.0, t):.3f}", "-i", str(path), "-frames:v", "1",
             "-vf", f"scale={width}:-2", "-q:v", "3", str(out)], 120)
    if r.returncode != 0 or not out.exists():
        raise RuntimeError(f"frame extraction failed: {r.stderr.decode(errors='ignore')[:200]}")
    return out


def load_photo(path: Path) -> Image.Image:
    ext = path.suffix.lower()
    if ext in RAW_EXT:
        try:
            import rawpy  # type: ignore
            with rawpy.imread(str(path)) as raw:
                try:
                    thumb = raw.extract_thumb()
                    if thumb.format == rawpy.ThumbFormat.JPEG:
                        import io
                        return Image.open(io.BytesIO(thumb.data)).convert("RGB")
                except Exception:  # noqa: BLE001
                    pass
                return Image.fromarray(raw.postprocess(half_size=True))
        except ImportError as e:
            raise RuntimeError("RAW preview needs the optional 'rawpy' package (pip install rawpy)") from e
    if ext in (".heic", ".heif"):
        try:
            import pillow_heif  # type: ignore
            pillow_heif.register_heif_opener()
        except ImportError:
            # Fall back to FFmpeg's HEIF decoder when available.
            tmp = path.with_suffix(".akgs_tmp.jpg")
            try:
                r = run([ffmpeg_bin(), "-v", "error", "-y", "-i", str(path), "-frames:v", "1", str(tmp)], 60)
                if r.returncode == 0 and tmp.exists():
                    img = Image.open(tmp).convert("RGB")
                    img.load()
                    return img
            finally:
                tmp.unlink(missing_ok=True)
            raise RuntimeError("HEIC decode needs 'pillow-heif' (pip install pillow-heif) or FFmpeg 7+ with HEIF")
    img = Image.open(path)
    from PIL import ImageOps
    return ImageOps.exif_transpose(img).convert("RGB")


def make_proxy(src: Path, dst: Path, height: int = 480, hwaccel: str = "auto") -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    base = [ffmpeg_bin(), "-v", "error", "-y"]
    tail = ["-i", str(src), "-vf", f"scale=-2:{height}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
            "-c:a", "aac", "-b:a", "96k", "-ac", "1", "-movflags", "+faststart", str(dst)]
    attempts = [base + (["-hwaccel", hwaccel] if hwaccel and hwaccel != "none" else []) + tail, base + tail]
    err = ""
    for cmd in attempts:
        r = run(cmd, 3600)
        if r.returncode == 0 and dst.exists() and dst.stat().st_size > 0:
            return dst
        err = r.stderr.decode(errors="ignore")[:300]
    raise RuntimeError(f"proxy generation failed: {err}")
