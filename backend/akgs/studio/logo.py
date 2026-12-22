"""The Insta360 mark on every video (his rule, 22 Dec 2026): a video that already carries it is left alone, the others get it.

The picture is the word from one of his own 4K exports, in the size and place where the camera app puts it. The camera model is not written:
the files do not say which camera filmed them."""
from __future__ import annotations

import base64
from pathlib import Path

import cv2
import numpy as np

from ..config import get_config
from ..media import probe as P

W, X, Y = 304 / 2160, 184 / 2160, 568 / 3840          # width and place as a share of the picture
FOUND = 0.62                                          # correlation with the word; measured on his Reels
CONTRAST = 6.0                                        # grey levels of edge that must stand still where the word is
_W = 540


def png() -> Path:
    p = get_config().sub("studio") / "insta360.png"
    data = base64.b64decode(_PNG)
    if not p.is_file() or p.stat().st_size != len(data):
        p.write_bytes(data)
    return p


def score(path: Path) -> float:
    """How much something that never moves in the picture looks like the word (0-1)."""
    dur = float(P.summarize_probe(P.ffprobe(path)).get("duration") or 0)
    fps = max(0.1, min(2.0, 12 / max(1.0, dur)))
    h = _W * 16 // 9
    r = P.run([P.ffmpeg_bin(), "-v", "error", "-i", str(path), "-an", "-vf", f"fps={fps:.3f},scale={_W}:{h},format=gray", "-frames:v", "14", "-f", "rawvideo", "-"], 300)
    a = np.frombuffer(r.stdout, np.uint8)
    f = a[: len(a) // (_W * h) * _W * h].reshape(-1, h, _W)
    if len(f) < 3:
        return 0.0
    # what is drawn on top keeps its edges in every frame, the road and the sky do not
    edges = np.stack([cv2.magnitude(cv2.Sobel(x, cv2.CV_32F, 1, 0), cv2.Sobel(x, cv2.CV_32F, 0, 1)) for x in f])
    still = np.minimum(np.percentile(edges, 30, axis=0), 255).astype(np.float32)
    word = cv2.imread(str(png()), cv2.IMREAD_UNCHANGED)[:, :, 3]
    best = 0.0
    for w in (52, 60, 68, 76, 84, 92, 104, 118):
        t = cv2.resize(word, (w, round(word.shape[0] * w / word.shape[1])), interpolation=cv2.INTER_AREA)
        t = cv2.copyMakeBorder(t, 3, 3, 3, 3, cv2.BORDER_CONSTANT)
        e = np.minimum(cv2.magnitude(cv2.Sobel(t, cv2.CV_32F, 1, 0), cv2.Sobel(t, cv2.CV_32F, 0, 1)), 255).astype(np.float32)
        for part in (still[: h // 3], still[h * 3 // 4:]):
            m = cv2.matchTemplate(part, e, cv2.TM_CCOEFF_NORMED)
            # an empty black sky has no contrast at all and "matches" anything: only places with real, still edges count
            size = (e.shape[1], e.shape[0])
            mean, sq = (cv2.boxFilter(x, cv2.CV_32F, size, anchor=(0, 0), borderType=cv2.BORDER_CONSTANT) for x in (part, part * part))
            spread = np.sqrt(np.maximum(sq - mean * mean, 0))[: m.shape[0], : m.shape[1]]
            m = np.where(np.isfinite(m) & (spread >= CONTRAST), m, 0)
            best = max(best, float(m.max()))
    return best


def on(path: Path) -> bool:
    return score(path) >= FOUND


_PNG = (
    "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"
)
