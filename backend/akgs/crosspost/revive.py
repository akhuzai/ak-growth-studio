"""Content Resurrection v1 (2.0.47): give the owner's old YouTube videos real titles, descriptions and playlists.

The channel has ~266 long raw Insta360 sessions titled by file name ("VID 20261218 171529 00 038") or by date,
and ~600 raw Shorts with date titles, mostly without a description. Watch hours come from the long videos, so
they go first. Nothing is ever deleted and no video file is touched: only snippet metadata (title, description,
tags, category) through videos.update, and playlists the app creates itself.

Evidence, never guesses:
  * the video's date: the recording date in an Insta360 file name, else a date written in the title, else the
    day it was published (Asia/Bahrain);
  * the owner's own Instagram Reels posted from 1 day before to 4 days after that date;
  * a visual check: YouTube's thumbnails of the video (hqdefault + hq1/hq2/hq3, frames from 25/50/75 % of it)
    against each Reel's cover (the app's cached thumbnail, else its Instagram thumbnail URL) and, when the Reel
    file is cached, two frames of it. OpenCV only, on this machine:
        - black bars are cropped, images scaled to 480 px on the long side;
        - ORB (1000 features), Lowe ratio 0.75, RANSAC homography (5 px): number of inlier matches;
        - HSV histogram (H 50 x S 60 bins) correlation.
      A pair counts as the same footage when inliers >= 25, or inliers >= 12 and histogram correlation >= 0.5;
      "strong" from 40 inliers. Unrelated scenes give < 10 inliers in practice. Only Reels that pass count.
  * words: only from the matched Reels' captions/hashtags and verified media-scoped facts (comments/facts.py).
    No car, speed, time or horsepower is invented; without a car word the title says only "onboard POV session".

Proposals: a raw Short matched to exactly one Reel gets that Reel's YouTube title/description (core.captions)
plus "Filmed <date>"; a long raw session gets "<cars> | onboard POV session (<d Mon yyyy>)" and "In this
session: <cars>" with the Reels' links; Shorts of a matched session get "Full session: https://youtu.be/<id>"
as their first description line. His own text is never removed: titles change only while they are raw, and
our text is added around his description. Playlists: one per session date with the long video(s) and their
Shorts (playlists.insert / playlistItems.insert, 50 quota units each, at most publishing.youtube_playlist_ops_per_day).

Limits and switches (settings, owner-editable, prefix publishing.): youtube_revive_auto (the daily job applies by
itself; default off - the owner presses Apply), youtube_revive_per_day (20 videos.update per day),
youtube_revive_min_confidence (0.75), youtube_playlists (on), youtube_playlist_ops_per_day (60).
Every write goes through policy (publish_approved, owner-approved) and is recorded in
<data>/youtube/revive_history.json with the old and new text, so rollback() can put it back.
"""
from __future__ import annotations

import re
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
import numpy as np
from sqlalchemy.orm import Session

from .. import activity, policy, settings
from ..models import Media, utcnow
from . import core as xp
from . import inventory as inv

K_AUTO = "publishing.youtube_revive_auto"
K_PER_DAY = "publishing.youtube_revive_per_day"
K_MIN_CONF = "publishing.youtube_revive_min_confidence"
K_PLAYLISTS = "publishing.youtube_playlists"
K_PL_OPS = "publishing.youtube_playlist_ops_per_day"

WINDOW_BEFORE, WINDOW_AFTER = 1, 4      # days around the video's date
ORB_FEATURES, LOWE, RANSAC_PX = 1000, 0.75, 5.0
ORB_OK, ORB_WITH_HIST, HIST_MIN, ORB_STRONG = 25, 12, 0.5, 40
MAX_REELS = 12                          # Reels checked per video
THUMB_MAX = 3 * 1024 * 1024
UPDATE_KINDS = ("metadata", "link_short")
PLAYLIST_KINDS = ("playlist_create", "playlist_add")
_LOCK = threading.RLock()


class Refused(Exception):
    pass


# --------------------------------------------------------------------------- small helpers
def _setting_int(db: Session, key: str, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(settings.get(db, key, default))))
    except (TypeError, ValueError):
        return default


def min_confidence(db: Session) -> float:
    try:
        return max(0.5, min(0.99, float(settings.get(db, K_MIN_CONF, 0.75))))
    except (TypeError, ValueError):
        return 0.75


def fmt_day(d: date) -> str:
    return f"{d.day} {d:%b %Y}"


def _clean(s: str) -> str:
    return (s or "").replace("<", "").replace(">", "")


def _bytes(s: str) -> int:
    return len((s or "").encode("utf-8"))


def history() -> list[dict]:
    return list(inv.read_json("revive_history.json", {"entries": []}).get("entries") or [])


def _add_history(entries: list[dict]) -> None:
    with _LOCK:
        h = history()
        n = max([e.get("n", 0) for e in h] or [0])
        for e in entries:
            n += 1
            e.setdefault("n", n)
            e.setdefault("at", inv.iso_utc(utcnow()))
        h.extend(entries)
        inv.write_json("revive_history.json", {"entries": h[-5000:]})


def _mark(pred, **kw) -> None:
    with _LOCK:
        h = history()
        for e in h:
            if pred(e):
                e.update(kw)
        inv.write_json("revive_history.json", {"entries": h})


def _today_count(kinds: tuple[str, ...]) -> int:
    today = utcnow().date().isoformat()
    return sum(1 for e in history() if e.get("kind") in kinds and str(e.get("at", "")).startswith(today))


def rolled_back(video_id: str) -> bool:
    return any(e.get("video_id") == video_id and e.get("kind") in UPDATE_KINDS and e.get("rolled_back_at")
               for e in history())


# --------------------------------------------------------------------------- candidates
def candidates(db: Session, kind: str = "all", data: dict | None = None) -> list[dict]:
    """Public videos with a raw title (date / camera file name / empty) or no description.
    Long sessions first (watch hours), each group by views."""
    data = data if data is not None else inv.load(db)
    out = [v for v in data.get("videos") or [] if v.get("privacy") == "public"
           and (v.get("raw_title") or v.get("no_description"))]
    if kind == "long":
        out = [v for v in out if v.get("is_short") is False]
    elif kind == "short":
        out = [v for v in out if v.get("is_short")]
    return sorted(out, key=lambda v: (bool(v.get("is_short")), -(v.get("views") or 0)))


def evidence_date(v: dict) -> tuple[date | None, str | None]:
    if v.get("title_date"):
        try:
            return date.fromisoformat(v["title_date"]), v.get("title_date_source") or "title"
        except ValueError:
            pass
    d = inv.bahrain_date(inv.parse_ts(v.get("published_at")))
    return (d, "published") if d else (None, None)


def reels_in_window(db: Session, d: date) -> list[Media]:
    lo = datetime(d.year, d.month, d.day) - timedelta(days=WINDOW_BEFORE) - inv.BAHRAIN
    hi = datetime(d.year, d.month, d.day) + timedelta(days=WINDOW_AFTER + 1) - inv.BAHRAIN
    rows = (db.query(Media).filter(Media.media_type == "VIDEO", Media.timestamp >= lo, Media.timestamp < hi)
            .order_by(Media.timestamp).limit(60).all())
    return [m for m in rows if xp.is_reel(m) and not xp.deleted(m)][:MAX_REELS]


# --------------------------------------------------------------------------- images
def _thumb_dir() -> Path:
    p = inv.ydir() / "thumbs"
    p.mkdir(exist_ok=True)
    return p


def _decode(b: bytes):
    import cv2
    if not b:
        return None
    img = cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_COLOR)
    return img if img is not None and img.size else None


def _fetch(url: str | None, dst: Path, transport=None):
    if dst.is_file():
        return _decode(dst.read_bytes())
    if not url or not url.startswith("https://"):
        return None
    try:
        with httpx.Client(transport=transport, timeout=20.0, follow_redirects=True) as http:
            r = http.get(url)
    except httpx.HTTPError:
        return None
    if r.status_code != 200 or len(r.content) > THUMB_MAX:
        return None
    img = _decode(r.content)
    if img is not None:
        tmp = dst.with_suffix(".part")
        tmp.write_bytes(r.content)
        tmp.replace(dst)
    return img


def youtube_images(v: dict, transport=None) -> list:
    vid = v["id"]
    urls = [("high", (v.get("thumbs") or {}).get("high") or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg")]
    urls += [(n, f"https://i.ytimg.com/vi/{vid}/{n}.jpg") for n in ("hq1", "hq2", "hq3")]
    out = []
    for name, url in urls:
        img = _fetch(url, _thumb_dir() / f"yt_{vid}_{name}.jpg", transport)
        if img is not None:
            out.append(img)
    return out


def reel_images(db: Session, m: Media, transport=None) -> list:
    out = []
    if m.thumb_path and Path(m.thumb_path).is_file():
        img = _decode(Path(m.thumb_path).read_bytes())
        if img is not None:
            out.append(img)
    if not out:
        img = _fetch(m.thumbnail_url, _thumb_dir() / f"reel_{m.id}.jpg", transport)
        if img is not None:
            out.append(img)
    if m.local_cache_path and Path(m.local_cache_path).is_file():
        dur = inv._reel_duration(m)
        if dur and dur > 2:
            from ..media import probe as P
            for i, frac in enumerate((0.3, 0.7)):
                dst = _thumb_dir() / f"reel_{m.id}_f{i}.jpg"
                try:
                    if not dst.is_file():
                        P.extract_frame(Path(m.local_cache_path), dur * frac, dst, 480)
                    img = _decode(dst.read_bytes())
                except (RuntimeError, OSError):
                    img = None
                if img is not None:
                    out.append(img)
    return out


def crop_bars(img, thr: float = 12.0):
    """Cut the black bars YouTube adds around vertical/odd-sized frames."""
    import cv2
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    rows = np.where(g.mean(axis=1) > thr)[0]
    cols = np.where(g.mean(axis=0) > thr)[0]
    if len(rows) < 0.3 * g.shape[0] or len(cols) < 0.25 * g.shape[1]:
        return img
    return img[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]


def _prep(img):
    import cv2
    img = crop_bars(img)
    h, w = img.shape[:2]
    s = 480.0 / max(h, w)
    if s < 1:
        img = cv2.resize(img, (max(1, int(w * s)), max(1, int(h * s))), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [50, 60], [0, 180, 0, 256])
    cv2.normalize(hist, hist, 0, 1, cv2.NORM_MINMAX)
    orb = cv2.ORB_create(nfeatures=ORB_FEATURES)
    kp, des = orb.detectAndCompute(gray, None)
    return {"kp": kp, "des": des, "hist": hist}


def _pair(a: dict, b: dict) -> dict:
    import cv2
    hist = float(cv2.compareHist(a["hist"], b["hist"], cv2.HISTCMP_CORREL))
    inliers = good_n = 0
    if a["des"] is not None and b["des"] is not None and len(a["kp"]) >= 8 and len(b["kp"]) >= 8:
        pairs = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(a["des"], b["des"], k=2)
        good = [p[0] for p in pairs if len(p) == 2 and p[0].distance < LOWE * p[1].distance]
        good_n = len(good)
        if good_n >= 8:
            src = np.float32([a["kp"][g.queryIdx].pt for g in good]).reshape(-1, 1, 2)
            dst = np.float32([b["kp"][g.trainIdx].pt for g in good]).reshape(-1, 1, 2)
            _h, mask = cv2.findHomography(src, dst, cv2.RANSAC, RANSAC_PX)
            inliers = int(mask.sum()) if mask is not None else 0
    return {"inliers": inliers, "good": good_n, "hist": round(hist, 3)}


def is_match(s: dict) -> bool:
    return s["inliers"] >= ORB_OK or (s["inliers"] >= ORB_WITH_HIST and s["hist"] >= HIST_MIN)


def compare(yt_imgs: list, reel_imgs: list) -> dict:
    """Best pair between the two sets: {inliers, good, hist, match, strong}."""
    best = {"inliers": 0, "good": 0, "hist": -1.0}
    ya = [_prep(i) for i in yt_imgs]
    for r in reel_imgs:
        rb = _prep(r)
        for a in ya:
            s = _pair(a, rb)
            if (s["inliers"], s["hist"]) > (best["inliers"], best["hist"]):
                best = s
    best["match"] = is_match(best)
    best["strong"] = best["inliers"] >= ORB_STRONG
    return best


# --------------------------------------------------------------------------- evidence
def evaluate(db: Session, v: dict, transport=None) -> dict:
    """Which of the owner's Reels around the video's date show the same footage (cached per pair)."""
    transport = transport or xp.TRANSPORT
    d, src = evidence_date(v)
    out = {"date": d.isoformat() if d else None, "date_source": src, "checked": 0, "matched": [], "visual": "ok"}
    if not d:
        out["visual"] = "no date"
        return out
    reels = reels_in_window(db, d)
    if not reels:
        out["visual"] = "no Reels in the window"
        return out
    cache = inv.read_json("revive_cache.json", {"pairs": {}})
    pairs = cache.setdefault("pairs", {})
    yt_imgs = None
    changed = False
    for m in reels:
        key = f"{v['id']}:{m.id}"
        s = pairs.get(key)
        if s is None:
            if yt_imgs is None:
                yt_imgs = youtube_images(v, transport)
            if not yt_imgs:
                out["visual"] = "YouTube thumbnails unavailable"
                break
            r_imgs = reel_images(db, m, transport)
            if not r_imgs:
                continue
            s = compare(yt_imgs, r_imgs)
            s["at"] = inv.iso_utc(utcnow())
            pairs[key] = s
            changed = True
        out["checked"] += 1
        if s.get("match"):
            out["matched"].append({"media_id": m.id, "permalink": m.permalink, "shortcode": m.shortcode,
                                   "posted": inv.iso_utc(m.timestamp), "first_line": inv.first_line(m.caption)[:100],
                                   "inliers": s["inliers"], "hist": s["hist"], "strong": bool(s.get("strong")),
                                   "duration_s": inv._reel_duration(m)})
    if changed:
        with _LOCK:
            cur = inv.read_json("revive_cache.json", {"pairs": {}})
            cur.setdefault("pairs", {}).update(pairs)
            inv.write_json("revive_cache.json", cur)
    out["matched"].sort(key=lambda r: (r["inliers"], r["hist"]), reverse=True)
    return out


# --------------------------------------------------------------------------- words (only his)
_CAR_TOKEN = (r"(?:gt\d?(?:rs)?|gtr\d*|gts|r3[2-5]|r8|911|9[89]\d|488|458|f8|sf90|296|812|720s?|765lt|750s|huracan|"
              r"aventador|revuelto|urus|temerario|supra|mk[45]|m[2-8]|c63|e63|g63|s63|rs[3-7]|ttrs|amg|camaro|corvette|"
              r"z06|zr1|zl1|mustang|shelby|gt500|challenger|charger|hellcat|demon|trackhawk|trx|raptor|cayman|carrera|"
              r"taycan|panamera|cayenne|macan|senna|p1|chiron|veyron|jesko|huayra|zonda|lfa|nsx|typer|sti|evo\d*|"
              r"skyline|silvia|370z|350z|400z|isf|rcf|gr86|gryaris|brz|wrx|svj|sto|tecnica|performante|pista|"
              r"speciale|competizione|scuderia|m\d(?:cs|csl))")
_CAR_RE = re.compile(rf"(?:{_CAR_TOKEN})+", re.I)
_SUFFIX = re.compile(r"(life|power|lovers?|club|gang|nation|world|family|sound|daily|love|addict|squad|community|gram|"
                     r"spotting|meet|owners?|bahrain|bh|ksa|uae|dubai)$", re.I)


def car_tag(t: str) -> str | None:
    """His hashtag, readable, when it names a car (#PorscheGT3rs -> Porsche GT3 RS); else None."""
    core_t = t
    for _ in range(2):
        s = _SUFFIX.sub("", core_t)
        if s and s != core_t and len(s) >= 2:
            core_t = s
    low = core_t.lower()
    if low in xp._GENERIC_TAGS or low in xp._NOT_TITLE_TAGS:
        return None
    if any(low.startswith(b) or b in low for b in xp._BRANDS) or _CAR_RE.fullmatch(low):
        return xp._pretty_tag(core_t)
    return None


def car_words(db: Session, reels: list[Media], n: int = 3) -> list[str]:
    from ..comments.facts import facts_for_media
    out: list[str] = []

    def add(w: str):
        w = _clean(w).strip()
        k = w.lower().replace(" ", "").replace("-", "")
        if not w or not k:
            return
        for i, o in enumerate(out):
            ko = o.lower().replace(" ", "").replace("-", "")
            if k in ko:
                return
            if ko in k:           # the longer, more exact name wins (GT3 RS -> Porsche GT3 RS)
                out[i] = w
                return
        out.append(w)

    for m in reels:
        car = facts_for_media(db, m).get("car")
        if car:
            add(car)
    for m in reels:
        for t in dict.fromkeys(xp.HASHTAG.findall(m.caption or "")):
            w = car_tag(t)
            if w:
                add(w)
    return out[:n]


def _hashtags(reels: list[Media], n: int = 4) -> list[str]:
    seen, out = set(), []
    for m in reels:
        for t in xp.HASHTAG.findall(m.caption or ""):
            k = t.lower()
            if k in xp._NOT_TITLE_TAGS or k in seen or len(k) < 3:
                continue
            seen.add(k)
            out.append(t)
    return out[:n]


# --------------------------------------------------------------------------- proposals
SESSION_MARK = "Clips from this session on Instagram:"


def full_session_line(long_id: str) -> str:
    return f"Full session: https://youtu.be/{long_id}"


def _keeps_info(title: str) -> bool:
    """A tags-only title naming something we cannot read as a car (his own word) is left alone."""
    return inv.title_kind(title) == "tags" and any(
        t.lower() not in xp._GENERIC_TAGS and t.lower() not in xp._NOT_TITLE_TAGS and not car_tag(t)
        for t in xp.HASHTAG.findall(title or ""))


def _no_repeat(cars: list[str]) -> list[str]:
    """"Porsche GT3" + "GT3" -> "Porsche GT3"."""
    ws = [set(c.lower().split()) for c in cars]
    return [c for i, c in enumerate(cars)
            if not any(j != i and (ws[i] < w or (ws[i] == w and j < i)) for j, w in enumerate(ws))]


def compose(title: str, desc: str, tags: list[str], parts: dict) -> tuple[str, str, list[str]]:
    """New snippet text from the current one. Idempotent; his text always stays."""
    new_title = title or ""
    if parts.get("title") and inv.title_kind(title) is not None and not _keeps_info(title):
        new_title = _clean(parts["title"]).strip()[:100] or new_title
    d = desc or ""
    line = full_session_line(parts["full_session"]) if parts.get("full_session") else ""
    block = _clean(parts.get("block") or "").strip()
    if block and block not in d and not (SESSION_MARK in block and SESSION_MARK in d):   # one session list only
        room = 4900 - _bytes(d) - _bytes(line) - 4
        if room > 40:
            while _bytes(block) > room:
                block = block[:-50]
            d = (d.rstrip() + "\n\n" + block) if d.strip() else block
    if line and line not in d:
        d = line + ("\n\n" + d if d.strip() else "")
    have = list(tags or [])
    low = {t.lower() for t in have}
    for t in parts.get("tags") or []:
        t = _clean(str(t)).strip()
        if t and t.lower() not in low and sum(len(x) + 3 for x in have) + len(t) + 3 <= 450:
            have.append(t)
            low.add(t.lower())
    return new_title, d, have


def _confidence(match: dict, *, dur_ok: bool = False, n: int = 1) -> float:
    c = 0.85 if match.get("strong") else 0.75
    if dur_ok:
        c += 0.1
    c += 0.03 * max(0, n - 1)
    return round(min(0.97, c), 2)


def _shorts_of(db: Session, reels: list[Media], data: dict, extra: dict[int, str] | None = None) -> list[dict]:
    """YouTube Shorts that are these Reels (app uploads with his Instagram link, or his own raw Shorts)."""
    out, seen = [], set()
    by_id = {v["id"]: v for v in data.get("videos") or [] if v.get("id")}
    for m in reels:
        found = inv.match_media(db, m, inv=data)
        vid = found["id"] if found and found.get("is_short") else (extra or {}).get(m.id)
        if not vid or vid in seen or vid not in by_id:
            continue
        seen.add(vid)
        out.append({"video_id": vid, "url": by_id[vid].get("url"), "media_id": m.id,
                    "reason": found["match_reason"] if found and found.get("id") == vid else "visual"})
    return out


def _result(v: dict, kind: str, parts: dict, conf: float, **extra) -> dict | None:
    title, desc, tags = compose(v.get("title") or "", v.get("description") or "", v.get("tags") or [], parts)
    changes = {"title": title != (v.get("title") or ""), "description": desc != (v.get("description") or ""),
               "tags": tags != list(v.get("tags") or [])}
    return {"video_id": v["id"], "kind": kind, "url": v.get("url"), "confidence": conf,
            "old_title": v.get("title"), "title": title, "description": desc, "tags": tags,
            "changes": changes, "nothing_to_change": not any(changes.values()), "parts": parts, **extra}


def proposal(db: Session, v: dict, transport=None, ev: dict | None = None, sessions: dict | None = None,
             data: dict | None = None, reel_short: dict | None = None) -> dict | None:
    """What this video's metadata would become, or None (no matched Reel = no proposal)."""
    data = data if data is not None else inv.load(db)
    ev = ev if ev is not None else evaluate(db, v, transport)
    matched = ev.get("matched") or []
    if not matched:
        return None
    d = date.fromisoformat(ev["date"]) if ev.get("date") else None
    filmed = d if ev.get("date_source") in ("file_name", "title") else None
    pairs = [(r, m) for r, m in ((r, db.get(Media, r["media_id"])) for r in matched) if m is not None]
    matched, reels = [r for r, _ in pairs], [m for _, m in pairs]
    if not matched:
        return None
    if v.get("is_short"):
        top = matched[0]
        ambiguous = len(matched) > 1 and matched[1]["inliers"] * 1.5 > top["inliers"]
        m = reels[0]
        rd, vd = top.get("duration_s"), v.get("duration_s")
        conf = _confidence(top, dur_ok=bool(rd and vd and abs(rd - vd) <= inv.DUR_TOL))
        if ambiguous:
            conf = min(conf, 0.6)
        caps = xp.captions(db, m)
        block = caps["youtube_description"] + (f"\n\nFilmed {fmt_day(filmed)}" if filmed else "")
        parts = {"title": caps["title"], "block": block, "tags": caps["tags"],
                 "full_session": (sessions or {}).get(str(m.id))}
        return _result(v, "short", parts, conf, reels=matched[:1], date=ev.get("date"), date_source=ev.get("date_source"),
                       ambiguous=ambiguous, cars=[], full_session=parts["full_session"])
    cars = car_words(db, reels)
    own = [w for w in (car_tag(t) for t in xp.HASHTAG.findall(v.get("title") or "")) if w]   # his own "#Viper" stays
    low = {w.lower() for w in own}
    cars = _no_repeat(list(dict.fromkeys(own + [c for c in cars if c.lower() not in low])))[:3]
    day = fmt_day(d) if d else ""
    title = f"{' · '.join(cars) + ' | ' if cars else ''}onboard POV session ({day})" if day else ""
    while len(title) > 100 and cars:
        cars = cars[:-1]
        title = f"{' · '.join(cars) + ' | ' if cars else ''}onboard POV session ({day})"
    if title and not cars:
        title = title[:1].upper() + title[1:]
    shorts = _shorts_of(db, reels, data, reel_short)
    lines = []
    if cars:
        lines += [f"In this session: {', '.join(cars)}", ""]
    lines.append(SESSION_MARK)
    for r, m in pairs:
        if m.permalink:
            fl = _clean(r.get("first_line") or "").strip()
            lines.append(f"{fl} - {m.permalink}" if fl else m.permalink)
    if shorts:
        lines += ["", "Shorts from this session:"] + [s["url"] for s in shorts if s.get("url")]
    if filmed:
        lines += ["", f"Filmed {fmt_day(filmed)}"]
    tags_line = " ".join(f"#{t}" for t in _hashtags(reels))
    if tags_line:
        lines += ["", tags_line]
    parts = {"title": title or None, "block": "\n".join(lines).strip(),
             "tags": cars + [t for t in _hashtags(reels, 8)]}
    conf = _confidence(matched[0], n=len(matched))
    pl = None
    if d:
        pl = {"key": f"session:{d.isoformat()}",
              "title": (f"{' · '.join(cars)} | {day} session" if cars else f"Onboard session {day}")[:150],
              "description": f"The full onboard session and its Shorts ({day})."}
    return _result(v, "long", parts, conf, reels=matched, cars=cars, shorts=shorts, date=ev.get("date"),
                   date_source=ev.get("date_source"), playlist=pl)


def plan(db: Session, transport=None, limit: int = 80, data: dict | None = None) -> list[dict]:
    """Proposals in apply order: long sessions, then the 'Full session' line on their Shorts, then raw Shorts."""
    data = data if data is not None else inv.load(db)
    cands = candidates(db, data=data)[:limit]
    minc = min_confidence(db)
    longs, shorts_p, reel_short = [], [], {}
    evs = {v["id"]: evaluate(db, v, transport) for v in cands}
    for v in cands:
        if v.get("is_short"):
            p = proposal(db, v, transport, ev=evs[v["id"]], data=data)
            if p and p["confidence"] >= minc:
                reel_short[p["reels"][0]["media_id"]] = v["id"]
    sessions: dict[str, str] = {}
    by_id = {v["id"]: v for v in data.get("videos") or [] if v.get("id")}
    long_list = [(v, False) for v in cands if v.get("is_short") is False]
    seen = {v["id"] for v, _ in long_list}
    for e in history():   # sessions already revived still link their Shorts and fill their playlist
        v = by_id.get(e.get("video_id") or "")
        if e.get("kind") == "metadata" and e.get("video_kind") == "long" and v and v["id"] not in seen \
                and not rolled_back(v["id"]):
            seen.add(v["id"])
            old_t = (e.get("old") or {}).get("title") or ""
            d, src = inv.title_date(old_t)
            long_list.append(({**v, "title": old_t, "title_date": d.isoformat() if d else None,
                               "title_date_source": src}, True))
    for v, revived in long_list:
        ev = evs.get(v["id"]) or evaluate(db, v, transport)
        p = proposal(db, v, transport, ev=ev, data=data, reel_short=reel_short)
        if not p:
            continue
        p["revived"] = revived      # already written earlier: kept for its Shorts and playlist only
        longs.append(p)
        if p["confidence"] >= minc:
            for r in p["reels"]:
                sessions.setdefault(str(r["media_id"]), v["id"])
    links = []
    cand_ids = {v["id"] for v in cands}
    for p in longs:
        if p["confidence"] < minc:
            continue
        for s in p["shorts"]:
            sv = by_id.get(s["video_id"])
            if not sv or sv["id"] in cand_ids or any(x["video_id"] == sv["id"] for x in links):
                continue
            conf = round(min(p["confidence"], 0.99 if s["reason"] == "instagram_link" else 0.85), 2)
            r = _result(sv, "link_short", {"full_session": p["video_id"]}, conf, long_video_id=p["video_id"],
                        full_session=p["video_id"], reels=[x for x in p["reels"] if x["media_id"] == s["media_id"]])
            if r and not r["nothing_to_change"]:
                links.append(r)
    for v in cands:
        if v.get("is_short"):
            p = proposal(db, v, transport, ev=evs[v["id"]], sessions=sessions, data=data)
            if p:
                shorts_p.append(p)
    inv.write_json("revive_plan.json", {"at": inv.iso_utc(utcnow()), "sessions": sessions,
                                         "counts": {"long": len(longs), "link_short": len(links), "short": len(shorts_p)}})
    return longs + links + shorts_p


# --------------------------------------------------------------------------- YouTube writes
def _send(db: Session, method: str, path: str, params: dict, body: dict | None = None, transport=None) -> dict:
    from . import youtube
    for attempt in (0, 1):
        with youtube._http(transport) as http:
            r = http.request(method, f"{youtube.API}/{path}", params=params, json=body,
                             headers={"Authorization": f"Bearer {youtube.access_token(db, transport, force_refresh=attempt == 1)}"})
        if r.status_code == 401 and attempt == 0:
            continue
        if r.status_code == 403 and "insufficient" in r.text.lower():
            raise xp.NotConnected("Reconnect YouTube once to allow editing (Connect YouTube)")
        if r.status_code not in (200, 204):
            e = youtube._error(r)
            raise xp.PublishError(str(e).replace("refused the upload", f"refused {path} {method}"), retry=e.retry,
                                  delay_s=e.delay_s)
        return r.json() if r.content else {}
    raise xp.PublishError("YouTube refused the token", retry=False)


def _fresh(db: Session, video_id: str, transport=None) -> dict | None:
    from . import youtube
    items = youtube._get(db, "videos", {"part": "snippet", "id": video_id}, transport).get("items") or []
    return (items[0].get("snippet") or {}) if items else None


def _snip(sn: dict) -> dict:
    return {"title": sn.get("title") or "", "description": sn.get("description") or "", "tags": list(sn.get("tags") or []),
            "categoryId": sn.get("categoryId"), "defaultLanguage": sn.get("defaultLanguage")}


def _update(db: Session, video_id: str, new: dict, transport=None) -> None:
    snippet = {"title": new["title"][:100], "description": new["description"], "tags": new["tags"],
               "categoryId": new.get("categoryId") or "2"}
    if new.get("defaultLanguage"):
        snippet["defaultLanguage"] = new["defaultLanguage"]
    _send(db, "PUT", "videos", {"part": "snippet"}, {"id": video_id, "snippet": snippet}, transport)


def _patch_inventory(video_id: str, new: dict) -> None:
    with inv._LOCK:
        data = inv.load()
        vids = [dict(v) for v in data.get("videos") or []]
        for v in vids:
            if v.get("id") == video_id:
                v.update(title=new["title"], description=new["description"][:inv.DESC_KEEP],
                         description_len=len(new["description"]), tags=new["tags"], category_id=new.get("categoryId"),
                         raw_title=inv.title_kind(new["title"]) is not None, title_kind=inv.title_kind(new["title"]),
                         no_description=not new["description"].strip())
                v["ig_shortcode"] = inv.shortcode_of(new["description"])
        inv.save({**data, "videos": vids})


def _gate_edit(db: Session) -> None:
    from . import youtube
    policy.require(db, "publish_approved", owner_approved=True)
    if not youtube.connected(db):
        raise xp.NotConnected("YouTube is not connected")
    if not youtube.can_edit(db):
        raise xp.NotConnected("Reconnect YouTube once to allow editing titles (Connect YouTube)")


def apply(db: Session, limit: int | None = None, transport=None, by: str = "owner") -> dict:
    """Write the proposals above the confidence threshold, at most publishing.youtube_revive_per_day per day."""
    transport = transport or xp.TRANSPORT
    _gate_edit(db)
    cap = _setting_int(db, K_PER_DAY, 20, 0, 200)
    room = cap - _today_count(UPDATE_KINDS)
    if limit is not None:
        room = min(room, max(0, int(limit)))
    minc = min_confidence(db)
    props = plan(db, transport)
    done, skipped, failed = [], [], []
    for p in props:
        if room <= 0:
            break
        vid = p["video_id"]
        if p["confidence"] < minc or p.get("ambiguous") or p.get("revived"):
            continue
        if rolled_back(vid):
            skipped.append({"video_id": vid, "why": "you rolled it back"})
            continue
        try:
            sn = _fresh(db, vid, transport)
            if sn is None:
                skipped.append({"video_id": vid, "why": "not on YouTube any more"})
                continue
            old = _snip(sn)
            t, d, tags = compose(old["title"], old["description"], old["tags"], p["parts"])
            new = {"title": t, "description": d, "tags": tags, "categoryId": "2",
                   "defaultLanguage": old.get("defaultLanguage")}
            if (t, d, tags, "2") == (old["title"], old["description"], old["tags"], old["categoryId"]):
                skipped.append({"video_id": vid, "why": "already up to date"})
                continue
            _update(db, vid, new, transport)
        except xp.NotConnected:
            raise
        except xp.PublishError as e:
            failed.append({"video_id": vid, "error": str(e)[:200]})
            if e.retry:
                break
            continue
        _add_history([{"kind": "metadata" if p["kind"] != "link_short" else "link_short", "video_id": vid,
                       "video_kind": p["kind"], "old": old, "new": new, "by": by, "confidence": p["confidence"],
                       "reels": [r.get("media_id") for r in p.get("reels") or []], "rolled_back_at": None}])
        _patch_inventory(vid, new)
        done.append({"video_id": vid, "kind": p["kind"], "title": t, "url": p.get("url")})
        room -= 1
    pl = {"ops": 0}
    if settings.get(db, K_PLAYLISTS, True):
        try:
            pl = playlists(db, [p for p in props if p["kind"] == "long" and p["confidence"] >= minc
                                and not rolled_back(p["video_id"])], transport, by=by)
        except xp.PublishError as e:
            pl = {"ops": 0, "error": str(e)[:200]}
    if done or pl.get("ops"):
        activity.log(db, "crossposter", f"YouTube: better titles/descriptions for {len(done)} old video(s)", "ok",
                     source="youtube_api", evidence={"updated": done[:20], "playlist_ops": pl.get("ops"),
                                                     "failed": failed[:5]}, external_write=True)
    return {"updated": len(done), "items": done, "skipped": skipped[:50], "failed": failed,
            "left_today": max(0, cap - _today_count(UPDATE_KINDS)), "playlists": pl}


# --------------------------------------------------------------------------- playlists
def _playlist_state() -> dict:
    return inv.read_json("playlists.json", {"playlists": {}})


def _save_playlists(st: dict) -> None:
    inv.write_json("playlists.json", st)


def _channel_playlists(db: Session, transport=None) -> dict[str, str]:
    from . import youtube
    out, token = {}, None
    for _ in range(10):
        q = {"part": "snippet", "mine": "true", "maxResults": 50}
        if token:
            q["pageToken"] = token
        j = youtube._get(db, "playlists", q, transport)
        for it in j.get("items") or []:
            out.setdefault((it.get("snippet") or {}).get("title") or "", it.get("id"))
        token = j.get("nextPageToken")
        if not token:
            break
    return out


def _playlist_videos(db: Session, pid: str, transport=None) -> dict[str, str]:
    from . import youtube
    out, token = {}, None
    for _ in range(10):
        q = {"part": "contentDetails", "playlistId": pid, "maxResults": 50}
        if token:
            q["pageToken"] = token
        j = youtube._get(db, "playlistItems", q, transport)
        for it in j.get("items") or []:
            vid = (it.get("contentDetails") or {}).get("videoId")
            if vid:
                out[vid] = it.get("id")
        token = j.get("nextPageToken")
        if not token:
            break
    return out


def playlists(db: Session, longs: list[dict], transport=None, by: str = "owner") -> dict:
    """One public playlist per session date: the long video(s) first, then their Shorts. Idempotent: the
    channel's playlists and each playlist's items are read before anything is inserted."""
    transport = transport or xp.TRANSPORT
    cap = _setting_int(db, K_PL_OPS, 60, 0, 400)
    room = cap - _today_count(PLAYLIST_KINDS)
    st = _playlist_state()
    pls = st.setdefault("playlists", {})
    ops, created, added = 0, [], 0
    remote = None
    groups: dict[str, dict] = {}
    for p in longs:
        if not p.get("playlist"):
            continue
        g = groups.setdefault(p["playlist"]["key"], {"meta": p["playlist"], "videos": []})
        for vid in [p["video_id"]] + [s["video_id"] for s in p.get("shorts") or []]:
            if vid not in g["videos"]:
                g["videos"].append(vid)
    for key, g in groups.items():
        if room - ops <= 0:
            break
        rec = pls.get(key)
        if rec and rec.get("deleted_at"):
            continue        # the owner rolled this playlist back
        if not rec:
            remote = remote if remote is not None else _channel_playlists(db, transport)
            pid = remote.get(g["meta"]["title"])
            if pid:
                rec = {"id": pid, "title": g["meta"]["title"], "created_by_app": False, "items": {}}
            else:
                j = _send(db, "POST", "playlists", {"part": "snippet,status"},
                          {"snippet": {"title": g["meta"]["title"], "description": g["meta"]["description"]},
                           "status": {"privacyStatus": "public"}}, transport)
                pid = j.get("id")
                if not pid:
                    continue
                ops += 1
                rec = {"id": pid, "title": g["meta"]["title"], "created_by_app": True, "items": {},
                       "at": inv.iso_utc(utcnow())}
                _add_history([{"kind": "playlist_create", "playlist_id": pid, "title": rec["title"], "key": key, "by": by}])
                created.append(pid)
            pls[key] = rec
            _save_playlists(st)
        have = None
        for vid in g["videos"]:
            if vid in rec["items"]:
                continue
            if room - ops <= 0:
                break
            if have is None:
                have = _playlist_videos(db, rec["id"], transport)
            if vid in have:
                rec["items"][vid] = have[vid]
                _save_playlists(st)
                continue
            j = _send(db, "POST", "playlistItems", {"part": "snippet"},
                      {"snippet": {"playlistId": rec["id"], "resourceId": {"kind": "youtube#video", "videoId": vid}}},
                      transport)
            ops += 1
            added += 1
            rec["items"][vid] = j.get("id")
            _save_playlists(st)
            _add_history([{"kind": "playlist_add", "playlist_id": rec["id"], "video_id": vid, "item_id": j.get("id"),
                           "key": key, "by": by}])
    return {"ops": ops, "created": created, "added": added, "left_today": max(0, cap - _today_count(PLAYLIST_KINDS))}


# --------------------------------------------------------------------------- rollback
def rollback(db: Session, video_id: str | None = None, playlist_id: str | None = None, transport=None) -> dict:
    """Put back what the app changed: a video's old title/description/tags (only the parts still as the app
    left them - an edit he made since is kept), its playlist entries; or a whole playlist the app created."""
    transport = transport or xp.TRANSPORT
    _gate_edit(db)
    now = inv.iso_utc(utcnow())
    if playlist_id:
        st = _playlist_state()
        key, rec = next(((k, r) for k, r in st.get("playlists", {}).items() if r.get("id") == playlist_id), (None, None))
        if not rec:
            raise Refused("The app did not make this playlist")
        if rec.get("created_by_app"):
            _send(db, "DELETE", "playlists", {"id": playlist_id}, None, transport)
        else:
            for item in list(rec.get("items", {}).values()):
                if item:
                    _send(db, "DELETE", "playlistItems", {"id": item}, None, transport)
        rec["deleted_at"] = now
        rec["items"] = {}
        _save_playlists(st)
        _mark(lambda e: e.get("playlist_id") == playlist_id and e.get("kind") in PLAYLIST_KINDS, rolled_back_at=now)
        _add_history([{"kind": "rollback_playlist", "playlist_id": playlist_id, "by": "owner"}])
        activity.log(db, "crossposter", "YouTube playlist rolled back by the owner", "ok", source="youtube_api",
                     evidence={"playlist_id": playlist_id}, external_write=True)
        return {"rolled_back": playlist_id, "kind": "playlist"}
    if not video_id:
        raise Refused("Say which video")
    entries = [e for e in history() if e.get("video_id") == video_id and e.get("kind") in UPDATE_KINDS
               and not e.get("rolled_back_at")]
    if not entries:
        raise Refused("The app has not changed this video")
    first, last = entries[0], entries[-1]
    sn = _fresh(db, video_id, transport)
    if sn is None:
        raise Refused("This video is not on YouTube any more")
    cur = _snip(sn)
    old, ours = first["old"], last["new"]
    title = old["title"] if cur["title"] == ours["title"] else cur["title"]
    if cur["description"] == ours["description"]:
        desc = old["description"]
    else:   # he edited it since: only our own added lines come out
        desc = cur["description"]
        for e in entries:
            for piece in _added_pieces(e["old"]["description"], e["new"]["description"]):
                desc = desc.replace(piece, "")
        desc = re.sub(r"\n{3,}", "\n\n", desc).strip()
    tags = old["tags"] if cur["tags"] == ours["tags"] else cur["tags"]
    new = {"title": title, "description": desc, "tags": tags, "categoryId": old.get("categoryId") or cur.get("categoryId"),
           "defaultLanguage": cur.get("defaultLanguage")}
    _update(db, video_id, new, transport)
    removed = 0
    st = _playlist_state()
    for rec in st.get("playlists", {}).values():
        item = (rec.get("items") or {}).pop(video_id, None)
        if item:
            _send(db, "DELETE", "playlistItems", {"id": item}, None, transport)
            removed += 1
    _save_playlists(st)
    _mark(lambda e: e.get("video_id") == video_id and (e.get("kind") in UPDATE_KINDS or e.get("kind") == "playlist_add")
          and not e.get("rolled_back_at"), rolled_back_at=now)
    _add_history([{"kind": "rollback", "video_id": video_id, "old": cur, "new": new, "by": "owner"}])
    _patch_inventory(video_id, new)
    activity.log(db, "crossposter", "YouTube video text put back by the owner", "ok", source="youtube_api",
                 evidence={"video_id": video_id, "playlist_items_removed": removed}, external_write=True)
    return {"rolled_back": video_id, "kind": "video", "title": title, "playlist_items_removed": removed}


def _added_pieces(before: str, after: str) -> list[str]:
    """The text the app added around his description (what rollback may take out)."""
    before, after = before or "", after or ""
    if not before.strip():
        return [after] if after else []
    i = after.find(before)
    if i < 0:
        return []
    return [p for p in (after[:i], after[i + len(before):]) if p.strip()]


# --------------------------------------------------------------------------- the page
def overview(db: Session, page_no: int = 1, per_page: int = 20, kind: str = "all", compute: bool = True,
             transport=None) -> dict:
    from . import youtube
    data = inv.load(db)
    cands = candidates(db, kind, data)
    per_page = max(1, min(50, per_page))
    page_no = max(1, page_no)
    chunk = cands[(page_no - 1) * per_page: page_no * per_page]
    sessions = inv.read_json("revive_plan.json", {}).get("sessions") or {}
    hist = history()
    applied = {e["video_id"]: e for e in hist if e.get("kind") in UPDATE_KINDS and e.get("video_id")}
    items = []
    for v in chunk:
        ev = evaluate(db, v, transport) if compute else None
        p = proposal(db, v, transport, ev=ev, sessions=sessions, data=data) if ev else None
        if p:
            p.pop("parts", None)
        e = applied.get(v["id"])
        items.append({"video": {k: v.get(k) for k in ("id", "title", "url", "views", "likes", "is_short", "published_at",
                                                       "duration_s", "title_kind", "no_description")}
                               | {"thumb": (v.get("thumbs") or {}).get("medium") or (v.get("thumbs") or {}).get("high")},
                      "evidence": ev, "proposal": p,
                      "status": (("rolled_back" if e.get("rolled_back_at") else "applied") if e else
                                 ("nothing_to_change" if p and p["nothing_to_change"] else None)),
                      "applied_at": e.get("at") if e else None})
    st = _playlist_state()
    return {"total": len(cands), "page": page_no, "per_page": per_page, "kind": kind,
            "totals": {"long": sum(1 for v in cands if v.get("is_short") is False),
                       "short": sum(1 for v in cands if v.get("is_short"))},
            "items": items, "inventory_at": data.get("at"), "can_edit": youtube.can_edit(db),
            "settings": {"auto": bool(settings.get(db, K_AUTO, False)), "per_day": _setting_int(db, K_PER_DAY, 20, 0, 200),
                         "min_confidence": min_confidence(db), "playlists": bool(settings.get(db, K_PLAYLISTS, True)),
                         "playlist_ops_per_day": _setting_int(db, K_PL_OPS, 60, 0, 400)},
            "today": {"updates": _today_count(UPDATE_KINDS), "playlist_ops": _today_count(PLAYLIST_KINDS)},
            "history": [{k: e.get(k) for k in ("n", "kind", "video_id", "playlist_id", "at", "by", "rolled_back_at",
                                               "video_kind", "confidence")}
                        | ({"old_title": e["old"].get("title"), "new_title": e["new"].get("title")}
                           if e.get("old") and e.get("new") else {}) for e in hist[-30:]][::-1],
            "playlists": [{"key": k, "id": r.get("id"), "title": r.get("title"), "videos": len(r.get("items") or {}),
                           "created_by_app": r.get("created_by_app"), "deleted_at": r.get("deleted_at"),
                           "url": f"https://www.youtube.com/playlist?list={r.get('id')}"}
                          for k, r in st.get("playlists", {}).items()]}
