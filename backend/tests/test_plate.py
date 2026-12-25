"""Hiding the number plate: a drawn car that shakes, turns, comes closer and jumps in the edit; a detector that misses most of it."""
import subprocess

import cv2
import numpy as np
import pytest

from akgs.media.probe import ffmpeg_bin, ffprobe, summarize_probe
from akgs.models import Job
from akgs.studio import daily, plate, recut

from .conftest import login
from .test_studio_daily import made  # noqa: F401

W, H, N = 360, 640, 90


def _truth(k):
    """cx, cy, width, angle of the plate in picture k; a jump in the edit at 60."""
    z = (1 + .35 * np.sin(k / 25)) * (.62 if k == 60 else 1.)
    return W / 2 + 28 * np.sin(k / 9), 380 + 12 * np.sin(k / 4), 84 * z, 9 * np.sin(k / 14)


@pytest.fixture(scope="module")
def film(tmp_path_factory):
    d = tmp_path_factory.mktemp("plate")
    rng = np.random.default_rng(3)
    car = np.full((300, 420, 3), (40, 40, 190), np.uint8)                        # the back of a car, plate in the middle low
    for _ in range(130):
        x, y = rng.integers(8, 410), rng.integers(8, 200)
        cv2.circle(car, (int(x), int(y)), int(rng.integers(2, 7)), tuple(int(v) for v in rng.integers(0, 255, 3)), -1)
    cv2.rectangle(car, (126, 222), (294, 262), (245, 245, 245), -1)
    cv2.putText(car, "174747", (138, 254), 0, 1.1, (120, 20, 20), 3)
    f = d / "car.mp4"
    p = subprocess.Popen([ffmpeg_bin(), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", "30", "-i", "-", "-f", "lavfi", "-i", "sine=440:sample_rate=48000",
                          "-shortest", "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p", "-c:a", "aac", str(f)], stdin=subprocess.PIPE)
    for k in range(N):
        cx, cy, bw, a = _truth(k)
        m = cv2.getRotationMatrix2D((210, 242), -a, bw / 168)
        m[:, 2] += (cx - 210, cy - 242)
        im = np.full((H, W, 3), 90, np.uint8)
        im[:300] = (60 + (k * 3) % 60)
        im = cv2.warpAffine(car, m, (W, H), dst=im, borderMode=cv2.BORDER_TRANSPARENT)
        p.stdin.write(im.tobytes())
    p.stdin.close()
    assert p.wait() == 0
    return f


class Eye:
    """Sees the plate by its white, but only on some pictures, often half of it, and sometimes something else."""

    def __init__(self, blind=lambda n: False):
        self.n, self.blind = 0, blind

    def __call__(self, im, which=0, floor=.1):
        self.n += 1
        white = cv2.morphologyEx((im.min(2) > 200).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
        n, _, st, _ = cv2.connectedComponentsWithStats(white)
        out = []
        for x, y, w, h, a in st[1:n]:
            if w > 25 and w > 1.6 * h and not self.blind(self.n):
                cut = .55 if self.n % 3 == 0 else 1.                              # half a plate
                out.append((x, y, x + w * cut, y + h, .8 if which else .5))
        if self.n % 11 == 0:
            out.append((5, 5, 60, 25, .9))                                        # a sign beside the road
        return [d for d in out if d[4] >= floor]

    crop = plate.Detector.crop


def _shown(box, k):
    """How much of the real plate is outside the blur in picture k."""
    cx, cy, bw, a = _truth(k)
    a = np.radians(a)
    u, v = np.meshgrid(np.linspace(-.5, .5, 25) * bw, np.linspace(-.5, .5, 9) * bw * 40 / 168)
    x, y = cx + u * np.cos(a) - v * np.sin(a) - box[0], cy + u * np.sin(a) + v * np.cos(a) - box[1]
    b = np.radians(box[4])
    return 1 - np.mean((np.abs(x * np.cos(b) + y * np.sin(b)) <= box[2] / 2) & (np.abs(-x * np.sin(b) + y * np.cos(b)) <= box[3] / 2))


@pytest.mark.parametrize("blind", [lambda n: False, lambda n: n % 5 < 3])
def test_the_plate_is_covered_on_every_picture(film, blind):
    r = plate.track(film, (W, H), Eye(blind))
    assert r["frames"] == N and r["lost"] == [] and r["covered"] == 1 and r["more"] == []
    out = [_shown(r["box"][k], k) for k in range(N)]
    assert max(out) < .06, [(k, round(o, 2)) for k, o in enumerate(out) if o > .06]
    assert np.median(r["box"][:, 2] / [_truth(k)[2] for k in range(N)]) < 1.6                 # it does not swallow the car


def test_no_plate_no_blur(film):
    assert plate.track(film, (W, H), Eye(lambda n: True)) is None


def test_the_number_is_gone_and_the_rest_is_the_same(film, tmp_path):
    r = plate.track(film, (W, H), Eye())
    out, pr = tmp_path / "o.mp4", summarize_probe(ffprobe(film))
    plate.render(film, out, [r["box"], *r["more"]], pr)
    q = summarize_probe(ffprobe(out))
    assert (q["width"], q["height"], q["fps"], q["has_audio"]) == (W, H, pr["fps"], True) and abs(q["duration"] - pr["duration"]) < .1
    a, b = list(plate.frames(film, (W, H))), list(plate.frames(out, (W, H)))
    assert len(a) == len(b) == N
    for k in (0, 30, 60, 61, 89):
        cx, cy, bw, _ = _truth(k)
        y, x, h, w = int(cy), int(cx), int(bw * .08), int(bw * .36)
        assert b[k][y - h:y + h, x - w:x + w].astype(float).std(1).mean() < .35 * a[k][y - h:y + h, x - w:x + w].astype(float).std(1).mean()
        assert np.abs(a[k][:250].astype(int) - b[k][:250]).mean() < 2                          # the picture above is untouched


def test_a_wrong_detector_file_is_refused(cfg):
    import httpx
    with pytest.raises(RuntimeError, match="not the file"):
        plate.models(httpx.MockTransport(lambda r: httpx.Response(200, content=b"x")))


def test_the_button(client, db, made, film, monkeypatch):  # noqa: F811
    import shutil
    from pathlib import Path
    _m, s, _c = made
    login(client)
    f = Path(s["file"])
    shutil.copyfile(film, f)
    before, url = f.read_bytes(), f"/api/studio/recuts/{s['id']}/plate"
    monkeypatch.setattr(plate, "models", lambda: [Path("a"), Path("b")])
    monkeypatch.setattr(plate, "Detector", lambda *a: Eye())
    assert client.post(url).json()["plate"]["state"] == "queued" and client.post(url).status_code == 200
    db.expire_all()
    assert db.query(Job).filter(Job.kind == "studio_plate").count() == 1
    with pytest.raises(ValueError, match="still being hidden"):
        daily.approve(db, s["id"], caption="x", collaborators=[], user_tags=[])
    assert plate.run(db, s["id"])["plate"] == "done"
    d = client.get("/api/studio/desk").json()["daily"][0]
    assert d["plate"]["state"] == "done" and d["plate"]["open"] == [] and f.read_bytes() != before and plate.plain(s).read_bytes() == before
    assert client.post(url).status_code == 400
    assert client.post(url + "/undo").json()["plate"] is None and f.read_bytes() == before and not plate.plain(s).exists()
    client.post(url)
    plate.run(db, s["id"])
    daily.approve(db, s["id"], caption="x", collaborators=[], user_tags=[])
    assert client.post(url + "/undo").status_code == 400                                       # what he approved does not change any more
    daily.take_back(db, s["id"])
    recut.discard(s["id"])
    assert not plate.plain(s).exists()


def test_a_failure_leaves_the_video_as_it_was(db, made, monkeypatch):  # noqa: F811
    from pathlib import Path
    _m, s, _c = made
    before = Path(s["file"]).read_bytes()
    plate.ask(db, s["id"])

    def bad():
        raise RuntimeError("no network")
    monkeypatch.setattr(plate, "models", bad)
    with pytest.raises(RuntimeError):
        plate.run(db, s["id"])
    p = recut.load(s["id"])["plate"]
    assert p["state"] == "failed" and "no network" in p["why"] and Path(s["file"]).read_bytes() == before
    daily.approve(db, s["id"], caption="x", collaborators=[], user_tags=[])                     # it can still be approved as it is
