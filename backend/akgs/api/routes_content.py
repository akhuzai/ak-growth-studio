"""Content: published media, local assets, search, folders, captions, previews, calendar, analytics."""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import activity, settings
from ..comments.lang import normalize_arabic
from ..comments.voice import similarity
from ..config import get_config
from ..ig import metrics as M
from ..ig.account import active_account
from ..intel import content as icontent
from ..intel import perf
from ..jobs.core import enqueue
from ..models import (CalendarItem, EditPreview, Fact, GeneratedCaption, LocalAsset, Media, MetricSnapshot, WatchedFolder,
                      utcnow)
from ..security.core import PathNotAllowed, safe_resolve, validate_watch_folder
from .deps import Auth, get_db, iso, page_params, row

router = APIRouter(prefix="/api", dependencies=[Auth])

MEDIA_FIELDS = ["id", "ig_media_id", "media_type", "media_product_type", "caption", "permalink", "timestamp", "like_count",
                "comments_count", "is_trial", "is_collab", "origin", "analysis_status", "analysis_level", "analysis_note",
                "poll_tier", "last_synced_at", "local_asset_id"]
ASSET_FIELDS = ["id", "filename", "kind", "ext", "size", "status", "status_note", "captured_at", "discovered_at",
                "published_media_id", "duplicate_of", "approved_for_publish", "folder_id"]


def _metrics_block(db: Session, m: Media) -> dict:
    out = {}
    names = (M.REEL_METRICS + M.REEL_OPTIONAL) if m.media_product_type == "REELS" else M.FEED_METRICS
    for name in names:
        snap = (db.query(MetricSnapshot).filter_by(media_id=m.id, metric=name).order_by(MetricSnapshot.captured_at.desc()).first())
        meta = M.MEDIA_METRICS.get(name, {})
        out[name] = {"value": snap.value if snap and snap.available else None,
                     "available": bool(snap and snap.available), "captured_at": iso(snap.captured_at) if snap else None,
                     "age_hours": round(snap.age_hours, 1) if snap and snap.age_hours is not None else None,
                     "error": snap.error if snap and not snap.available else None,
                     "label": meta.get("label", name), "definition": meta.get("def"), "unit": meta.get("unit"),
                     "source": "Instagram Graph API media insights",
                     "cross_platform": bool(meta.get("cross_platform")), "period": "lifetime"}
    return out


def reel_kind(m: Media) -> str:
    """trial = confirmed Trial Reel (published by the app as one, or marked by the owner);
    possible_trial = reel Instagram reports as not shared to the profile feed, not confirmed either way."""
    if m.is_story:
        return "story"
    if m.media_product_type != "REELS":
        return "post"
    if m.is_trial:
        return "trial"
    f = m.features or {}
    if f.get("is_shared_to_feed") is False and f.get("trial_source") != "owner_not_trial":
        return "possible_trial"
    return "reel"


def media_dict(db: Session, m: Media, full: bool = False) -> dict:
    d = row(m, MEDIA_FIELDS)
    d["reel_kind"] = reel_kind(m)
    d["thumb"] = f"/api/files/media/{m.id}" if m.thumb_path else (m.thumbnail_url or None)
    d["tags"] = m.tags
    d["momentum"] = m.momentum
    v, age = perf.performance_index(db, m)
    d["views_index"] = {"value": v, "at_age_h": age}
    d["views_latest"] = perf.latest(db, m.id, "views")
    if full:
        d["metrics"] = _metrics_block(db, m)
        d["features"] = m.features
        d["facts"] = [row(f, ["id", "key", "value", "verified", "source"]) for f in db.query(Fact).filter_by(media_id=m.id)]
        d["checkpoints"] = [{"checkpoint": s.checkpoint, "age_h": s.age_hours, "metric": s.metric, "value": s.value,
                             "captured_at": iso(s.captured_at)} for s in db.query(MetricSnapshot).filter(
            MetricSnapshot.media_id == m.id, MetricSnapshot.checkpoint.isnot(None), MetricSnapshot.metric == "views")
            .order_by(MetricSnapshot.captured_at)]
    return d


@router.get("/media")
def list_media(limit: int = 50, offset: int = 0, kind: str | None = None, q: str | None = None, trial: bool | None = None,
               db: Session = Depends(get_db)):
    limit, offset = page_params(limit, offset)
    qry = db.query(Media)
    if kind == "reels":  # regular reels (confirmed Trial Reels are listed under kind=trials)
        qry = qry.filter(Media.media_product_type == "REELS", Media.is_trial.is_(False))
    elif kind == "trials":
        rows = [m for m in qry.filter(Media.media_product_type == "REELS").order_by(Media.timestamp.desc())
                if reel_kind(m) in ("trial", "possible_trial")]
        return {"total": len(rows), "items": [media_dict(db, m) for m in rows[offset:offset + limit]]}
    elif kind == "stories":
        qry = qry.filter(Media.is_story.is_(True))
    elif kind == "posts":
        qry = qry.filter(Media.media_product_type != "REELS", Media.is_story.is_(False))
    if trial is not None:
        qry = qry.filter(Media.is_trial.is_(trial))
    if q:
        qry = qry.filter(Media.caption.ilike(f"%{q}%"))
    total = qry.count()
    items = qry.order_by(Media.timestamp.desc()).offset(offset).limit(limit).all()
    return {"total": total, "items": [media_dict(db, m) for m in items]}


@router.get("/media/{media_id}")
def get_media(media_id: int, db: Session = Depends(get_db)):
    m = db.get(Media, media_id)
    if not m:
        raise HTTPException(404)
    return media_dict(db, m, full=True)


class FactIn(BaseModel):
    key: str = Field(pattern=r"^[a-z_]{2,40}$")
    value: str = Field(min_length=1, max_length=300)


@router.post("/media/{media_id}/facts")
def add_media_fact(media_id: int, body: FactIn, db: Session = Depends(get_db)):
    m = db.get(Media, media_id)
    if not m:
        raise HTTPException(404)
    db.query(Fact).filter_by(media_id=m.id, key=body.key).delete()
    db.add(Fact(key=body.key, value=body.value.strip(), scope="media", media_id=m.id, verified=True, source="owner"))
    if body.key == "car":
        tags = dict(m.tags or {})
        tags["vehicle"] = {"value": body.value.strip(), "source": "owner", "verified": True}
        m.tags = tags
    activity.log(db, "brand_voice", f"Owner verified fact for post: {body.key}", "ok")
    return {"ok": True}


# --------------------------------------------------------------------------- assets
def asset_dict(a: LocalAsset, full: bool = False) -> dict:
    d = row(a, ASSET_FIELDS)
    d["thumb"] = f"/api/files/asset/{a.id}" if a.thumb_path else None
    from ..media.service import PROGRESS
    d["progress"] = PROGRESS.get(a.id) if a.status == "analyzing" else None
    d["tags"], d["scores"], d["recognition"] = a.tags, a.scores, a.recognition
    d["duration"] = (a.probe or {}).get("duration")
    d["resolution"] = f"{(a.probe or {}).get('width')}x{(a.probe or {}).get('height')}" if a.probe else None
    if full:
        d["path"] = a.path
        d["probe"], d["analysis"] = a.probe, a.analysis
        d["covers"] = [{**c, "url": f"/api/files/cover/{a.id}/{Path(c['path']).name}",
                        "previews": {k: f"/api/files/cover/{a.id}/{Path(v).name}" for k, v in c.get("previews", {}).items()}}
                       for c in (a.covers or [])]
    return d


@router.get("/assets")
def list_assets(limit: int = 60, offset: int = 0, status: str | None = None, unpublished: bool = False,
                kind: str | None = None, db: Session = Depends(get_db)):
    limit, offset = page_params(limit, offset)
    q = db.query(LocalAsset)
    if status:
        q = q.filter(LocalAsset.status == status)
    if kind:
        q = q.filter(LocalAsset.kind == kind)
    if unpublished:
        q = q.filter(LocalAsset.published_media_id.is_(None))
    total = q.count()
    return {"total": total, "items": [asset_dict(a) for a in q.order_by(LocalAsset.discovered_at.desc()).offset(offset).limit(limit)]}


@router.get("/assets/{asset_id}")
def get_asset(asset_id: int, db: Session = Depends(get_db)):
    a = db.get(LocalAsset, asset_id)
    if not a:
        raise HTTPException(404)
    d = asset_dict(a, full=True)
    d["facts"] = [row(f, ["id", "key", "value", "verified"]) for f in db.query(Fact).filter_by(asset_id=a.id)]
    d["previews"] = [{**row(p, ["id", "variant", "status", "rationale", "segments", "ffmpeg_cmd", "error", "created_at"]),
                      "url": f"/api/files/preview/{p.id}" if p.output_path else None,
                      "otio_url": f"/api/files/otio/{p.id}" if p.otio_path else None}
                     for p in db.query(EditPreview).filter_by(asset_id=a.id)]
    d["captions"] = [row(c, ["id", "style", "text", "generator", "flags", "created_at", "used"])
                     for c in db.query(GeneratedCaption).filter_by(asset_id=a.id).order_by(GeneratedCaption.id.desc()).limit(20)]
    return d


class CorrectionIn(BaseModel):
    key: str = Field(pattern=r"^(car|category|scene|camera|mount|location|event|color)$")
    value: str = Field(min_length=1, max_length=200)


@router.post("/assets/{asset_id}/correct")
def correct_asset(asset_id: int, body: CorrectionIn, db: Session = Depends(get_db)):
    """Owner correction - becomes a verified fact that recognition will never override."""
    a = db.get(LocalAsset, asset_id)
    if not a:
        raise HTTPException(404)
    db.query(Fact).filter_by(asset_id=a.id, key=body.key).delete()
    db.add(Fact(key=body.key, value=body.value.strip(), scope="asset", asset_id=a.id, verified=True, source="owner"))
    tags = dict(a.tags or {})
    tag_key = "vehicle" if body.key == "car" else body.key
    tags[tag_key] = {"value": body.value.strip(), "source": "owner", "verified": True}
    a.tags = tags
    if body.key == "car":
        a.recognition = {**(a.recognition or {}), "status": "verified", "vehicle": body.value.strip(), "source": "owner correction"}
    activity.log(db, "auto_recognition", f"Owner correction stored ({body.key})", "ok", evidence={"asset": a.filename})
    enqueue(db, "captions_generate", {"asset_id": a.id}, priority=2, dedupe_key=f"cap2:{a.id}:{body.key}")
    return {"ok": True}


@router.post("/assets/{asset_id}/reanalyze")
def reanalyze(asset_id: int, db: Session = Depends(get_db)):
    a = db.get(LocalAsset, asset_id)
    if not a:
        raise HTTPException(404)
    a.analysis_version, a.status = 0, "stable"
    enqueue(db, "analyze_asset" if a.kind == "video" else "analyze_photo", {"asset_id": a.id}, priority=4,
            dedupe_key=f"asset:{a.id}:re{int(utcnow().timestamp())}", trigger="owner")
    return {"ok": True}


@router.post("/assets/{asset_id}/previews")
def make_previews(asset_id: int, db: Session = Depends(get_db)):
    enqueue(db, "edit_previews", {"asset_id": asset_id}, priority=4, dedupe_key=f"edits:{asset_id}", trigger="owner")
    return {"queued": True}


class ApproveIn(BaseModel):
    approved: bool


@router.post("/assets/{asset_id}/approve")
def approve_asset(asset_id: int, body: ApproveIn, db: Session = Depends(get_db)):
    a = db.get(LocalAsset, asset_id)
    if not a:
        raise HTTPException(404)
    a.approved_for_publish = body.approved
    return {"ok": True}


# --------------------------------------------------------------------------- files (data dir only)
@router.get("/files/{kind}/{ident}")
@router.get("/files/{kind}/{ident}/{name}")
def files(kind: str, ident: int, name: str | None = None, db: Session = Depends(get_db)):
    cfg = get_config()
    roots = [cfg.data_dir]
    p: str | None = None
    if kind == "asset":
        a = db.get(LocalAsset, ident)
        p = a.thumb_path if a else None
    elif kind == "media":
        m = db.get(Media, ident)
        p = m.thumb_path if m else None
    elif kind == "cover" and name:
        if not re.fullmatch(r"[\w.\-]+\.jpg", name):
            raise HTTPException(400)
        p = str(cfg.sub("covers") / f"asset_{ident}" / name)
    elif kind == "proxy":
        a = db.get(LocalAsset, ident)
        p = a.proxy_path if a else None
    elif kind in ("preview", "otio"):
        ep = db.get(EditPreview, ident)
        p = (ep.output_path if kind == "preview" else ep.otio_path) if ep else None
    if not p:
        raise HTTPException(404)
    try:
        path = safe_resolve(p, roots)
    except PathNotAllowed:
        raise HTTPException(403)
    if not path.exists():
        raise HTTPException(404)
    return FileResponse(path, headers={"Cache-Control": "private, max-age=86400"})


# --------------------------------------------------------------------------- search
COLOR_WORDS = {"white", "black", "red", "blue", "yellow", "green", "orange", "grey", "gray", "silver", "purple", "pink",
               "ابيض", "اسود", "احمر", "ازرق", "اصفر", "اخضر"}


@router.get("/search")
def search(q: str, db: Session = Depends(get_db)):
    """Natural-language-ish search over verified tags, recognition, metadata, captions and audio features."""
    text = normalize_arabic(q.lower())
    terms = [t for t in re.findall(r"[\w؀-ۿ-]+", text) if t not in {"show", "find", "all", "my", "videos", "video",
                                                                           "clips", "with", "the", "of", "me", "filmed", "at", "on"}]
    want_unpub = any(w in text for w in ("unpublished", "never posted", "not posted", "ما نزلت"))
    want_night = "night" in text or "ليل" in text
    want_engine = any(w in text for w in ("engine", "exhaust", "sound", "flame", "صوت"))
    want_top = any(w in text for w in ("highest", "best", "top", "performing"))
    want_360 = "insta360" in text or "360" in text
    results = []
    if not want_unpub:
        for m in db.query(Media).filter(Media.is_story.is_(False)).limit(5000):
            hay = normalize_arabic(" ".join([m.caption or "", str(m.tags or {})]).lower())
            score = sum(1 for t in terms if t in hay)
            if want_night and ((m.tags or {}).get("night") or {}).get("value"):
                score += 1
            if want_360 and "insta360" in hay:
                score += 1
            if score:
                v, _ = perf.performance_index(db, m)
                results.append({"type": "published", "score": score + (v or 0) / 1e9 * (10 if want_top else 0),
                                "views_index": v, **media_dict(db, m)})
    for a in db.query(LocalAsset).filter(LocalAsset.status == "analyzed").limit(10000):
        if want_unpub and a.published_media_id:
            continue
        tags = a.tags or {}
        hay = normalize_arabic(" ".join([a.filename, str(tags), str((a.recognition or {}).get("candidates", ""))]).lower())
        score = sum(1 for t in terms if t in hay)
        if want_night and (tags.get("night") or {}).get("value"):
            score += 1.5
        if want_engine and (tags.get("engine_audio") or {}).get("value"):
            score += 1.5
        if want_360 and ((tags.get("is_360") or {}).get("value") or "insta360" in hay):
            score += 1.5
        colors = [t for t in terms if t in COLOR_WORDS]
        if colors and not any(c in hay for c in colors):
            score -= 1
        if score > 0 or (want_unpub and not terms):
            results.append({"type": "local", "score": score, **asset_dict(a)})
    if want_top:
        results.sort(key=lambda r: (-(r.get("views_index") or 0), -r["score"]))
    else:
        results.sort(key=lambda r: -r["score"])
    return {"query": q, "results": results[:100],
            "method": "matches verified tags, recognition candidates, measured features (night, engine audio, 360), captions, filenames"}


@router.get("/similar/{media_id}")
def similar(media_id: int, db: Session = Depends(get_db)):
    from ..media.probe import hamming
    m = db.get(Media, media_id)
    if not m:
        raise HTTPException(404)
    veh = ((m.tags or {}).get("vehicle") or {}).get("value")
    out = []
    for a in db.query(LocalAsset).filter(LocalAsset.status == "analyzed").limit(10000):
        s = 0.0
        if m.phash and a.phash:
            s += max(0, 24 - hamming(m.phash, a.phash)) / 24
        av = ((a.tags or {}).get("vehicle") or {}).get("value")
        if veh and av and str(veh).lower() == str(av).lower():
            s += 1
        if s > 0.3:
            out.append({"score": round(s, 2), **asset_dict(a)})
    return sorted(out, key=lambda x: -x["score"])[:30]


# --------------------------------------------------------------------------- folders
class FolderIn(BaseModel):
    path: str = Field(max_length=1000)
    label: str | None = Field(default=None, max_length=200)
    recursive: bool = True
    is_publish_folder: bool = False


@router.get("/folders")
def folders(db: Session = Depends(get_db)):
    return [row(f, ["id", "path", "label", "enabled", "recursive", "is_publish_folder", "available", "last_scan_at", "file_count"])
            for f in db.query(WatchedFolder)]


@router.post("/folders")
def add_folder(body: FolderIn, db: Session = Depends(get_db)):
    try:
        p = validate_watch_folder(body.path)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if db.query(WatchedFolder).filter_by(path=str(p)).first():
        raise HTTPException(409, "Folder already authorized")
    f = WatchedFolder(path=str(p), label=body.label or p.name, recursive=body.recursive, is_publish_folder=body.is_publish_folder)
    db.add(f)
    db.flush()
    enqueue(db, "folder_scan", {"folder_id": f.id}, priority=5, dedupe_key=f"fscan:{f.id}", trigger="owner")
    activity.log(db, "system_recovery", f"Media folder authorized: {f.label}", "ok")
    from ..media.service import watcher
    watcher.start([(x.id, x.path) for x in db.query(WatchedFolder).filter_by(enabled=True)])
    return {"id": f.id}


@router.delete("/folders/{folder_id}")
def remove_folder(folder_id: int, db: Session = Depends(get_db)):
    f = db.get(WatchedFolder, folder_id)
    if f:
        f.enabled = False  # stop watching; analysis records kept, files never touched
    return {"ok": True}


@router.post("/folders/{folder_id}/scan")
def scan_now(folder_id: int, db: Session = Depends(get_db)):
    enqueue(db, "folder_scan", {"folder_id": folder_id}, priority=6, dedupe_key=f"fscan:{folder_id}", trigger="owner")
    return {"queued": True}


# --------------------------------------------------------------------------- intelligence views
@router.get("/publish-next")
def get_publish_next(db: Session = Depends(get_db)):
    return settings.get(db, "intel.publish_next", {}) or {"items": []}


@router.post("/publish-next/refresh")
def refresh_publish_next(db: Session = Depends(get_db)):
    return icontent.publish_next(db)


@router.get("/captions/history")
def caption_history(q: str | None = None, db: Session = Depends(get_db)):
    items = []
    for m in db.query(Media).filter(Media.caption.isnot(None)).order_by(Media.timestamp.desc()).limit(500):
        if q and q.lower() not in (m.caption or "").lower():
            continue
        items.append({"source": "published", "text": m.caption, "date": iso(m.timestamp), "permalink": m.permalink, "media_id": m.id})
    for c in db.query(GeneratedCaption).order_by(GeneratedCaption.id.desc()).limit(300):
        if q and q.lower() not in c.text.lower():
            continue
        items.append({"source": "generated", "id": c.id, "text": c.text, "style": c.style, "date": iso(c.created_at),
                      "asset_id": c.asset_id, "flags": c.flags, "generator": c.generator})
    first_lines = [i["text"].split("\n")[0] for i in items if i["source"] == "published"]
    dupes = []
    for i in range(len(first_lines)):
        for j in range(i + 1, min(len(first_lines), i + 40)):
            if similarity(first_lines[i], first_lines[j]) > 0.8:
                dupes.append([first_lines[i], first_lines[j]])
    return {"items": items[:400], "similar_pairs": dupes[:30], "overused_words": icontent._overused(db)}


class CaptionReq(BaseModel):
    asset_id: int | None = None
    media_id: int | None = None


@router.post("/captions/generate")
def captions_generate(body: CaptionReq, db: Session = Depends(get_db)):
    a = db.get(LocalAsset, body.asset_id) if body.asset_id else None
    m = db.get(Media, body.media_id) if body.media_id else None
    if not a and not m:
        raise HTTPException(400, "asset_id or media_id required")
    from ..ai.router import AIUnavailable
    try:
        caps, _cost = icontent.generate_captions(db, a, m)
    except AIUnavailable as e:
        raise HTTPException(402, str(e))
    return [row(c, ["id", "style", "text", "generator", "flags"]) for c in caps]


@router.get("/dna")
def dna(db: Session = Depends(get_db)):
    return {"dna": settings.get(db, "intel.content_dna", {}), "fatigue": settings.get(db, "intel.fatigue", {}),
            "conversion": settings.get(db, "intel.conversion", {}), "posting_times": settings.get(db, "intel.posting_times", {})}


class TrialMarkIn(BaseModel):
    is_trial: bool | None = None  # None = undo the owner's mark (back to "possible trial" if it qualifies)


@router.post("/media/{media_id}/trial")
def mark_trial(media_id: int, body: TrialMarkIn, db: Session = Depends(get_db)):
    """Owner marks a reel as a Trial Reel (or not). Meta's API cannot tell apps which reels are trials."""
    m = db.get(Media, media_id)
    if not m or m.media_product_type != "REELS":
        raise HTTPException(404, "Reel not found")
    feats = dict(m.features or {})
    if feats.get("trial_source") == "published_by_app" and not body.is_trial:
        raise HTTPException(400, "This reel was published by the app as a Trial Reel")
    if body.is_trial is None:
        m.is_trial = False
        feats.pop("trial_source", None)
    else:
        m.is_trial = body.is_trial
        feats["trial_source"] = "owner" if body.is_trial else "owner_not_trial"
    m.features = feats
    return {"ok": True, "is_trial": m.is_trial}


@router.get("/trial-reels")
def trial_reels(db: Session = Depends(get_db)):
    items = [media_dict(db, m, full=True) for m in db.query(Media).filter(Media.is_trial.is_(True)).order_by(Media.timestamp.desc())]
    # Possible trials: reels not marked either way that are not shown in the profile feed (trial reels start out
    # shown to non-followers only). A hint for the owner to confirm, never assumed.
    cands = []
    for m in db.query(Media).filter(Media.media_product_type == "REELS", Media.is_trial.is_(False), Media.is_story.is_(False)) \
            .order_by(Media.timestamp.desc()).limit(300):
        if reel_kind(m) != "possible_trial":
            continue
        cands.append(media_dict(db, m))
        if len(cands) >= 30:
            break
    from ..ig.account import CAPS
    from ..models import Capability
    cap = db.get(Capability, "trial_reels")
    return {"items": items, "candidates": cands, "capability": cap.status if cap else "not_connected",
            "how_detected": "Meta's API does not say which reels are Trial Reels. A reel counts as a trial when this app published it "
                            "as one, or when you mark it. 'Possible trials' are reels not shown in your profile feed.",
            "allowed": bool(settings.get(db, "publishing.trial_reels_allowed")), "cap_label": CAPS["trial_reels"][0],
            "manual_workflow": ["Instagram app > new Reel > Advanced settings > Trial.",
                                "After it runs, AK Growth Studio imports its metrics automatically.",
                                "Promotion to followers is your decision - the app never shares a trial wider without your authorization."]}


# --------------------------------------------------------------------------- analytics
RANGES = {"today": 1, "yesterday": 2, "7d": 7, "14d": 14, "30d": 30, "90d": 90}


@router.get("/analytics")
def analytics(range: str = "30d", start: str | None = None, end: str | None = None, db: Session = Depends(get_db)):
    acct = active_account(db)
    now = utcnow()
    if range == "custom" and start and end:
        t0, t1 = datetime.fromisoformat(start), datetime.fromisoformat(end)
    elif range == "all":
        t0, t1 = datetime(2000, 1, 1), now
    else:
        days = RANGES.get(range, 30)
        t0, t1 = now - timedelta(days=days), now
        if range == "yesterday":
            t1 = now - timedelta(days=1)
    out = {"range": {"from": iso(t0), "to": iso(t1)}, "connected": bool(acct)}
    if not acct:
        return out
    fol = (db.query(MetricSnapshot).filter(MetricSnapshot.account_id == acct.id, MetricSnapshot.metric == "followers_count",
                                           MetricSnapshot.media_id.is_(None), MetricSnapshot.captured_at.between(t0, t1))
           .order_by(MetricSnapshot.captured_at).all())
    out["followers_series"] = [{"t": iso(s.captured_at), "v": s.value} for s in fol if s.available]
    out["followers"] = {"value": acct.followers_count, "source": "IG User followers_count field",
                        "definition": M.ACCOUNT_METRICS["followers_count"]["def"], "last_sync": iso(acct.last_sync_at)}
    if len(out["followers_series"]) >= 2:
        f0, f1 = out["followers_series"][0]["v"], out["followers_series"][-1]["v"]
        out["followers"]["change_in_range"] = (f1 - f0) if f0 is not None and f1 is not None else None
    daily = {}
    for metric, meta in M.ACCOUNT_METRICS.items():
        if metric == "followers_count":
            continue
        rows = (db.query(MetricSnapshot).filter(MetricSnapshot.account_id == acct.id, MetricSnapshot.media_id.is_(None),
                                                MetricSnapshot.metric == metric, MetricSnapshot.period == "day",
                                                MetricSnapshot.end_time.between(t0, t1))
                .order_by(MetricSnapshot.end_time).all())
        pts = [r for r in rows if r.available]
        # Meta can take up to 48 hours to count a day; until then the newest days come back as 0. Leave those out
        # (and say so) instead of drawing a fake drop to zero or adding zeros to a total.
        pending = 0
        while pts and not pts[-1].value and pts[-1].end_time and pts[-1].end_time >= now - timedelta(hours=48):
            pts.pop()
            pending += 1
        series = [{"t": iso(r.end_time), "v": r.value} for r in pts]
        # Instagram's own total for exactly this window (requested with since/until), when the range has one.
        win = M.RANGE_FOR_BUTTON.get(range)
        official = None
        if win and metric in M.RANGE_TOTAL_METRICS:
            official = (db.query(MetricSnapshot).filter(MetricSnapshot.account_id == acct.id, MetricSnapshot.media_id.is_(None),
                                                        MetricSnapshot.metric == metric,
                                                        MetricSnapshot.period == (f"range_{win}d" if isinstance(win, int) else f"range_{win}"))
                        .order_by(MetricSnapshot.captured_at.desc()).first())
        last = official.captured_at if official else (rows[-1].captured_at if rows else None)
        entry = {"label": meta["label"], "definition": meta["def"], "period": meta["period"], "series": series,
                 "available": bool(series) or bool(official and official.available), "source": "Instagram Graph API user insights",
                 "last_capture": iso(last)}
        if pending:
            entry["pending_days"] = pending
        if official and official.available:
            entry["total_in_range"] = official.value
            if win == 1:
                entry["partial"] = True
                entry["note"] = "Instagram total for the last 24 hours - still counting (Instagram can take up to 48 hours)"
            elif win == "yesterday":
                entry["note"] = "Instagram total for yesterday (Bahrain day; the newest day can take up to 48 hours to count)"
            elif win == 90:
                entry["note"] = "Sum of Instagram's own totals for three 30-day windows (exact for counts)"
            else:
                entry["note"] = f"Instagram total for the last {win} days (the newest day can take up to 48 hours to count)"
            parts = {}
            for b in official.breakdown or []:
                for r in (b or {}).get("results") or []:
                    key = "/".join(str(x) for x in r.get("dimension_values") or []) or "?"
                    parts[key] = r.get("value")
            if parts:
                entry["breakdown"] = parts
                entry["note"] += " · " + ", ".join(f"{k}: {v:,}" if isinstance(v, (int, float)) else f"{k}: N/A"
                                                   for k, v in parts.items())
        elif metric in M.RANGE_TOTAL_METRICS:
            entry["total_in_range"] = None
            last30 = (db.query(MetricSnapshot).filter(MetricSnapshot.account_id == acct.id, MetricSnapshot.media_id.is_(None),
                                                      MetricSnapshot.metric == metric, MetricSnapshot.period == "range_30d",
                                                      MetricSnapshot.available.is_(True))
                      .order_by(MetricSnapshot.captured_at.desc()).first())
            hint = f" · last 30 days: {last30.value:,.0f}" if last30 and isinstance(last30.value, (int, float)) else ""
            if win == 90 and metric not in M.ADDITIVE_TOTALS:
                entry["note"] = ("Unique people: Instagram counts them for up to 30 days only, and adding windows "
                                 "would count the same person twice" + hint)
            elif win:
                entry["note"] = "Not counted yet - it appears after the next account check (every 6 h)" + hint
            else:
                entry["note"] = "Instagram gives account totals for today, yesterday, 7, 14, 30 or 90 days" + hint
        elif series and not meta.get("unique"):
            entry["total_in_range"] = sum(p["v"] or 0 for p in series)
            if pending:
                entry["note"] = (f"Instagram hasn't counted the last {pending} day{'s' if pending > 1 else ''} yet "
                                 "(it can take up to 48 hours)")
        elif series:
            entry["total_in_range"] = None
            entry["note"] = "Unique metric - daily values are not summed (would double count people)."
        daily[metric] = entry
    out["daily"] = daily
    posts = db.query(Media).filter(Media.account_id == acct.id, Media.timestamp.between(t0, t1), Media.is_story.is_(False)) \
        .order_by(Media.timestamp.desc()).all()
    out["posts"] = [media_dict(db, m) for m in posts[:200]]
    vals = [p["views_index"]["value"] for p in out["posts"] if p["views_index"]["value"] is not None]
    out["posts_summary"] = {"count": len(posts), "measured": len(vals), "median_views_index": perf.robust(vals).get("median")}
    cats: dict[str, list[float]] = {}
    for p in out["posts"]:
        c = ((p.get("tags") or {}).get("category") or {}).get("value") or "untagged"
        if p["views_index"]["value"] is not None:
            cats.setdefault(c, []).append(p["views_index"]["value"])
    out["by_category"] = [{"category": c, "n": len(v), "median_views": perf.robust(v)["median"]} for c, v in cats.items()]
    return out


# --------------------------------------------------------------------------- calendar
class CalIn(BaseModel):
    title: str = Field(max_length=300)
    kind: str = Field(default="post", pattern=r"^(post|shoot|edit|deliverable|event)$")
    stage: str = Field(default="IDEA", pattern=r"^(IDEA|TO SHOOT|SHOT|EDITING|READY|SCHEDULED|PUBLISHED|ANALYZED)$")
    date: str | None = None
    window: str | None = Field(default=None, max_length=60)
    notes: str | None = Field(default=None, max_length=2000)
    asset_id: int | None = None
    approved: bool | None = None
    external_commitment: bool | None = None


@router.get("/calendar")
def calendar(frm: str | None = None, to: str | None = None, db: Session = Depends(get_db)):
    q = db.query(CalendarItem)
    if frm:
        q = q.filter(CalendarItem.date >= datetime.fromisoformat(frm))
    if to:
        q = q.filter(CalendarItem.date <= datetime.fromisoformat(to))
    return [row(c, ["id", "title", "kind", "stage", "date", "window", "approved", "external_commitment", "asset_id",
                    "media_id", "idea_id", "sponsor_id", "notes", "created_by", "plan_id"]) for c in q.order_by(CalendarItem.date)]


@router.post("/calendar")
def add_cal(body: CalIn, db: Session = Depends(get_db)):
    c = CalendarItem(title=body.title, kind=body.kind, stage=body.stage, window=body.window, notes=body.notes,
                     asset_id=body.asset_id, date=datetime.fromisoformat(body.date) if body.date else None,
                     approved=bool(body.approved), external_commitment=bool(body.external_commitment), created_by="owner")
    db.add(c)
    db.flush()
    return {"id": c.id}


@router.patch("/calendar/{item_id}")
def edit_cal(item_id: int, body: CalIn, db: Session = Depends(get_db)):
    c = db.get(CalendarItem, item_id)
    if not c:
        raise HTTPException(404)
    for f in ("title", "kind", "stage", "window", "notes", "asset_id"):
        setattr(c, f, getattr(body, f))
    if body.date:
        c.date = datetime.fromisoformat(body.date)
    if body.approved is not None:
        c.approved = body.approved
    if body.external_commitment is not None:
        c.external_commitment = body.external_commitment
    c.created_by = "owner" if c.created_by != "ai" or body.approved else c.created_by
    return {"ok": True}


@router.delete("/calendar/{item_id}")
def del_cal(item_id: int, db: Session = Depends(get_db)):
    c = db.get(CalendarItem, item_id)
    if c:
        db.delete(c)
    return {"ok": True}


class PlanIn(BaseModel):
    days: int = Field(default=7, ge=7, le=90)


@router.post("/plans/generate")
def plan_generate(body: PlanIn, db: Session = Depends(get_db)):
    from ..intel import plan
    return plan.generate_plan(db, body.days)


_ = or_
