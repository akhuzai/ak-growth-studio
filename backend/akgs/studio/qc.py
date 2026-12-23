"""Deterministic QC of a rendered recut. Any failure keeps it a draft, with the reasons listed."""
from __future__ import annotations

import re
from pathlib import Path

from ..media import probe as P

MAX_SHARE = 0.8          # one source Reel may not fill 80 % or more of a recut (near-duplicate)
MIN_S, MAX_S = 15.0, 45.0
MENTION = re.compile(r"(?<![\w.])@[A-Za-z0-9_.]{2,30}")
TAG = re.compile(r"(?<![\w&])#[\w\u0600-\u06FF]+")


def source_share(sources: list[dict]) -> tuple[float, int]:
    per: dict[str, float] = {}
    for s in sources:
        per[s["key"]] = per.get(s["key"], 0.0) + float(s["out"]) - float(s["in"])
    tot = sum(per.values()) or 1.0
    return max(per.values(), default=1.0) / tot, len(per)


def diversity_ok(sources: list[dict]) -> bool:
    share, n = source_share(sources)
    return n >= 2 and share < MAX_SHARE


def text_checks(title: str, description: str) -> list[tuple[str, bool, str]]:
    tags = TAG.findall(description or "")
    return [
        ("title", bool(title.strip()) and len(title) <= 100 and "@" not in title and "#" not in title,
         f"{len(title)} chars, no @ or # in the title"),
        ("description_mentions", not MENTION.search(description or ""), "no @mentions"),
        ("hashtags", "#Shorts" in tags and len(tags) <= 4, f"{len(tags)} hashtags incl. #Shorts (max 3 + #Shorts)"),
    ]


def _audio_peak_db(path: Path) -> float | None:
    r = P.run([P.ffmpeg_bin(), "-v", "info", "-nostats", "-i", str(path), "-vn", "-af", "volumedetect", "-f", "null", "-"], 300)
    m = re.search(r"max_volume:\s*(-?[\d.]+) dB", r.stderr.decode(errors="ignore"))
    return float(m.group(1)) if m else None


def _black(path: Path) -> list[list[float]]:
    r = P.run([P.ffmpeg_bin(), "-v", "info", "-nostats", "-i", str(path), "-an", "-vf",
               "blackdetect=d=0.5:pix_th=0.10", "-f", "null", "-"], 300)
    return [[float(a), float(b)] for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", r.stderr.decode(errors="ignore"))]


def _silences(path: Path) -> list[float]:
    """Lengths of stretches with no sound at all (a clip whose source has no / shorter audio), not just quiet ones."""
    r = P.run([P.ffmpeg_bin(), "-v", "info", "-nostats", "-i", str(path), "-vn", "-af", "silencedetect=n=-70dB:d=1",
               "-f", "null", "-"], 300)
    return [float(x) for x in re.findall(r"silence_duration:\s*([\d.]+)", r.stderr.decode(errors="ignore"))]


def check(path: Path, side: dict, *, width: int, height: int, known_cars: dict[str, str | None],
          limits: tuple[float, float] = (MIN_S, MAX_S), extra: list[tuple[str, bool, str]] | None = None, fps: int = 30) -> dict:
    """`extra` = the caller's own checks. It replaces the several-Reels rule (rescue: one Reel, compared with the original)."""
    checks: list[tuple[str, bool, str]] = []
    if not path.is_file():
        return {"passed": False, "checks": [{"name": "file", "ok": False, "detail": "not rendered"}], "reasons": ["file: not rendered"]}
    pr = P.summarize_probe(P.ffprobe(path))
    dur = float(pr.get("duration") or 0)
    checks.append(("resolution", (pr.get("width"), pr.get("height")) == (width, height), f"{pr.get('width')}x{pr.get('height')}"))
    checks.append(("fps", abs(float(pr.get("fps") or 0) - fps) < 0.6, f"{pr.get('fps')} fps"))
    checks.append(("duration", limits[0] - 0.3 <= dur <= limits[1] + 0.3, f"{dur:.1f} s ({limits[0]:.0f}-{limits[1]:.0f})"))
    checks.append(("audio_present", bool(pr.get("has_audio")), "original sound track"))
    peak = _audio_peak_db(path) if pr.get("has_audio") else None
    checks.append(("audio_level", peak is not None and -40 < peak < -0.05, f"peak {peak} dBFS (not silent, not clipped)"))
    silent = _silences(path) if pr.get("has_audio") else []
    checks.append(("silence", not silent, f"{len(silent)} stretch(es) without any sound > 1 s"))
    black = _black(path)
    checks.append(("black_frames", not black, f"{len(black)} black stretch(es) > 0.5 s"))
    bad = [s for s in side.get("sources", []) if s.get("label") and s["label"] != known_cars.get(s["key"])]
    checks.append(("labels", not bad, "every car label matches a known fact/caption" if not bad else
                   f"label not backed by a fact: {[s['label'] for s in bad]}"))
    if extra is None:
        share, n = source_share(side.get("sources", []))
        checks.append(("source_diversity", n >= 2 and share < MAX_SHARE, f"{n} Reels, largest share {share:.0%} (< 80%)"))
    else:
        checks += extra
    checks += text_checks(side.get("title", ""), side.get("description", ""))
    out = [{"name": a, "ok": bool(b), "detail": c} for a, b, c in checks]
    reasons = [f"{c['name']}: {c['detail']}" for c in out if not c["ok"]]
    return {"passed": not reasons, "checks": out, "reasons": reasons, "duration": round(dur, 2)}
