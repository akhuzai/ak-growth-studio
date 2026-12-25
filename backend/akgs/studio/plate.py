"""Hide the number plate of the car in a finished video, on every frame, without the blur coming and going.

Blur tools look for the plate anew on each picture, so flames, glare or a turn make them lose it for a moment. Here the plate is fixed to the car:
the movement of the car's body is measured from picture to picture, the plate detector only corrects it, and the whole line is solved at once, forwards
and backwards. A picture in which nothing can be read is therefore still covered, and half a plate found is widened to the whole one.

Detector: YOLOv9 licence plate models of open-image-models (MIT), run by the OpenCV that is already in the app. Everything stays on this computer."""
from __future__ import annotations

import hashlib
import os
import subprocess
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

import cv2
import numpy as np

from ..media.probe import ffmpeg_bin, ffprobe
from ..models import utcnow

WORK = 720                      # width the video is measured at
SEED_EVERY = 6
LOOK_EVERY = 2                  # the fast detector, close to the plate; the car's movement carries it over the pictures between
FINE_EVERY = 6                  # the slower, more exact detector
EDGE = .012                     # his words, 25 Dec 2026: a sharp box exactly as large as the plate, no soft edge, no shadow. This much of its width is only for safety
MORE = 2                        # besides the main plate: its other half behind a bag, a car ahead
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


def _pipe(src: Path, w: int, h: int, fmt: str, n: int):
    p = subprocess.Popen([ffmpeg_bin(), "-v", "error", "-i", str(src), "-map", "0:v:0", "-vf", f"scale={w}:{h}:flags=area",
                          "-f", "rawvideo", "-pix_fmt", fmt, "pipe:1"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=n)
    try:
        while True:
            b = p.stdout.read(n)
            if len(b) < n:
                if p.wait() != 0:
                    raise RuntimeError("the video could not be read")
                return
            yield b
    finally:
        p.stdout.close()
        p.kill()
        p.wait()


def frames(src: Path, size: tuple[int, int]):
    """Pictures of the video at this size, one after another."""
    w, h = size
    for b in _pipe(src, w, h, "bgr24", w * h * 3):
        yield np.frombuffer(b, np.uint8).reshape(h, w, 3)


# --------------------------------------------------------------------------- 1. where is the car's own plate, roughly
def _tiles(w: int, h: int) -> list[tuple[int, int, int]]:
    s = min(w, h)
    along = max(w, h) - s
    n = 1 + int(np.ceil(along / (s * .45))) if along else 1
    return [((round(along * i / max(1, n - 1)), 0, s) if w > h else (0, round(along * i / max(1, n - 1)), s)) for i in range(n)]


def _sized(d: tuple, w: int) -> bool:
    bw, bh = d[2] - d[0], d[3] - d[1]
    return bw > w * .018 and bh > 3 and 1.15 <= bw / bh <= 9


def main_line(seeds: list[tuple], cuts: list[int], w: int) -> list[tuple]:
    """The plate that stays with the picture for longest: [(frame, cx, cy, width, sureness)]. Labels, signs and other cars do not make a long line."""
    if not seeds:
        return []
    s = np.array(sorted(seeds))
    k, x, y, bw, p = s.T
    shot = np.searchsorted(cuts, k, side="right")
    gain = p * np.clip(np.sqrt(bw / (.12 * w)), .35, 1.05)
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


def _rear(im: np.ndarray, cx: float, cy: float, bw: float) -> tuple | None:
    h, w = im.shape[:2]
    x0, x1, y0, y1 = max(0, int(cx - 1.3 * bw)), min(w, int(cx + 1.3 * bw)), max(0, int(cy - 1.2 * bw)), min(h, int(cy + .4 * bw))
    return (cv2.cvtColor(im[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY), cx - x0, cy - y0, bw) if x1 - x0 > 30 and y1 - y0 > 30 else None


def _same_rear(im: np.ndarray, ref: tuple) -> tuple | None:
    """The same back of the car at another size (a jump in the edit), when the detector reads nothing."""
    g, best = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), (0., None)
    for z in np.geomspace(.3, 2.6, 19):
        t = cv2.resize(ref[0], None, fx=z, fy=z, interpolation=cv2.INTER_AREA if z < 1 else cv2.INTER_LINEAR)
        if min(t.shape) < 20 or t.shape[0] >= g.shape[0] or t.shape[1] >= g.shape[1]:
            continue
        _, v, _, at = cv2.minMaxLoc(cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED))
        if v > best[0]:
            best = (v, (at[0] + ref[1] * z, at[1] + ref[2] * z, ref[3] * z))
    return best[1] if best[0] > .5 else None


def _search(src: Path, size: tuple[int, int], detect: Detector, guess: np.ndarray, lost: np.ndarray, usual: float) -> np.ndarray:
    """A look over the whole picture where the plate is not known: every picture of short gaps, every third one of long gaps."""
    w, h = size
    out, near = guess.copy(), {}
    gap = np.split(np.flatnonzero(lost), np.flatnonzero(np.diff(np.flatnonzero(lost)) > 1) + 1)
    want = {int(k) for g in gap for i, k in enumerate(g) if len(g) <= 12 or i % 3 == 0 or i == len(g) - 1}
    ref = None
    for k, im in enumerate(frames(src, size)):
        if np.isfinite(guess[k]).all() and k + 1 < len(lost) and lost[k + 1]:
            ref = _rear(im, *guess[k])                           # the last sight of the car before the gap
        if k not in want:
            continue
        found = [(d[0] + x0, d[1] + y0, d[2] + x0, d[3] + y0, d[4]) for x0, y0, s in _tiles(w, h) for i in (0, 1) for d in detect(im[y0:y0 + s, x0:x0 + s], i, .3)]
        found = [d for d in found if _sized(d, w) and .25 * usual < d[2] - d[0] < 4 * usual]
        if found:
            d = max(found, key=lambda d: d[4] * np.sqrt(d[2] - d[0]) * (1 - .8 * abs((d[0] + d[2]) / 2 / w - .5)))
            near[k] = ((d[0] + d[2]) / 2, (d[1] + d[3]) / 2, d[2] - d[0])
        elif ref is not None and (same := _same_rear(im, ref)):
            near[k] = same
    for g in gap:
        have = [int(k) for k in g if int(k) in near]
        if have:                                                 # only around a find: where nothing is seen for long there is no plate
            for k in g:
                b = min(have, key=lambda x: abs(x - k))
                if abs(b - k) <= 12:
                    out[k] = near[b]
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
    """{"box": (n, 5) cx, cy, w, h, angle for every picture in pixels of the video (NaN = no plate there), "more": the same for another part or
    another car's plate that is seen for long, ...}, or None when no plate is found."""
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
    first = _follow(src, (w, h), W / w, detect, _guess(line, cuts, n), cuts, n, True, lambda x: on(.3 + .5 * x))
    if first is None:
        return None
    first["more"] = []
    left = seeds
    for i in range(MORE):                                        # what the first line does not explain: the rest of a plate behind a strap or a bag, a car ahead
        for b in [first["box"], *first["more"]]:
            left = [p for p in left if not _within(b[int(p[0])] * w / W, p)]
        line = main_line(left, cuts, w)
        if len(line) < max(8, .12 * n / SEED_EVERY) or np.median([p[4] for p in line]) < .4:
            break
        g = _guess(line, cuts, n)
        k = np.arange(n)
        g[(k < line[0][0] - SEED_EVERY) | (k > line[-1][0] + SEED_EVERY)] = np.nan
        far = np.min(np.abs(k[:, None] - np.array([p[0] for p in line])[None]), axis=1)
        g[far > 24] = np.nan
        more = _follow(src, (w, h), W / w, detect, g, cuts, n, False, lambda x, i=i: on(.8 + .1 * (i + x)))
        if more is None or np.nanmedian(more["box"][:, 2]) > 1.3 * np.nanmedian(first["box"][:, 2]):      # larger than the plate of the car in front of us: a gauge or a title
            break
        first["more"].append(more["box"])
    on(1.)
    return first


def _within(box: np.ndarray, p: tuple) -> bool:
    """Is this find (frame, cx, cy, width, ...) already under the blur?"""
    return bool(np.isfinite(box).all() and abs(p[1] - box[0]) < box[2] / 2 + .2 * p[3] and abs(p[2] - box[1]) < box[3] / 2 + .3 * p[3])


def _follow(src: Path, size: tuple[int, int], s: float, detect: Detector, guess: np.ndarray, cuts: list[int], n: int, main: bool, on: Callable[[float], None]) -> dict | None:
    """One plate through the whole video, from a rough guess of where it is."""
    w, h = size
    still = np.float64([[1, 0, 0], [0, 1, 0]])
    motion, doubt = np.tile(still, (n - 1, 1, 1)), np.full(n - 1, 60.)
    obs: list[tuple] = []
    todo, looks, hits = np.ones(n, bool), np.zeros(n, bool), np.zeros(n, bool)
    for attempt in range(3):                                     # again only where the first guess was off or nothing was known
        prev = None
        for k, im in enumerate(frames(src, (w, h))):
            if not todo[k]:
                prev = None
                continue
            g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
            cx, cy, bw = guess[k]
            if prev is not None and np.isfinite(guess[k - 1]).all():
                motion[k - 1], doubt[k - 1] = body_motion(prev, g, *guess[k - 1])
                if k in cuts and doubt[k - 1] > 1.5:             # a real cut; a flame or a flash looks like one, but the car goes on moving evenly
                    motion[k - 1], doubt[k - 1] = still, 60.
            prev = g
            if np.isfinite(cx):
                found = [(d, 1.) for d in detect.crop(im, cx, cy, 6.5 * bw, 0)] if k % LOOK_EVERY == 0 else []
                if k % FINE_EVERY == 0:
                    found += [(d, 1.5) for d in detect.crop(im, cx, cy, 3.6 * bw, 1)]
                    looks[k] = True
                for d, better in found:
                    dw = d[2] - d[0]
                    if _sized(d, w) and .45 < dw / bw < 2.2 and abs((d[0] + d[2]) / 2 - cx) < 1.1 * bw and abs((d[1] + d[3]) / 2 - cy) < .8 * bw:
                        obs.append((k, *d[:4], d[4] * better))
                        hits[k] |= better > 1 and d[4] >= .35
            if k % 30 == 0:
                on(min(1., (attempt + k / n) / 2))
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
        off = ~lost & (np.nan_to_num(far) > .35)
        if attempt == 2 or not (off.any() or (main and lost.any())) or (attempt and not (main and lost.any())):
            break
        guess = np.where(lost[:, None], np.nan, np.stack([cx, cy, bw], 1))
        if lost.any() and main:                                  # a shot of a few pictures, a jump in the edit: look at each of them with both detectors
            guess = _search(src, (w, h), detect, guess, lost, np.nanmedian(bw))
        todo = np.convolve(off | (lost & np.isfinite(guess[:, 0])), np.ones(7), "same") > 0
        if not todo.any():
            break
        obs = [x for x in obs if not todo[int(x[0])]]
        for k in np.flatnonzero(lost & np.isfinite(guess[:, 0])):
            gx, gy, gw = guess[k]
            obs.append((k, gx - gw / 2, gy - gw * .14, gx + gw / 2, gy + gw * .14, .12))
    for lo, hi in zip([0, *cuts], [*cuts, n]):                   # the exact detector never agrees in this shot: a gauge, a box, a sign - not a plate
        if looks[lo:hi].sum() >= 6 and hits[lo:hi].sum() < .06 * looks[lo:hi].sum():
            lost[lo:hi] = True
    lost |= bw > .85 * w                                         # nothing is that close
    if lost.all():
        return None
    # the angle: from how the body turns, brought back slowly to level (his camera sits on the car, the plate is level most of the time)
    ang, _ = solve(turn, np.radians(.12) * doubt, np.arange(n), np.zeros(n), np.full(n, 1 / np.radians(12)), 1., n, rounds=1)
    for last in (False, True):
        # the whole plate, not the half that was found: how far the finds reach from the line, as a share of its width
        keep = (trust > .3) & (np.abs(ox - cx[at]) < .8 * bw[at]) & (np.abs(oy - cy[at]) < .3 * bw[at])
        if keep.sum() < 3:
            keep = np.ones(len(o), bool)
        part = [(o[keep, i] - (cx, cy)[j][at[keep]]) / bw[at[keep]] for i, j in ((1, 0), (3, 0), (2, 1), (4, 1))]
        reach = [np.percentile(v, q) for v, q in zip(part, (5, 95, 8, 92))]
        wide = trust[keep] > .5                                  # something in front (a mount, a tow strap) hides the rest most of the time: a few sure, wide finds count
        if wide.sum() >= 8:
            m = max(4, int(.015 * wide.sum()))
            reach[0], reach[1] = min(reach[0], max(np.sort(part[0][wide])[m - 1], -1.3)), max(reach[1], min(np.sort(part[1][wide])[-m], 1.3))
        if last:
            break
        # now that its length is known, a short find is the left or the right part of it: put the line where that part belongs, and learn no size from it
        long = (reach[1] - reach[0]) * bw[at]
        short = o[:, 3] - o[:, 1] < .82 * long
        by_left, by_right = o[:, 1] - reach[0] * bw[at], o[:, 3] - reach[1] * bw[at]
        near = np.where(np.abs(by_left - cx[at]) < np.abs(by_right - cx[at]), by_left, by_right)
        sure = trust * np.where(short, .5, 1.)
        lw, _ = solve(grow, .004 * doubt, at, np.log(np.where(short, bw[at], (o[:, 3] - o[:, 1]) / (reach[1] - reach[0]))), np.where(short, .02, sure) / .10, 1., n)
        for _ in range(2):
            step = np.einsum("nij,nj->ni", motion[:, :, :2], c[:-1]) + motion[:, :, 2] - c[:-1]
            cx, sx = solve(step[:, 0], unit, at, np.where(short, near, (by_left + by_right) / 2), sure / (.05 * typical[at]), 1., n)
            cy, sy = solve(step[:, 1], unit, at, oy, sure / (.035 * typical[at]), 1., n)
            c = np.stack([cx, cy], 1)
        bw = np.exp(lw)
    # its exact size, measured in this video and in each shot of it: every car has another plate (long, square, small). From the finds that show all of
    # it, freed from the tilt (a find is an upright box around a tilted plate).
    fw, fh, t = (o[:, 3] - o[:, 1]) / bw[at], (o[:, 4] - o[:, 2]) / bw[at], np.abs(ang[at])
    full = ~short & (trust > .3) & (np.abs(ox - cx[at]) < .3 * bw[at])
    dw, dh = (fw * np.cos(t) - fh * np.sin(t)) / np.cos(2 * t), (fh * np.cos(t) - fw * np.sin(t)) / np.cos(2 * t)

    def size_of(m: np.ndarray) -> tuple[float, float, float, float]:
        pick = m & (o[:, 5] > .6) if (m & (o[:, 5] > .6)).sum() >= 8 else m
        if pick.sum() < 3:
            pick = np.ones(len(o), bool)
        pw, mid = float(np.median(dw[pick])), float(np.median(((ox - cx[at]) / bw[at])[pick]))
        if pick.sum() >= 8 and pw < .8 * (reach[1] - reach[0]):  # most finds are the same part of it: then its length is what the widest sure finds show
            pw, mid = reach[1] - reach[0], (reach[0] + reach[1]) / 2
        return pw, min(max(float(np.median(dh[pick])), .12 * pw), .75 * pw), mid, float(np.median(((oy - cy[at]) / bw[at])[pick]))
    whole = size_of(full)
    g = np.tile(np.float64(whole), (n, 1))                       # width, height, and how far its middle is from the line, in units of bw
    shots = [(lo, hi) for lo, hi in zip([0, *cuts], [*cuts, n]) if hi > lo]
    for lo, hi in shots:
        m = full & (at >= lo) & (at < hi)
        if m.sum() >= 12:
            g[lo:hi] = size_of(m)
    mx, my = g[:, 2] * bw, g[:, 3] * bw
    X, Y = cx + mx * np.cos(ang) - my * np.sin(ang), cy + mx * np.sin(ang) + my * np.cos(ang)
    box = np.stack([X, Y, g[:, 0] * bw, g[:, 1] * bw, np.degrees(ang)], 1)
    known = ~lost & (np.maximum(sx, sy) < .06 * bw)
    box = _to_the_edge(src, (w, h), box, known, shots)
    extra = np.clip(np.stack([sx, sy], 1) - .03 * bw[:, None], 0, .2 * bw[:, None])      # only where the place is less sure
    box[:, 2:4] += 2 * EDGE * box[:, 2:3] + 2 * extra
    box[lost] = np.nan
    box[:, :4] *= s
    return {"box": box, "cuts": cuts, "seen": len(set(at.tolist())) / n, "covered": float(np.mean(~lost)), "lost": np.flatnonzero(lost).tolist(), "frames": n, "again": attempt}


def _to_the_edge(src: Path, size: tuple[int, int], box: np.ndarray, known: np.ndarray, shots: list[tuple[int, int]]) -> np.ndarray:
    """The detector's box is a little loose. Many pictures of the plate, laid on each other, show its real border: the box is drawn to it, shot by shot."""
    pw, ph, view = 260, 130, 1.36
    want: dict[int, int] = {}
    for i, (lo, hi) in enumerate(shots):
        ks = np.flatnonzero(known[lo:hi]) + lo
        if len(ks) >= 12:
            want.update({int(k): i for k in ks[np.unique(np.linspace(0, len(ks) - 1, 60).astype(int))]})
    if not want:
        return box
    pile: dict[int, list] = {}
    last = max(want)
    for k, im in enumerate(frames(src, size)):
        if k in want:
            cx, cy, bw, bh, a = box[k]
            a = np.radians(a)
            m = np.float64([[np.cos(a) * bw * view / pw, -np.sin(a) * bh * view / ph, 0], [np.sin(a) * bw * view / pw, np.cos(a) * bh * view / ph, 0]])
            m[:, 2] = np.float64([cx, cy]) - m[:, :2] @ np.float64([(pw - 1) / 2, (ph - 1) / 2])
            pile.setdefault(want[k], []).append(cv2.warpAffine(im, m, (pw, ph), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE))
        if k >= last:
            break
    out = box.copy()
    for i, p in pile.items():
        mean = cv2.GaussianBlur(np.median(np.stack(p), axis=0).astype(np.float32), (3, 3), 0)
        x0, x1, y0, y1 = _border(mean, view)
        lo, hi = shots[i]
        a = np.radians(box[lo:hi, 4])
        ox, oy = (x0 + x1) / 2 * box[lo:hi, 2], (y0 + y1) / 2 * box[lo:hi, 3]
        out[lo:hi, 0] += ox * np.cos(a) - oy * np.sin(a)
        out[lo:hi, 1] += ox * np.sin(a) + oy * np.cos(a)
        out[lo:hi, 2] *= x1 - x0
        out[lo:hi, 3] *= y1 - y0
    return out


def _border(im: np.ndarray, view: float) -> tuple[float, float, float, float]:
    """Left, right, top, bottom of the plate in the piled picture, as shares of the detector's box (-.5 .. .5 = that box). A side without a clear edge stays."""
    h, w = im.shape[:2]
    res = []
    for flip, (n, inner, outer) in (((False, False), (w, .06, .05)), ((False, True), (w, .06, .05)), ((True, False), (h, .20, .08)), ((True, True), (h, .20, .08))):
        up, end = flip
        pic = im.transpose(1, 0, 2) if up else im                # the side looked for is now a column
        pic = pic[:, ::-1] if end else pic
        step = np.abs(np.gradient(pic, axis=1)).max(2)           # how sharply the colour changes along each row
        across = pic.shape[0]
        a, b = int(across * (.5 - .40 / view)), int(across * (.5 + .40 / view))
        at = n * (.5 - .5 / view)                                # where the detector's side is
        c0, c1 = max(1, int(at - outer * n / view)), int(at + inner * n / view) + 1
        found = []
        for part in np.array_split(np.arange(a, b), 5):          # a wide lens bends the plate: the outermost of five pieces counts
            line = step[part].mean(0)
            seen = line[c0:c1]
            top = seen.max()
            if top < 6 or top < 2.2 * np.median(step[part]):
                continue
            hit = np.flatnonzero(seen >= .6 * top)[0]            # the first strong edge from outside, not the frame around the number
            while hit + 1 < len(seen) and seen[hit + 1] > seen[hit]:
                hit += 1
            found.append(c0 + hit)
        side = -.5 if len(found) < 3 else (np.sort(found)[0] - n / 2) * view / n
        res.append(min(max(side, -.62), -.28))
    return res[0], -res[1], res[2], -res[3]


# --------------------------------------------------------------------------- 4. the blur
def hide(im: np.ndarray, box: np.ndarray) -> None:
    """Blur one plate in place: a sharp box, filled from the plate's own colours only, about six patches wide so no digit can be brought back."""
    if not np.isfinite(box).all():
        return
    cx, cy, bw, bh, ang = (float(v) for v in box)
    H, W = im.shape[:2]
    a = np.radians(ang)
    rx, ry = abs(np.cos(a)) * bw / 2 + abs(np.sin(a)) * bh / 2 + 2, abs(np.sin(a)) * bw / 2 + abs(np.cos(a)) * bh / 2 + 2
    x0, x1, y0, y1 = max(0, int(cx - rx)), min(W, int(cx + rx) + 2), max(0, int(cy - ry)), min(H, int(cy + ry) + 2)
    if x1 - x0 < 3 or y1 - y0 < 3:
        return
    w, h = max(6, round(bw)), max(3, round(bh))
    # from the plate laid flat (w x h) to the picture
    m = np.float64([[np.cos(a) * bw / w, -np.sin(a) * bh / h, 0], [np.sin(a) * bw / w, np.cos(a) * bh / h, 0]])
    m[:, 2] = np.float64([cx, cy]) - m[:, :2] @ np.float64([(w - 1) / 2, (h - 1) / 2]) - (x0, y0)
    roi = im[y0:y1, x0:x1]
    size = (roi.shape[1], roi.shape[0])
    flat = cv2.warpAffine(roi, m, (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
    tiny = cv2.resize(flat, (6, 2), interpolation=cv2.INTER_AREA)
    flat = cv2.GaussianBlur(cv2.resize(tiny, (w, h), interpolation=cv2.INTER_LINEAR), (0, 0), max(1., h * .2), borderType=cv2.BORDER_REPLICATE)
    put = cv2.warpAffine(flat, m, size, flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    dx, dy = xx - cx, yy - cy
    u, v = np.abs(dx * np.cos(a) + dy * np.sin(a)), np.abs(-dx * np.sin(a) + dy * np.cos(a))
    k = np.clip(np.minimum(bw / 2 - u, bh / 2 - v) + .5, 0, 1)   # one pixel, so a tilted edge is not a staircase
    if roi.ndim == 3:
        k = k[..., None]
    roi[:] = (roi * (1 - k) + put * k + .5).astype(np.uint8)


def render(src: Path, out: Path, boxes: list[np.ndarray], probe: dict, on: Callable[[float], None] | None = None) -> None:
    """The same video, same size, same sound, with the plate blurred on every picture. The picture stays in the video's own colour form (no conversion)."""
    w, h, fps = int(probe["width"]), int(probe["height"]), float(probe.get("fps") or 30)
    rate = next((r for v, r in ((29.97, "30000/1001"), (59.94, "60000/1001"), (23.976, "24000/1001")) if abs(fps - v) < .01), f"{fps:g}")
    st = next((x for x in ffprobe(src).get("streams", []) if x.get("codec_type") == "video"), {})
    tags = [a for flag, key in (("-colorspace", "color_space"), ("-color_primaries", "color_primaries"), ("-color_trc", "color_transfer"), ("-color_range", "color_range"))
            if st.get(key) not in (None, "", "unknown") for a in (flag, st[key])]
    cmd = [ffmpeg_bin(), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{w}x{h}", "-r", rate, "-i", "pipe:0", "-i", str(src),
           "-map", "0:v:0", "-map", "1:a:0?", "-c:v", "libx264", "-preset", "medium", "-crf", "15", "-pix_fmt", "yuv420p", *tags,
           "-c:a", "copy", "-movflags", "+faststart", str(out)]
    log, total = out.with_suffix(".log"), len(boxes[0])
    with open(log, "wb") as err:
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err)
        n = 0
        try:
            for b in _pipe(src, w, h, "yuv420p", w * h * 3 // 2):
                im = np.frombuffer(bytearray(b), np.uint8)
                for box in boxes if n < total else ():
                    q, half = w * h // 4, box[n] * (.5, .5, .5, .5, 1)
                    hide(im[:w * h].reshape(h, w), box[n])
                    hide(im[w * h:w * h + q].reshape(h // 2, w // 2), half)
                    hide(im[w * h + q:].reshape(h // 2, w // 2), half)
                p.stdin.write(im.data)
                n += 1
                if on and n % 15 == 0:
                    on(n / max(1, total))
            p.stdin.close()
        except BrokenPipeError:
            pass
        finally:
            code = p.wait()
    why = log.read_text(errors="ignore")[-300:]
    log.unlink(missing_ok=True)
    if code != 0 or n != total:
        out.unlink(missing_ok=True)
        raise RuntimeError(f"the video could not be written ({n} of {total} pictures): {why}")


# --------------------------------------------------------------------------- 5. the button on the approvals page
REPO = "https://github.com/ankandrew/open-image-models/releases/download/assets/"
MODELS = (("yolo-v9-t-384-license-plates-end2end.onnx", "888397b96d761c89db40bc9c305838e8652660f5e282c2cadebbe8d2951a77a8"),
          ("yolo-v9-s-608-license-plates-end2end.onnx", "2b878b38d9aa07b6ddc3ea75c4ffcb39869bc5c218e0a14002f60ab2f7b0be9a"))
PROGRESS: dict[str, float] = {}


def models(transport=None) -> list[Path]:
    """The two detector files (36 MB), fetched once and only as exactly these files."""
    import httpx

    from ..config import get_config
    out = []
    for name, sha in MODELS:
        f = get_config().sub("models") / name
        if not (f.is_file() and hashlib.sha256(f.read_bytes()).hexdigest() == sha):
            with httpx.Client(timeout=120, follow_redirects=True, transport=transport) as c:
                r = c.get(REPO + name)
                r.raise_for_status()
            if hashlib.sha256(r.content).hexdigest() != sha:
                raise RuntimeError("the plate detector is not the file that was checked")
            tmp = f.with_suffix(".part")
            tmp.write_bytes(r.content)
            os.replace(tmp, f)
        out.append(f)
    return out


def plain(side: dict) -> Path:
    """The same video as it was before the plate was hidden."""
    f = Path(side["file"])
    return f.with_name(f"{f.stem}.plain{f.suffix}")


def busy(side: dict) -> bool:
    p = side.get("plate") or {}
    return p.get("state") in ("queued", "working") and (p.get("at") or "") > (utcnow() - timedelta(hours=2)).isoformat()     # a job that died never locks a video


def _free(side: dict) -> None:
    if side.get("status") != "ready" or side.get("approved_at") or side.get("trial"):
        raise ValueError("only a video that waits for your approval can change")


def ask(db, rid: str) -> dict:
    """He pressed the button: the work is queued, and the video cannot be approved until it is done."""
    from ..jobs.core import enqueue
    from . import recut
    side = recut.load(rid)
    _free(side)
    if busy(side):
        return side
    if (side.get("plate") or {}).get("state") == "done":
        raise ValueError("the plate is already hidden")
    side["plate"] = {"state": "queued", "at": utcnow().isoformat(timespec="seconds")}
    recut.save(side)
    enqueue(db, "studio_plate", {"rid": rid}, priority=9, dedupe_key=f"studio_plate:{rid}", trigger="owner", max_attempts=2)
    return side


def undo(rid: str) -> dict:
    from . import recut
    side = recut.load(rid)
    _free(side)
    if busy(side):
        raise ValueError("the plate is still being hidden")
    p = plain(side)
    if (side.get("plate") or {}).get("state") != "done" or not p.is_file():
        raise ValueError("there is nothing to bring back")
    os.replace(p, side["file"])
    side["plate"] = None
    return recut.save(side)


def _state(rid: str, **k) -> None:
    from . import recut
    side = recut.load(rid)                                       # as it is now: he may have changed it meanwhile
    side["plate"] = {**k, "at": utcnow().isoformat(timespec="seconds")}
    recut.save(side)


def run(db, rid: str) -> dict:
    from .. import activity
    from ..media import probe as P
    from ..models import LocalAsset
    from . import recut
    side = recut.load(rid)
    if side.get("status") != "ready" or side.get("approved_at"):
        return {"skipped": "this video does not wait any more"}
    db.commit()                                                  # no write lock while the video is worked on
    src = Path(side["file"])
    tmp = src.with_name(f"{src.stem}.plate.mp4")
    PROGRESS[rid] = 0.
    _state(rid, state="working")
    try:
        pr = P.summarize_probe(P.ffprobe(src))
        size = (int(pr["width"]), int(pr["height"]))
        r = track(src, size, Detector(*models()), lambda x: PROGRESS.__setitem__(rid, .7 * min(1., x)))
        if r is None:
            _state(rid, state="none")
            activity.log(db, "editor", f"No number plate found: {side['title']}", "ok", source="opencv", evidence={"recut": rid})
            return {"plate": "none"}
        render(src, tmp, [r["box"], *r["more"]], pr, lambda x: PROGRESS.__setitem__(rid, .7 + .29 * x))
        side = recut.load(rid)
        if side.get("status") != "ready" or side.get("approved_at"):
            return {"skipped": "this video does not wait any more"}
        os.replace(src, plain(side))
        os.replace(tmp, src)
        fps = float(pr.get("fps") or 30)
        _state(rid, state="done", covered=round(r["covered"], 4), open=_spans(r["lost"], fps))
        a = db.query(LocalAsset).filter(LocalAsset.path == str(src)).first()
        if a is not None:
            a.size, a.mtime = src.stat().st_size, src.stat().st_mtime
        activity.log(db, "editor", f"Number plate hidden: {side['title']}", "ok", source="opencv",
                     evidence={"recut": rid, "pictures": r["frames"], "covered": round(r["covered"], 4), "no_plate_s": _spans(r["lost"], fps)[:10]})
        return {"plate": "done", "covered": r["covered"]}
    except Exception as e:
        _state(rid, state="failed", why=str(e)[:200])
        raise
    finally:
        PROGRESS.pop(rid, None)
        tmp.unlink(missing_ok=True)


def _spans(lost: list[int], fps: float) -> list[list[float]]:
    """[[from, to]] in seconds where no plate was found, so nothing is blurred there."""
    out: list[list[float]] = []
    for k in lost:
        if out and k / fps - out[-1][1] < .3:
            out[-1][1] = round((k + 1) / fps, 2)
        else:
            out.append([round(k / fps, 2), round((k + 1) / fps, 2)])
    return out
