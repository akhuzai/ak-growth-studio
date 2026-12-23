"""Batch analysis (most-viewed Reels first, cached ones skipped) and the status block for the UI."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy.orm import Session

from ..models import Job, LocalAsset, Media, utcnow
from . import album, dupes, eye, moments, recut, score

RETRY_AFTER_H = 24


def _todo(db: Session) -> list[Media]:
    from ..crosspost import core as xp
    rows = db.query(Media).filter(Media.media_type == "VIDEO", Media.is_story.is_(False)).all()
    out = []
    for m in rows:
        if not xp.is_reel(m) or xp.deleted(m):
            continue
        f = m.features or {}
        e = f.get("moments")
        if e and e.get("version") == moments.VERSION:
            continue
        err = f.get("moments_error") or {}
        if err.get("at") and err["at"] > (utcnow() - timedelta(hours=RETRY_AFTER_H)).isoformat():
            continue
        out.append(m)
    out.sort(key=lambda m: -(score.views(db, m) or 0))
    return out


def analyze_batch(db: Session, limit: int = 3, *, client=None, fps: float = 6.0, width: int = 320) -> dict:
    from ..crosspost import core as xp
    done, cached, failed = [], 0, []
    dupes.index_missing(db)
    rows = dupes._library(db)
    for m in _todo(db)[:limit]:
        try:
            path, source, _ = xp.source_file(db, m, client=client)
            db.commit()   # a fresh download wrote to the row: release the write lock before the FFmpeg work
            _e, now = moments.for_media(db, m, path=path, source=source, fps=fps, width=width)
            dupes.index(db, m, rows)
            done.append(m.id) if now else None
            cached += 0 if now else 1
        except Exception as e:  # noqa: BLE001 - one Reel without a file must not stop the batch
            f = dict(m.features or {})
            f["moments_error"] = {"at": utcnow().isoformat(timespec="seconds"), "error": str(e)[:200]}
            m.features = f
            failed.append({"media_id": m.id, "error": str(e)[:120]})
        db.commit()   # never hold the write lock across the next file's FFmpeg work
    for a in db.query(LocalAsset).filter(LocalAsset.kind == "video", LocalAsset.status == "analyzed").limit(200).all():
        if len(done) >= limit:
            break
        if (a.analysis or {}).get("studio_moments", {}).get("version") == moments.VERSION:
            continue
        try:
            moments.for_asset(db, a, fps=fps, width=width)
            done.append(f"asset:{a.id}")
        except Exception as e:  # noqa: BLE001
            failed.append({"asset_id": a.id, "error": str(e)[:120]})
        db.commit()
    return {"analysed": len(done), "cached": cached, "failed": failed, "left": max(0, len(_todo(db)))}


def status(db: Session) -> dict:
    from ..crosspost import core as xp
    from .. import settings
    reels = [m for m in db.query(Media).filter(Media.media_type == "VIDEO", Media.is_story.is_(False)).all()
             if xp.is_reel(m) and not xp.deleted(m)]
    analysed = sum(1 for m in reels if ((m.features or {}).get("moments") or {}).get("version") == moments.VERSION)
    q = db.query(Job).filter(Job.kind.in_(("studio_analyze", "studio_recut", "studio_rescue", "studio_publish")),
                             Job.status.in_(("queued", "running"))).all()
    rc = recut.all_recuts()
    counts: dict[str, int] = {}
    for s in rc:
        counts[s.get("status", "draft")] = counts.get(s.get("status", "draft"), 0) + 1
    w = settings.get(db, score.K_WEIGHTS) or {}
    return {"analyzed": analysed, "total": len(reels),
            "failed": sum(1 for m in reels if (m.features or {}).get("moments_error") and
                          ((m.features or {}).get("moments") or {}).get("version") != moments.VERSION),
            "queue": [{"id": j.id, "kind": j.kind, "status": j.status} for j in q],
            "album": album.status(db), "eye": {k: v for k, v in eye.state(db).items() if k not in ("answers", "measured")}, "recuts": counts, "auto_publish": bool(settings.get(db, recut.K_AUTO)),
            "recuts_per_day": int(settings.get(db, recut.K_PER_DAY) or 0), "published_today": recut.published_today(),
            "weights": w.get("weights") or score.DEFAULT_WEIGHTS, "weights_n": w.get("n"), "series": list(recut.SERIES)}
