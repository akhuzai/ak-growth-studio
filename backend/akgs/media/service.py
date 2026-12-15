"""Authorized-folder watcher + per-asset pipeline + published-media retrieval/analysis."""
from __future__ import annotations

import logging
import os
import threading
import time
from datetime import timedelta
from pathlib import Path

import httpx
from PIL import Image
from sqlalchemy.orm import Session

from .. import activity, settings
from ..config import get_config
from ..models import LocalAsset, Media, WatchedFolder, utcnow
from . import analyze as A
from . import creative, probe as P, recognition

log = logging.getLogger("akgs.media")
STABLE_SECONDS = 15
MEDIA_DOWNLOAD_LIMIT = 2 * 1024 ** 3


# --------------------------------------------------------------------------- folder scanning
def scan_folder(db: Session, folder: WatchedFolder) -> dict:
    root = Path(folder.path)
    if not root.exists():
        if folder.available:
            activity.log(db, "system_recovery", f"Folder unavailable (drive disconnected?): {folder.label or folder.path}", "warn")
        folder.available = False
        return {"available": False}
    if not folder.available:
        activity.log(db, "system_recovery", f"Folder reconnected - rescanning: {folder.label or folder.path}", "ok")
    folder.available = True
    found = new = changed = 0
    seen = set()
    walker = root.rglob("*") if folder.recursive else root.glob("*")
    for p in walker:
        try:
            if not p.is_file() or p.name.startswith(".") or p.is_symlink():
                continue
            # never follow anything outside the authorized root
            rp = p.resolve()
            rp.relative_to(root.resolve())
        except (OSError, ValueError):
            continue
        kind, note = P.classify(p)
        if kind is None and note is None:
            continue
        found += 1
        if found % 100 == 0:
            db.commit()  # a big folder must not hold the database write lock for the whole scan
        sp = str(rp)
        seen.add(sp)
        st = p.stat()
        if st.st_size > P.MAX_FILE_BYTES:
            continue
        a = db.query(LocalAsset).filter_by(path=sp).first()
        if a is None:
            a = LocalAsset(folder_id=folder.id, path=sp, filename=p.name, kind=kind or "unsupported",
                           ext=p.suffix.lower(), size=st.st_size, mtime=st.st_mtime,
                           status="unsupported" if kind is None else "discovered", status_note=note)
            db.add(a)
            db.flush()
            new += 1
        elif a.size != st.st_size or abs(a.mtime - st.st_mtime) > 1:
            a.size, a.mtime = st.st_size, st.st_mtime
            if a.status not in ("unsupported",):
                a.status, a.analysis_version = "discovered", 0  # content changed -> re-analyse once
            changed += 1
        elif a.status == "missing":
            a.status = "analyzed" if a.analysis else "discovered"
        # stability: unchanged size/mtime for STABLE_SECONDS since last check => fully written
        if a.status == "discovered" and time.time() - st.st_mtime >= STABLE_SECONDS:
            a.status = "stable"
            from ..jobs.core import enqueue
            enqueue(db, "analyze_asset" if a.kind == "video" else "analyze_photo", {"asset_id": a.id},
                    priority=3, dedupe_key=f"asset:{a.id}:{int(a.mtime)}")
    for a in db.query(LocalAsset).filter(LocalAsset.folder_id == folder.id, LocalAsset.status != "missing"):
        if a.path not in seen:
            a.status = "missing"  # file moved/deleted or drive gone; record kept, original never touched
    folder.last_scan_at = utcnow()
    folder.file_count = found
    if new:
        activity.log(db, "system_recovery", f"New local media discovered ({new})", "ok",
                     source=f"folder:{folder.label or folder.path}")
    return {"found": found, "new": new, "changed": changed}


class FolderWatcher:
    """Instant notifications via watchdog; periodic scans remain the source of truth."""

    def __init__(self):
        self._observer = None
        self._lock = threading.Lock()
        self._last_kick: dict[int, float] = {}

    def start(self, folders: list[tuple[int, str]]) -> None:
        try:
            from watchdog.events import FileSystemEventHandler
            from watchdog.observers import Observer
        except ImportError:  # pragma: no cover
            return
        self.stop()
        obs = Observer()
        watcher = self

        class H(FileSystemEventHandler):
            def __init__(self, fid):
                self.fid = fid

            def on_any_event(self, event):
                if event.is_directory:
                    return
                watcher.kick(self.fid)

        for fid, path in folders:
            if os.path.isdir(path):
                try:
                    obs.schedule(H(fid), path, recursive=True)
                except OSError:
                    continue
        obs.daemon = True
        obs.start()
        self._observer = obs

    def kick(self, fid: int) -> None:
        now = time.time()
        with self._lock:
            if now - self._last_kick.get(fid, 0) < 20:
                return
            self._last_kick[fid] = now
        from ..db import session_scope
        from ..jobs.core import enqueue
        try:
            with session_scope() as db:
                enqueue(db, "folder_scan", {"folder_id": fid}, priority=4, dedupe_key=f"fscan:{fid}",
                        run_after=utcnow() + timedelta(seconds=STABLE_SECONDS + 2))
        except Exception:  # noqa: BLE001
            log.exception("watch kick failed")

    def stop(self) -> None:
        if self._observer:
            self._observer.stop()
            self._observer = None


watcher = FolderWatcher()


# --------------------------------------------------------------------------- asset pipeline
def _paths(asset_id: int) -> dict[str, Path]:
    cfg = get_config()
    return {"thumb": cfg.sub("thumbs") / f"asset_{asset_id}.jpg", "proxy": cfg.sub("proxies") / f"asset_{asset_id}.mp4",
            "covers": cfg.sub("covers") / f"asset_{asset_id}", "previews": cfg.sub("previews") / f"asset_{asset_id}"}


# live progress of the analysis running now (asset id -> {pct, step}); shown on the library and studio cards
PROGRESS: dict[int, dict] = {}


def _prog(a, pct: int, step: str) -> None:
    PROGRESS[a.id] = {"pct": pct, "step": step}


def analyze_asset(db: Session, a: LocalAsset) -> tuple[dict, float]:
    src = Path(a.path)
    if not src.exists():
        a.status = "missing"
        return {"missing": True}, 0.0
    if a.analysis_version >= A.ANALYSIS_VERSION and a.status == "analyzed":
        return {"cached": True}, 0.0  # unchanged file - never re-analysed
    a.status = "analyzing"
    # Commit now: hashing and FFmpeg analysis below can take minutes, and an open write transaction would
    # lock the database for the API and every other job ("database is locked", app stuck on loading).
    db.commit()
    pth = _paths(a.id)
    _prog(a, 5, "reading the file · يقرا الملف")
    a.content_hash = P.content_hash(src)
    dup = db.query(LocalAsset).filter(LocalAsset.content_hash == a.content_hash, LocalAsset.id != a.id,
                                      LocalAsset.duplicate_of.is_(None)).first()
    if dup and dup.analysis_version >= A.ANALYSIS_VERSION:
        a.duplicate_of = dup.id
        a.probe, a.analysis, a.covers, a.phash = dup.probe, dup.analysis, dup.covers, dup.phash
        a.thumb_path, a.proxy_path, a.recognition, a.tags = dup.thumb_path, dup.proxy_path, dup.recognition, dup.tags
        a.status, a.analysis_version, a.status_note = "analyzed", dup.analysis_version, f"duplicate of asset #{dup.id}"
        return {"duplicate_of": dup.id}, 0.0
    _prog(a, 15, "checking quality · يفحص الجودة")
    pr = P.summarize_probe(P.ffprobe(src))
    a.probe = pr
    a.captured_at = P.parse_creation(pr.get("creation_time"))
    a.thumb_path = creative.thumb_from(src, pth["thumb"], pr)
    height = int(settings.get(db, "media.proxy_height"))
    work = src
    if (pr.get("height") or 0) > height * 1.3 or (pr.get("size") or 0) > 150 * 1024 ** 2:
        a.proxy_path = str(P.make_proxy(src, pth["proxy"], height, settings.get(db, "media.hwaccel")))
        work = Path(a.proxy_path)
    _prog(a, 30, "watching every frame · يشوف الفريمات")
    analysis = A.analyze_video(work, {**pr, **({"width": pr["width"], "height": pr["height"]})})
    analysis["analyzed_from"] = "proxy" if work != src else "original"
    a.analysis = analysis
    _prog(a, 70, "finding covers · يدور الغلاف")
    a.phash = creative.mid_phash(work, pr)
    a.covers = creative.find_covers(work if work != src else src, pr, pth["covers"])
    # recognition on 3 strongest-moment frames
    frames = []
    for m in analysis.get("strongest_moments", [])[:3]:
        try:
            fp = P.extract_frame(work, m["t"], pth["covers"] / f"rec_{m['t']}.jpg", width=768)
            frames.append(Image.open(fp))
        except RuntimeError:
            pass
    _prog(a, 85, "recognising the car · يتعرف على السيارة")
    rec, cost = recognition.recognize(db, frames, asset_id=a.id)
    a.recognition = rec
    a.tags = derive_tags(analysis, rec, pr, a.filename)
    a.scores = quality_scores(analysis, pr)
    a.analysis_version = A.ANALYSIS_VERSION
    PROGRESS.pop(a.id, None)
    a.status = "analyzed"
    match_published(db, a)
    return {"duration": pr.get("duration"), "recommendations": len(analysis.get("recommendations", []))}, cost


def analyze_photo_asset(db: Session, a: LocalAsset) -> tuple[dict, float]:
    src = Path(a.path)
    if not src.exists():
        a.status = "missing"
        return {"missing": True}, 0.0
    if a.analysis_version >= A.ANALYSIS_VERSION and a.status == "analyzed":
        return {"cached": True}, 0.0
    try:
        img = P.load_photo(src)
    except RuntimeError as e:
        a.status, a.status_note = "unsupported", str(e)
        return {"unsupported": str(e)}, 0.0
    a.content_hash = P.content_hash(src)
    a.phash = P.dhash(img)
    pth = _paths(a.id)
    pth["thumb"].parent.mkdir(parents=True, exist_ok=True)
    t = img.copy()
    t.thumbnail((480, 480))
    t.save(pth["thumb"], quality=85)
    a.thumb_path = str(pth["thumb"])
    a.probe = {"width": img.width, "height": img.height, "size": src.stat().st_size}
    a.analysis = A.analyze_photo(img)
    rec, cost = recognition.recognize(db, [img], asset_id=a.id)
    a.recognition = rec
    a.tags = derive_tags(a.analysis, rec, a.probe, a.filename)
    a.scores = {"quality": round(min(1.0, (min(1, a.analysis["sharpness"] / 300) * 0.5 +
                                          (1 - a.analysis["clipped_highlights_pct"] / 10) * 0.3 +
                                          min(1, a.analysis["contrast"] / 60) * 0.2)), 3)}
    a.analysis_version = A.ANALYSIS_VERSION
    a.status = "analyzed"
    return {"photo": True}, cost


def derive_tags(analysis: dict, rec: dict, pr: dict, filename: str) -> dict:
    au = (analysis.get("audio") or {}).get("heuristic_classes", {})
    tags = {
        "night": {"value": bool((analysis.get("exposure") or analysis).get("night_like")), "source": "measured"},
        "motion": {"value": (analysis.get("motion") or {}).get("intensity"), "source": "measured"},
        "engine_audio": {"value": au.get("engine_or_exhaust_like", 0) > 0.55, "source": "audio heuristic"},
        "music_like": {"value": au.get("music_like", 0) > 0.6, "source": "audio heuristic"},
        "vertical": {"value": bool(pr.get("height") and pr.get("width") and pr["height"] > pr["width"]), "source": "measured"},
        "is_360": {"value": bool(pr.get("spherical_360")), "source": "metadata"},
        "device": {"value": " ".join(x for x in (pr.get("device_make"), pr.get("device_model")) if x) or None, "source": "metadata"},
    }
    if rec.get("status") == "verified":
        tags["vehicle"] = {"value": rec["vehicle"], "source": "owner", "verified": True}
    elif rec.get("status") == "likely":
        tags["vehicle"] = {"value": rec["vehicle"], "source": rec.get("source"), "verified": False}
    if rec.get("category"):
        tags["category"] = {"value": rec["category"], "source": rec.get("source"), "verified": False}
    if rec.get("scene"):
        tags["scene"] = {"value": rec["scene"], "source": rec.get("source"), "verified": False}
    if rec.get("color"):
        tags["color"] = {"value": rec["color"], "source": rec.get("source"), "verified": False}
    return tags


def quality_scores(analysis: dict, pr: dict) -> dict:
    import math
    sharp = (analysis.get("sharpness") or {}).get("median", 0)
    shake = (analysis.get("camera_shake") or {}).get("jitter_px", 0)
    clip = (analysis.get("audio") or {}).get("clipping", False)
    hi = (analysis.get("exposure") or {}).get("clipped_highlights_pct", 0)
    q = (min(1, math.log1p(sharp) / 6) * 0.35 + max(0, 1 - shake / 4) * 0.2 + (0 if clip else 0.15)
         + max(0, 1 - hi / 8) * 0.15 + (0.15 if (pr.get("height") or 0) >= 1080 else 0.07))
    hook = analysis.get("hook") or {}
    h = 0.5
    if hook:
        h = min(1.0, 0.35 + 0.25 * min(2, hook.get("relative_motion_0_3s", 1)) - (0.3 if hook.get("black_start") else 0)
                - (0.15 if hook.get("strongest_moment_s", 0) >= 3 else 0))
    return {"quality": round(max(0, min(1, q)), 3), "hook": round(max(0, h), 3)}


def match_published(db: Session, a: LocalAsset) -> None:
    """Link a local original to a published post (phash of thumbnail vs local frame, +-2s duration)."""
    if not a.phash:
        return
    for m in db.query(Media).filter(Media.phash.isnot(None), Media.local_asset_id.is_(None)).limit(2000):
        if P.hamming(a.phash, m.phash) <= 10:
            m.local_asset_id = a.id
            a.published_media_id = m.id
            activity.log(db, "video_director", "Local original matched to published post", "ok",
                         evidence={"asset": a.filename, "permalink": m.permalink, "hamming": P.hamming(a.phash, m.phash)})
            break


# --------------------------------------------------------------------------- published media
def _download(url: str, dst: Path, transport=None) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".part")
    with httpx.Client(transport=transport, timeout=120, follow_redirects=True) as http:
        with http.stream("GET", url) as r:
            if r.status_code in (403, 410):
                raise PermissionError("media URL expired or not permitted")
            r.raise_for_status()
            size = 0
            with tmp.open("wb") as f:
                for chunk in r.iter_bytes(1 << 20):
                    size += len(chunk)
                    if size > MEDIA_DOWNLOAD_LIMIT:
                        raise ValueError("media too large")
                    f.write(chunk)
    os.replace(tmp, dst)
    return dst


def analyze_published(db: Session, m: Media, client=None, transport=None) -> tuple[dict, float]:
    cfg = get_config()
    note = []
    cost = 0.0
    # refresh expired CDN URLs via the API (they expire after a while)
    if client and (not m.media_url or not m.media_url_fetched_at or utcnow() - m.media_url_fetched_at > timedelta(hours=6)):
        try:
            d = client.get_media(m.ig_media_id, fields="id,media_url,thumbnail_url,media_type")
            m.media_url, m.thumbnail_url = d.get("media_url"), d.get("thumbnail_url") or m.thumbnail_url
            m.media_url_fetched_at = utcnow()
        except Exception as e:  # noqa: BLE001
            note.append(f"could not refresh media URL: {e}")
    db.commit()  # release the write lock before downloads and FFmpeg (see analyze_asset)
    # thumbnail / image
    thumb_url = m.thumbnail_url or (m.media_url if m.media_type == "IMAGE" else None)
    if thumb_url:
        try:
            tp = _download(thumb_url, cfg.sub("thumbs") / f"media_{m.id}.jpg", transport)
            img = Image.open(tp).convert("RGB")
            m.thumb_path = str(tp)
            m.phash = P.dhash(img)
            feats = dict(m.features or {})
            feats["thumbnail"] = A.analyze_photo(img)
            m.features = feats
            m.analysis_level = "thumbnail"
        except Exception as e:  # noqa: BLE001
            note.append(f"thumbnail unavailable: {e}")
    db.commit()
    if m.media_type == "VIDEO" and m.media_url:
        try:
            vp = _download(m.media_url, cfg.sub("media_cache") / f"media_{m.id}.mp4", transport)
            pr = P.summarize_probe(P.ffprobe(vp))
            an = A.analyze_video(vp, pr)
            feats = dict(m.features or {})
            feats.update({"probe": pr, "video": an})
            m.features = feats
            m.local_cache_path = str(vp)
            m.analysis_level = "full"
            frames = []
            for mo in an.get("strongest_moments", [])[:3]:
                try:
                    frames.append(Image.open(P.extract_frame(vp, mo["t"], cfg.sub("covers") / f"media_{m.id}_{mo['t']}.jpg", 768)))
                except RuntimeError:
                    pass
            rec, cost = recognition.recognize(db, frames, media_id=m.id, caption=m.caption)
            _apply_rec(m, rec)
        except Exception as e:  # noqa: BLE001
            note.append(f"video file not accessible for analysis ({e}); partial analysis only")
    elif m.media_type == "IMAGE" and m.thumb_path:
        rec, cost = recognition.recognize(db, [Image.open(m.thumb_path)], media_id=m.id, caption=m.caption)
        _apply_rec(m, rec)
        m.analysis_level = "full"
    if m.analysis_level != "full":
        # try the local original
        if m.phash:
            for a in db.query(LocalAsset).filter(LocalAsset.phash.isnot(None), LocalAsset.status == "analyzed").limit(5000):
                if P.hamming(a.phash, m.phash) <= 10:
                    m.local_asset_id, a.published_media_id = a.id, m.id
                    feats = dict(m.features or {})
                    feats["video"] = a.analysis
                    feats["from_local_original"] = a.filename
                    m.features = feats
                    m.analysis_level = "full"
                    note.append(f"analysed via matched local original {a.filename}")
                    break
        if m.analysis_level != "full":
            rec, _ = recognition.recognize(db, [], media_id=m.id, caption=m.caption)
            _apply_rec(m, rec)
            if m.analysis_level == "none":
                m.analysis_level = "metadata"
    m.analysis_status = "done"
    m.analysis_note = "; ".join(note) or None
    return {"level": m.analysis_level, "note": m.analysis_note}, cost


def _apply_rec(m: Media, rec: dict) -> None:
    tags = dict(m.tags or {})
    if rec.get("status") == "verified":
        tags["vehicle"] = {"value": rec["vehicle"], "source": "owner", "verified": True}
    elif rec.get("status") == "likely":
        tags["vehicle"] = {"value": rec["vehicle"], "source": rec.get("source"), "verified": False}
    elif rec.get("hints"):
        tags["vehicle_hint"] = {"value": [f"{h['make']} {h['model']}".strip() for h in rec["hints"]], "source": "caption text", "verified": False}
    for k in ("category", "scene", "color"):
        if rec.get(k):
            tags[k] = {"value": rec[k], "source": rec.get("source"), "verified": False}
    tags["recognition"] = {"value": rec.get("status"), "candidates": rec.get("candidates", []), "source": rec.get("source")}
    m.tags = tags
