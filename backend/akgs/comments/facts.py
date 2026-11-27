"""Verified fact lookup used by replies, captions and QC.

Keys in MEDIA_SPECIFIC are only true *for a particular video/photo* (e.g. which camera filmed
it). They are never taken from global defaults - a global "camera" fact is a default for
caption suggestions only after the owner confirms it applies.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import Fact, Media

MEDIA_SPECIFIC = {"camera", "mount", "location", "car", "race", "event", "lens", "edit_software", "driver", "owner_of_car"}


def facts_for_media(db: Session, media: Media | None) -> dict[str, str]:
    out: dict[str, str] = {}
    q = db.query(Fact).filter(Fact.verified.is_(True))
    for f in q.filter(Fact.scope == "global").all():
        if f.key not in MEDIA_SPECIFIC:
            out.setdefault(f.key, f.value)
    if media:
        for f in q.filter(Fact.media_id == media.id).all():
            out[f.key] = f.value
        if media.local_asset_id:
            for f in q.filter(Fact.asset_id == media.local_asset_id).all():
                out.setdefault(f.key, f.value)
        for k, v in (media.tags or {}).items():
            if isinstance(v, dict) and v.get("verified") and v.get("value"):
                out.setdefault(k, str(v["value"]))
    return out


def facts_for_asset(db: Session, asset_id: int) -> dict[str, str]:
    out: dict[str, str] = {}
    for f in db.query(Fact).filter(Fact.verified.is_(True), Fact.asset_id == asset_id).all():
        out[f.key] = f.value
    return out
