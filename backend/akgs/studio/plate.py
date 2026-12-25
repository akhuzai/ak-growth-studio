"""Hide the number plate of the car in a finished video, on every frame, without the blur coming and going.

Blur tools look for the plate anew on each picture, so flames, glare or a turn make them lose it for a moment. Here the plate is fixed to the car:
the movement of the car's body is measured from picture to picture, the plate detector only corrects it, and the whole line is solved at once, forwards
and backwards. A picture in which nothing can be read is therefore still covered, and half a plate found is widened to the whole one.

Detector: YOLOv9 licence plate models of open-image-models (MIT), run by the OpenCV that is already in the app. Everything stays on this computer."""
from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np

from ..media.probe import ffmpeg_bin

WORK = 720                      # width the video is measured at
SEED_EVERY = 6
LOOK_EVERY = 2                  # the fast detector, close to the plate; the car's movement carries it over the pictures between
FINE_EVERY = 6                  # the slower, more exact detector
GROW_X, GROW_Y = .10, .22       # the blur is this much larger than the plate, on each side
LOST = .45                      # position not known better than this many plate widths: not claimed to be covered


class Detector:
    def __init__(self, fast: Path, fine: Path):
        self.nets = [(cv2.dnn.readNetFromONNX(str(fast)), 384), (cv2.dnn.readNetFromONNX(str(fine)), 608)]

    def __call__(self, im: np.ndarray, which: int = 0, floor: float = .1) -> list[tuple]:
        """[(x1, y1, x2, y2, sureness)] in pixels of `im`."""
        net, s = self.nets[which]
        h, w = im.shape[:2]
        r = min(s / h, s / w)
        nw, nh = max(1, round(w * r)), max(1, round(h * r))
        dx, dy = (s - nw) // 2, (s - nh) // 2
        c = np.full((s, s, 3), 114, np.uint8)
        c[dy:dy + nh, dx:dx + nw] = cv2.resize(im, (nw, nh), interpolation=cv2.INTER_AREA if r < 1 else cv2.INTER_LINEAR)
        net.setInput(cv2.dnn.blobFromImage(c, 1 / 255, swapRB=True))
        o = np.asarray(net.forward()).reshape(-1, 7)
        return [((x1 - dx) / r, (y1 - dy) / r, (x2 - dx) / r, (y2 - dy) / r, float(p)) for _, x1, y1, x2, y2, _, p in o.tolist() if p >= floor]

    def crop(self, im: np.ndarray, cx: float, cy: float, side: float, which: int, floor: float = .1) -> list[tuple]:
        h, w = im.shape[:2]
        side = int(min(max(side, 96), max(h, w)))
        x0, y0 = int(np.clip(cx - side / 2, 0, max(0, w - side))), int(np.clip(cy - side / 2, 0, max(0, h - side)))
        return [(a + x0, b + y0, c + x0, d + y0, p) for a, b, c, d, p in self(im[y0:y0 + side, x0:x0 + side], which, floor)]


def frames(src: Path, size: tuple[int, int]):
    """Pictures of the video at this size, one after another."""
    w, h = size
    p = subprocess.Popen([ffmpeg_bin(), "-v", "error", "-i", str(src), "-map", "0:v:0", "-vf", f"scale={w}:{h}:flags=area", "-fps_mode", "passthrough",
                          "-f", "rawvideo", "-pix_fmt", "bgr24", "pipe:1"], stdout=subprocess.PIPE, bufsize=w * h * 3)
    try:
        while True:
            b = p.stdout.read(w * h * 3)
            if len(b) < w * h * 3:
                return
            yield np.frombuffer(b, np.uint8).reshape(h, w, 3)
    finally:
        p.stdout.close()
        p.kill()
        p.wait()


# --------------------------------------------------------------------------- 1. where is the car's own plate, roughly
def _tiles(w: int, h: int) -> list[tuple[int, int, int]]:
    s = min(w, h)
    along = max(w, h) - s
    n = 1 + int(np.ceil(along / (s * .45))) if along else 1
    return [((round(along * i / max(1, n - 1)), 0, s) if w > h else (0, round(along * i / max(1, n - 1)), s)) for i in range(n)]


def _sized(d: tuple, w: int) -> bool:
    bw, bh = d[2] - d[0], d[3] - d[1]
    return bw > w * .018 and bh > 3 and 1.0 <= bw / bh <= 9


def main_line(seeds: list[tuple], cuts: list[int], w: int) -> list[tuple]:
    """The plate that stays with the picture for longest: [(frame, cx, cy, width, sureness)]. Labels, signs and other cars do not make a long line."""
    if not seeds:
        return []
    s = np.array(sorted(seeds))
    k, x, y, bw, p = s.T
    shot = np.searchsorted(cuts, k, side="right")
    gain = p * np.clip(np.sqrt(bw / (.12 * w)), .35, 1.4)
    best, back = gain.copy(), np.full(len(s), -1)
    for j in range(1, len(s)):
        i = np.arange(j)
        dt = k[j] - k[i]
        size = np.minimum(bw[i], bw[j])
        move = np.hypot(x[i] - x[j], y[i] - y[j]) / size / np.sqrt(np.maximum(dt, 1) / SEED_EVERY)
        grow = np.abs(np.log(bw[i] / bw[j])) / np.sqrt(np.maximum(dt, 1) / SEED_EVERY)
        cost = .25 * move + .6 * grow
        cost = np.where(shot[i] == shot[j], cost, .3 * np.abs(x[i] - x[j]) / w)      # after a cut the picture may be another one
        v = np.where(dt > 0, best[i] - cost, -1e9)
        b = int(np.argmax(v))
        if v[b] > 0:
            best[j], back[j] = gain[j] + v[b], b
    j, out = int(np.argmax(best)), []
    while j >= 0:
        out.append(tuple(s[j]))
        j = back[j]
    return out[::-1]


def _guess(line: list[tuple], cuts: list[int], n: int) -> np.ndarray:
    """(n, 3) rough cx, cy, width: between the nearest finds of the same shot, NaN in a shot without any."""
    out = np.full((n, 3), np.nan)
    a = np.array(line)
    edges = [0, *cuts, n]
    for lo, hi in zip(edges, edges[1:]):
        m = (a[:, 0] >= lo) & (a[:, 0] < hi)
        if m.any():
            for c in range(3):
                out[lo:hi, c] = np.interp(np.arange(lo, hi), a[m, 0], a[m, c + 1])
    return out


# --------------------------------------------------------------------------- 2. how the body of the car moves
def body_motion(a: np.ndarray, b: np.ndarray, cx: float, cy: float, bw: float) -> tuple[np.ndarray, float]:
    """(2x3 movement of the car's rear from grey picture a to b, how much to doubt it: 1 = good)."""
    h, w = a.shape
    x0, x1, y0, y1 = (int(np.clip(v, 0, m)) for v, m in ((cx - 1.7 * bw, w), (cx + 1.7 * bw, w), (cy - 1.9 * bw, h), (cy + .35 * bw, h)))
    still = np.float64([[1, 0, 0], [0, 1, 0]])
    if x1 - x0 < 24 or y1 - y0 < 24:
        return still, 60.
    mask = np.zeros((h, w), np.uint8)
    mask[y0:y1, x0:x1] = 255
    p = cv2.goodFeaturesToTrack(a, 220, .004, max(4, bw / 22), mask=mask, blockSize=5)
    if p is None or len(p) < 10:
        return still, 60.
    lk = {"winSize": (21, 21), "maxLevel": 4, "criteria": (3, 20, .02)}
    q, ok, _ = cv2.calcOpticalFlowPyrLK(a, b, p, None, **lk)
    r, ok2, _ = cv2.calcOpticalFlowPyrLK(b, a, q, None, **lk)
    good = (ok.ravel() > 0) & (ok2.ravel() > 0) & (np.linalg.norm((p - r).reshape(-1, 2), axis=1) < .8)
    if good.sum() < 10:
        return still, 60.
    m, inl = cv2.estimateAffinePartial2D(p[good], q[good], method=cv2.RANSAC, ransacReprojThreshold=1.2, maxIters=800, confidence=.995)
    if m is None:
        return still, 60.
    n, share = int(inl.sum()), float(inl.mean())
    if n < 8 or share < .3 or not .8 < np.hypot(m[0, 0], m[1, 0]) < 1.25:
        return still, 60.
    return m, 1. + 3 * max(0., .7 - share) / .4 + (12 / n if n < 24 else 0)


# --------------------------------------------------------------------------- 3. one line through everything
def solve(step: np.ndarray, doubt: np.ndarray, at: np.ndarray, seen: np.ndarray, trust: np.ndarray, scale: float, n: int, rounds: int = 12) -> tuple[np.ndarray, np.ndarray]:
    """Least squares over the whole video: x[k+1] - x[k] = step[k] (error `doubt`), x[at] = seen (error 1/trust; one that disagrees with the car's
    movement loses its say). -> (x, its own uncertainty)."""
    wf = 1 / doubt ** 2
    w = trust ** 2
    x = np.zeros(n)
    var = np.zeros(n)
    for it in range(rounds):
        d, rhs = np.full(n, 1e-9), np.zeros(n)
        np.add.at(d, at, w)
        np.add.at(rhs, at, w * seen)
        d[:-1] += wf
        d[1:] += wf
        rhs[:-1] -= wf * step
        rhs[1:] += wf * step
        # forwards and backwards elimination of the three-diagonal system; both together also give the variance
        f, g = d.copy(), rhs.copy()
        for i in range(1, n):
            m = wf[i - 1] / f[i - 1]
            f[i] -= m * wf[i - 1]
            g[i] += m * g[i - 1]
        e = d.copy()
        for i in range(n - 2, -1, -1):
            e[i] -= wf[i] ** 2 / e[i + 1]
        x[-1] = g[-1] / f[-1]
        for i in range(n - 2, -1, -1):
            x[i] = (g[i] + wf[i] * x[i + 1]) / f[i]
        var = 1 / np.maximum(f + e - d, 1e-12)
        off = np.abs(x[at] - seen) * trust / max(scale, 1e-9)
        w = trust ** 2 / (1 + (off / (6 if it < 3 else 2.5)) ** 2) ** 2
    return x, np.sqrt(var)


def track(src: Path, size: tuple[int, int], detect: Detector, on: Callable[[float], None] | None = None) -> dict | None:
    """{"box": (n, 5) cx, cy, w, h, angle for every picture in pixels of the video (NaN = no plate there), ...}, or None when no plate is found."""
    W, H = size
    w = min(WORK, W)
    h = round(H * w / W / 2) * 2
    on = on or (lambda _x: None)
    seeds, cuts, n, small = [], [], 0, None
    tiles = _tiles(w, h)
    for k, im in enumerate(frames(src, (w, h))):
        g = cv2.resize(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), (36, 64), interpolation=cv2.INTER_AREA).astype(np.float32)
        if small is not None and np.abs(g - small).mean() > 22 and np.corrcoef(g.ravel(), small.ravel())[0, 1] < .75:
            cuts.append(k)
        small = g
        if k % SEED_EVERY == 0 or (cuts and cuts[-1] == k):
            for x0, y0, s in tiles:
                seeds += [(k, (d[0] + d[2]) / 2 + x0, (d[1] + d[3]) / 2 + y0, d[2] - d[0], d[4]) for d in detect(im[y0:y0 + s, x0:x0 + s], 0, .2) if _sized(d, w)]
        n = k + 1
        if k % 30 == 0:
            on(min(.3, k / 9000))
    line = main_line(seeds, cuts, w)
    if n < 3 or sum(p[4] for p in line) < 1.2 or len(line) < 3:
        return None
    guess = _guess(line, cuts, n)
    motion, doubt = np.tile(np.float64([[1, 0, 0], [0, 1, 0]]), (n - 1, 1, 1)), np.full(n - 1, 60.)
    obs: list[tuple] = []
    todo = np.ones(n, bool)
    for attempt in range(2):                                     # the second time only where the first guess was off
        prev = None
        for k, im in enumerate(frames(src, (w, h))):
            if not todo[k]:
                prev = None
                continue
            g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
            cx, cy, bw = guess[k]
            if prev is not None and k not in cuts and np.isfinite(guess[k - 1]).all() and k - 1 < n - 1:
                motion[k - 1], doubt[k - 1] = body_motion(prev, g, *guess[k - 1])
            prev = g
            if np.isfinite(cx):
                found = [(d, 1.) for d in detect.crop(im, cx, cy, 6.5 * bw, 0)] if k % LOOK_EVERY == 0 else []
                if k % FINE_EVERY == 0:
                    found += [(d, 1.5) for d in detect.crop(im, cx, cy, 3.6 * bw, 1)]
                for d, better in found:
                    dw = d[2] - d[0]
                    if _sized(d, w) and .45 < dw / bw < 2.2 and abs((d[0] + d[2]) / 2 - cx) < 1.1 * bw and abs((d[1] + d[3]) / 2 - cy) < .8 * bw:
                        obs.append((k, *d[:4], d[4] * better))
            if k % 30 == 0:
                on(.3 + .35 * (attempt + k / n) / 1)
        if len(obs) < 3:
            return None
        o = np.array(obs)
        at = o[:, 0].astype(int)
        ox, oy, ow = (o[:, 1] + o[:, 3]) / 2, (o[:, 2] + o[:, 4]) / 2, o[:, 3] - o[:, 1]
        typical = np.where(np.isfinite(guess[:, 2]), guess[:, 2], np.nanmedian(guess[:, 2]))
        unit = typical[:-1] * .006 * doubt
        trust = np.clip(o[:, 5], .1, 1.3)
        grow, turn = np.log(np.hypot(motion[:, 0, 0], motion[:, 1, 0])), np.arctan2(motion[:, 1, 0], motion[:, 0, 0])
        lw, _ = solve(grow, .004 * doubt, at, np.log(ow), trust / .10, 1., n)
        c = np.nan_to_num(guess[:, :2], nan=0.)
        for _ in range(3):                                       # the step depends a little on where the plate is
            step = np.einsum("nij,nj->ni", motion[:, :, :2], c[:-1]) + motion[:, :, 2] - c[:-1]
            cx, sx = solve(step[:, 0], unit, at, ox, trust / (.05 * typical[at]), 1., n)
            cy, sy = solve(step[:, 1], unit, at, oy, trust / (.035 * typical[at]), 1., n)
            c = np.stack([cx, cy], 1)
        bw = np.exp(lw)
        far = np.hypot(cx - guess[:, 0], cy - guess[:, 1]) / bw
        lost = ~np.isfinite(guess[:, 0]) | (np.maximum(sx, sy) > LOST * bw)
        off = ~lost & (far > .35)
        if attempt or not off.any():
            break
        guess = np.where(lost[:, None], np.nan, np.stack([cx, cy, bw], 1))
        todo = np.convolve(off, np.ones(7), "same") > 0
        obs = [x for x in obs if not todo[int(x[0])]]
    # the angle: from how the body turns, brought back slowly to level (his camera sits on the car, the plate is level most of the time)
    ang, _ = solve(turn, np.radians(.12) * doubt, np.arange(n), np.zeros(n), np.full(n, 1 / np.radians(12)), 1., n, rounds=1)
    # the whole plate, not the half that was found: how far the finds reach from the line, as a share of its width
    keep = (trust > .3) & (np.abs(ox - cx[at]) < .5 * bw[at]) & (np.abs(oy - cy[at]) < .3 * bw[at])
    if keep.sum() < 3:
        keep = np.ones(len(o), bool)
    reach = [np.percentile((o[keep, i] - (cx, cy)[j][at[keep]]) / bw[at[keep]], q) for i, j, q in ((1, 0, 6), (3, 0, 94), (2, 1, 8), (4, 1, 92))]
    extra = np.clip(np.stack([sx, sy], 1) / bw[:, None], 0, .25)
    pw, ph = (reach[1] - reach[0]) * bw, (reach[3] - reach[2]) * bw
    mx, my = (reach[0] + reach[1]) / 2 * bw, (reach[2] + reach[3]) / 2 * bw
    X, Y = cx + mx * np.cos(ang) - my * np.sin(ang), cy + mx * np.sin(ang) + my * np.cos(ang)
    box = np.stack([X, Y, pw * (1 + 2 * GROW_X) + 2 * extra[:, 0] * bw, ph * (1 + 2 * GROW_Y) + 2 * extra[:, 1] * bw, np.degrees(ang)], 1)
    box[lost] = np.nan
    s = W / w
    box[:, :4] *= s
    return {"box": box, "cuts": cuts, "seen": len(set(at.tolist())) / n, "covered": float(np.mean(~lost)), "lost": np.flatnonzero(lost).tolist(), "frames": n, "again": attempt}


# --------------------------------------------------------------------------- 4. the blur
def hide(im: np.ndarray, box: np.ndarray) -> None:
    """Blur one plate in place: about six colour patches wide, so no digit can be brought back, with soft round edges outside the plate."""
    if not np.isfinite(box).all():
        return
    cx, cy, bw, bh, ang = box
    H, W = im.shape[:2]
    soft = max(2., bh * .16)
    a = np.radians(ang)
    rx = abs(np.cos(a)) * bw / 2 + abs(np.sin(a)) * bh / 2 + 2 * soft
    ry = abs(np.sin(a)) * bw / 2 + abs(np.cos(a)) * bh / 2 + 2 * soft
    x0, x1, y0, y1 = max(0, int(cx - rx)), min(W, int(cx + rx) + 1), max(0, int(cy - ry)), min(H, int(cy + ry) + 1)
    if x1 - x0 < 4 or y1 - y0 < 4:
        return
    roi = im[y0:y1, x0:x1]
    h, w = roi.shape[:2]
    tiny = cv2.resize(roi, (max(3, round(7 * w / bw)), max(2, round(2 * h / bh))), interpolation=cv2.INTER_AREA)
    flat = cv2.GaussianBlur(cv2.resize(tiny, (w, h), interpolation=cv2.INTER_CUBIC), (0, 0), max(1., bh * .18))
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    dx, dy = xx - cx, yy - cy
    u, v = np.abs(dx * np.cos(a) + dy * np.sin(a)), np.abs(-dx * np.sin(a) + dy * np.cos(a))
    r = bh * .22
    out = np.hypot(np.maximum(u - bw / 2 + r, 0), np.maximum(v - bh / 2 + r, 0)) + np.minimum(np.maximum(u - bw / 2 + r, v - bh / 2 + r), 0) - r
    m = np.clip(1 - out / soft, 0, 1)[..., None]
    roi[:] = (roi * (1 - m) + flat * m + .5).astype(np.uint8)
