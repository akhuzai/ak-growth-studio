"""The editor's eye: a free model on his own computer that looks at the pictures and says which shot is the strongest.

The numbers of moments.py measure sound, movement and colour; they do not know what a flame or a slide is. This does, but only after:
  a lesson   one picture made of his own Reels, strong shots next to weak ones, shown with every question. Openings of the Reels he
             approves join the lesson, so it follows his taste;
  an exam    Reels whose strong seconds were written down by a person watching them (22-23 Dec 2026). Every installed model that can
             see takes it. One is used only when it finds a strong shot first more often than the measured numbers do; otherwise
             nothing changes. Code counts the answers, no model grades itself.
Free and local only: when the route is a paid service this file does nothing."""
from __future__ import annotations

import hashlib
import json
from datetime import timedelta
from pathlib import Path

import numpy as np
from sqlalchemy.orm import Session

from .. import activity, settings
from ..config import get_config
from ..models import Media, utcnow

V = 1
K = "studio.eye"
MODELS = ("qwen3.5:9b", "gemma4:e4b", "qwen3.5:4b")          # installed ones that understand pictures
ASK = 9                                                       # shots in one question
AGAIN_D = 14
PASS = 0.6
SEE = ("flames", "smoke", "slide or loss of grip", "launch", "kerb hit", "very close to camera", "tunnel or bridge", "normal driving", "standing still", "people or product")
# shortcode -> strong shots (s), weak shots (s): the lesson
LESSON = {"DXUzfAkDM2S": ((9.4, 10.5), (13.0,)), "DVVUeGiDAAl": ((7.2, 26.2), (19.0,)), "DfMZmI8M3Rw": ((2.0, 7.0), (12.0,)), "De4SdvLMgFL": ((53.3,), (10.0,)),
          "DTToqBDjCnB": ((20.7,), (27.0,))}
# shortcode -> strong stretches (s): the exam, never shown in the lesson
EXAM = {"DXNQRYRDc3a": ((0, 1.6), (16, 26.7), (33, 34.2)), "DdN_fPBMPl6": ((0, 4.6), (8, 18.5)), "Dfq9Yg1MQd9": ((0, 2), (3.5, 14.5), (21.5, 30)),
        "DcbAm7IsnSG": ((1.5, 6.5), (18, 25.5), (26, 28)), "DgHRqtFsDSD": ((5.5, 9), (12, 13.5), (20, 25.5), (27.5, 30)), "Df_zuzkMzG_": ((6.4, 9), (0, 1), (1.5, 2.7), (25, 28.8)),
        "DUvceT5EWCe": ((21.2, 24.5), (4, 6)), "De6q6QYs1ip": ((22.8, 26.2), (35, 42)), "DYQ_s9ZMeMq": ((11.5, 17.5), (28, 33)), "DX2gg6_slYc": ((29, 36),),
        "Dge1bnesRSp": ((0, 4), (16, 21)), "Dd_BUYfs7Ho": ((52.5, 54.4),)}
SYSTEM = ("You choose the opening shot of short car videos. You see small numbered strips; each strip is three pictures from about one second of video, in order. "
          "A strong opening makes a stranger stop scrolling: flames from the exhaust, thick smoke, the car sliding or suddenly moving sideways, a launch, hitting a red-white kerb, "
          "the car very close, going into a tunnel or under a bridge. A car simply driving in the middle of an empty road is weak, also when the car is famous. "
          "Yellow or blue paint on the track, brake lights and street lamps are not flames. Judge only what is visible.")
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["shots"], "properties": {"shots": {"type": "array", "items": {
    "type": "object", "additionalProperties": False, "required": ["n", "see", "power"],
    "properties": {"n": {"type": "integer"}, "see": {"type": "string", "enum": list(SEE)}, "power": {"type": "integer", "minimum": 0, "maximum": 10}}}}}}


def _dir() -> Path:
    d = get_config().sub("studio") / "eye"
    d.mkdir(parents=True, exist_ok=True)
    return d


# --------------------------------------------------------------------------- pictures
def _frames(path: Path, t: float) -> np.ndarray | None:
    """Three pictures around one second, side by side, without the empty sky."""
    import subprocess

    from ..media.probe import ffmpeg_bin
    w, h = 150, 266
    r = subprocess.run([ffmpeg_bin(), "-v", "error", "-ss", f"{max(0.0, t - 0.4):.3f}", "-i", str(path), "-an", "-vf",
                        f"fps=2.5,scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}", "-frames:v", "3", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True, timeout=180)
    if len(r.stdout) < 3 * w * h * 3:
        return None
    fr = np.frombuffer(r.stdout[: 3 * w * h * 3], np.uint8).reshape(3, h, w, 3)
    return np.hstack([f[int(h * 0.22):int(h * 0.92)] for f in fr])


def _sheet(cells: list[tuple[str, np.ndarray]], cols: int = 3) -> bytes:
    import cv2
    h, w = cells[0][1].shape[:2]
    rows = -(-len(cells) // cols)
    img = np.full((rows * (h + 30), cols * (w + 10), 3), 255, np.uint8)
    for i, (name, c) in enumerate(cells):
        y, x = i // cols * (h + 30), i % cols * (w + 10)
        img[y + 26:y + 26 + h, x:x + w] = c[:h, :w]
        cv2.putText(img, name, (x + 4, y + 20), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2, cv2.LINE_AA)
    return cv2.imencode(".jpg", cv2.cvtColor(img, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()


def _file(db: Session, code: str) -> tuple[Media, Path] | None:
    m = db.query(Media).filter(Media.permalink.like(f"%/{code}/%")).first()
    p = Path(m.local_cache_path) if m and m.local_cache_path else None
    return (m, p) if p and p.is_file() else None


def liked_openings() -> list[tuple[str, Path]]:
    """The Reels he approved last: their first second is a shot he likes."""
    from . import recut
    rows = [s for s in recut.all_recuts() if s.get("approved_at") and s.get("series") in ("daily", "rescue") and Path(s.get("file") or "/-").is_file()]
    return [(s["id"], Path(s["file"])) for s in sorted(rows, key=lambda s: s["approved_at"], reverse=True)[:3]]


def lesson(db: Session) -> tuple[str, bytes] | None:
    """(name, picture). Rebuilt when he approved something new."""
    mine = liked_openings()
    key = hashlib.sha1(json.dumps([V, LESSON, [i for i, _ in mine]], default=list).encode()).hexdigest()[:12]
    f = _dir() / f"lesson-{key}.jpg"
    if f.is_file():
        return key, f.read_bytes()
    good, weak = [], []
    for _, p in mine:
        if (c := _frames(p, 0.9)) is not None:
            good.append(("STRONG (he chose it)", c))
    for code, (a, b) in LESSON.items():
        got = _file(db, code)
        for ts, box, name in ((a, good, "STRONG"), (b, weak, "WEAK")):
            for t in ts if got else ():
                if (c := _frames(got[1], t)) is not None:
                    box.append((name, c))
    if len(good) < 3 or len(weak) < 2:
        return None
    for old in _dir().glob("lesson-*.jpg"):
        old.unlink(missing_ok=True)
    data = _sheet((good[:8] + weak[:4]))
    f.write_bytes(data)
    return key, data


# --------------------------------------------------------------------------- the question
def shots(entry: dict) -> list[float]:
    """The times worth looking at: the best measured ones, and the longest gaps between them."""
    dur = float(entry.get("duration") or 0)
    ms = sorted((m for m in entry.get("moments") or [] if m["kind"] != "calm"), key=lambda m: -(m.get("estimate") or {}).get("score", 0))
    ts: list[float] = []
    for m in ms:
        if len(ts) < 6 and 0.5 <= m["peak"] <= dur - 1.5 and all(abs(m["peak"] - t) >= 2 for t in ts):
            ts.append(float(m["peak"]))
    while len(ts) < ASK:
        pts = sorted([0.0, *ts, max(0.0, dur - 1.0)])
        gap, a = max((b - a, a) for a, b in zip(pts, pts[1:]))
        if gap < 3.0:
            break
        ts.append(round(a + gap / 2, 2))
    return sorted(ts)


def ask(db: Session, model: str | None, path: Path, ts: list[float], less: bytes) -> dict[float, dict]:
    """{time: {'see', 'power'}}. Raises router.AIUnavailable."""
    from ..ai import router
    from ..ai.providers import ImageInput
    cells = [(t, c) for t in ts if (c := _frames(path, t)) is not None]
    if len(cells) < 2:
        return {}
    pic = _sheet([(str(i + 1), c) for i, (_, c) in enumerate(cells)])
    user = (f"Picture 1 is the lesson: strips marked STRONG are good openings, WEAK are bad ones. Picture 2 has {len(cells)} new strips, numbered 1 to {len(cells)}. "
            f"For every new strip say what you see and give its power as an opening from 0 to 10. Use the whole scale and do not give two strips the same high number.")

    def go():
        return router.call(db, agent="editor", purpose="image_analysis", system=SYSTEM, user=user, schema=SCHEMA, images=[ImageInput(less), ImageInput(pic)], max_tokens=700)
    if model and router.resolve_route(db, "image_analysis") != ("ollama", model):
        with router.forced("ollama", model):
            r = go()
    else:
        r = go()
    out = {}
    for s in (r.data or {}).get("shots") or []:
        n = s.get("n")
        if isinstance(n, int) and 1 <= n <= len(cells) and s.get("see") in SEE:
            out[cells[n - 1][0]] = {"see": s["see"], "power": max(0, min(10, int(s.get("power") or 0)))}
    return out


def _first(got: dict[float, dict], entry: dict) -> float | None:
    """The shot it would open with; the measured score decides between equals."""
    if not got:
        return None
    ms = entry.get("moments") or []

    def near(t):
        return max(((m.get("estimate") or {}).get("score", 0) for m in ms if abs(m["peak"] - t) < 0.6), default=0)
    return max(got, key=lambda t: (got[t]["power"], near(t)))


# --------------------------------------------------------------------------- the exam
def state(db: Session) -> dict:
    return dict(settings.get(db, K) or {})


def _strong(t: float | None, spans) -> bool:
    return t is not None and any(a - 0.5 <= t <= b + 0.3 for a, b in spans)


def exam(db: Session) -> dict:
    """Runs in pieces: an answer that has to wait (battery, memory, he is chatting) goes on at the next call."""
    from ..ai import local, router
    from . import moments, score
    route = router.resolve_route(db, "image_analysis")
    if not route or route[0] != "ollama":
        return {"skipped": "no free model on this computer"}
    st, less = state(db), lesson(db)
    if not less:
        return {"skipped": "the lesson videos are not on this computer"}
    if st.get("v") == V and st.get("done") and st.get("at", "") > (utcnow() - timedelta(days=AGAIN_D)).isoformat():
        return {"skipped": "passed" if st.get("model") else "nobody passed", **{k: st.get(k) for k in ("model", "hits", "numbers", "of")}}
    if st.get("v") != V or st.get("done") or st.get("lesson") != less[0]:
        st = {"v": V, "lesson": less[0], "answers": {}, "measured": {}}
    have = [m for m in MODELS if m in local.installed(db)]
    papers = [(c, sp, *got) for c, sp in EXAM.items() if (got := _file(db, c))]
    if len(papers) < 8 or not have:
        return {"skipped": "too few exam videos or no model that can see"}
    for code, spans, m, path in papers:
        entry, _ = moments.for_media(db, m, path=path, source="instagram_copy")
        db.commit()
        entry = score.score_entry(db, json.loads(json.dumps(entry)), m=None, ctx=None)
        db.commit()
        top = max((x for x in entry["moments"] if x["kind"] != "calm"), key=lambda x: x["estimate"]["score"], default=None)
        st["measured"][code] = _strong(top and top["peak"], spans)
        for model in have:
            mine = st["answers"].setdefault(model, {})
            if code in mine:
                continue
            try:
                mine[code] = _strong(_first(ask(db, model, path, shots(entry), less[1]), entry), spans)
            except router.AIUnavailable as e:
                if "WAIT:" in str(e):
                    settings.set_(db, K, st)
                    db.commit()
                    return {"waiting": str(e)[:120], "answered": sum(len(a) for a in st["answers"].values())}
                mine[code] = False
            settings.set_(db, K, json.loads(json.dumps(st)))
            db.commit()
    n = len(papers)
    hits = {k: sum(v.values()) for k, v in st["answers"].items() if k in have}
    numbers = sum(st["measured"].values())
    best = max(hits, key=lambda k: hits[k])
    ok = hits[best] > numbers and hits[best] >= PASS * n
    st.update(done=True, at=utcnow().isoformat(timespec="seconds"), of=n, all=hits, numbers=numbers, hits=hits[best], best=best, model=best if ok else None)
    settings.set_(db, K, st)
    activity.log(db, "editor", "Exam: finding the strongest shot", "ok" if ok else "warn", source=f"ollama:{best}",
                 result=f"{hits[best]} of {n} right, the measured numbers {numbers}" + ("" if ok else " - not used"), evidence={"all": hits, "of": n, "numbers": numbers})
    db.commit()
    return {k: st[k] for k in ("model", "best", "hits", "numbers", "of", "all")}


# --------------------------------------------------------------------------- at work
def look(db: Session, key: str, entry: dict, path: Path | None = None) -> dict:
    """Puts what the eye sees into a scored entry (in place). Without a model that passed, or when it has to wait, the entry stays as it is."""
    from ..ai import router
    st = state(db)
    model = st.get("model") if st.get("v") == V and st.get("done") else None
    if not model:
        return entry
    ts = shots(entry)
    f = _dir() / f"{hashlib.sha1(key.encode()).hexdigest()[:16]}.json"
    want = [V, model, entry.get("duration"), entry.get("version")]
    try:
        d = json.loads(f.read_text("utf-8"))
        got = {float(k): v for k, v in d["seen"].items()} if d.get("for") == want else None
    except (OSError, ValueError, KeyError):
        got = None
    if got is None:
        if path is None or len(ts) < 2 or not (less := lesson(db)):
            return entry
        route = router.resolve_route(db, "image_analysis")
        if not route or route[0] != "ollama":
            return entry
        try:
            got = ask(db, model, path, ts, less[1])
        except router.AIUnavailable:
            return entry
        db.commit()
        if not got:
            return entry
        f.write_text(json.dumps({"for": want, "seen": got}), "utf-8")
    dur = float(entry.get("duration") or 0)
    for t, s in got.items():
        mo = next((m for m in entry["moments"] if m["kind"] != "calm" and abs(m["peak"] - t) < 0.6), None)
        if mo is None:
            mo = {"start": round(max(0, t - 1), 2), "end": round(min(dur, t + 2.5), 2), "peak": round(t, 2), "kind": "visual", "strength": 0.0, "scores": {}, "estimate": {"score": 0}}
            entry["moments"].append(mo)
        mo["seen"] = s
        mo["estimate"] = {**mo["estimate"], "measured": mo["estimate"]["score"], "score": int(round(0.2 * mo["estimate"]["score"] + 8 * s["power"]))}
    for mo in entry["moments"]:
        if "seen" not in mo and mo["kind"] != "calm":              # it did not look at this one: it cannot beat one that it saw
            mo["estimate"] = {**mo["estimate"], "measured": mo["estimate"]["score"], "score": int(round(0.2 * mo["estimate"]["score"]))}
    entry["moments"].sort(key=lambda m: m["start"])
    return entry
