"""YouTube's line: finished, different edits go up one by one at the next free time (crosspost.core pacing: hours, gap,
videos per 24 h). An edit is in line when the owner approved it (POST /api/studio/recuts/{id}/approve) or, while his switch
studio.auto_publish_recuts is on (his standing approval for YouTube), as soon as it passed every check.
Instagram is separate: studio/daily.py, one press per video."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from .. import activity, settings
from ..models import Job, Media, utcnow
from . import daily, dupes, recut

WAITING_MAX = 8              # finished edits waiting for him; more would only pile up
MAX_TRIES = 3
NEAR_S = 6.0                 # a moment this close to one already used counts as the same moment


def waiting() -> list[dict]:
    return [s for s in recut.all_recuts() if s.get("status") == "ready" and not s.get("approved_at") and s.get("target") != "instagram"]


def approved() -> list[dict]:
    """In line, oldest approval first."""
    return sorted((s for s in recut.all_recuts() if s.get("approved_at") and s.get("status") in ("ready", "uploading")
                   and s.get("target") != "instagram"),
                  key=lambda s: s["approved_at"])


def line_up(db: Session) -> list[dict]:
    first = approved()
    ids = {s["id"] for s in first}
    return first + [s for s in recut.auto_due(db) if s["id"] not in ids and int(s.get("tries") or 0) < MAX_TRIES]


def room() -> int:
    return max(0, WAITING_MAX - len(waiting()))


# --------------------------------------------------------------------------- never the same thing twice
def fresh(db: Session) -> list[dict]:
    """The moments library without moments any earlier edit used (also the ones he threw away), and with only one Reel
    (the most watched) of every group that shows the same take."""
    lib = recut.library(db)
    rows = db.query(Media).filter(Media.media_type == "VIDEO", Media.is_story.is_(False)).all()
    group = dupes.clusters(rows)
    views = {c["media_id"]: c.get("views") or 0 for c in lib if c["media_id"]}
    rep: dict[int, int] = {}
    for mid in sorted(views, key=lambda i: (-views[i], i)):
        rep.setdefault(group.get(mid, mid), mid)
    used: dict[int, list[tuple[float, float]]] = {}
    for s in recut.all_recuts():
        for x in s.get("sources") or []:
            if x.get("media_id"):
                used.setdefault(group.get(x["media_id"], x["media_id"]), []).append((x["media_id"], x["in"], x["out"]))
    out = []
    for c in lib:
        mid = c["media_id"]
        if mid:
            g = group.get(mid, mid)
            if rep.get(g) != mid:
                continue
            # another Reel of the group was used: its times do not fit this one, so the whole take counts as used
            if any(u != mid or a - NEAR_S < c["peak"] < b + NEAR_S for u, a, b in used.get(g, [])):
                continue
        out.append(c)
    return out


def new_title(title: str) -> str:
    taken = {s.get("title") for s in recut.all_recuts()}
    if title not in taken:
        return title
    n = 2
    while f"{title[:88]} · Part {n}" in taken:
        n += 1
    return f"{title[:88]} · Part {n}"


def make_batch(db: Session, k: int) -> dict:
    """Up to k new Shorts from several Reels; series in turn, then one car at a time."""
    made, skipped = [], {}
    cands = fresh(db)
    cars: dict[str, set] = {}
    for c in cands:
        if c.get("car"):
            cars.setdefault(c["car"], set()).add(c["key"])
    jobs = [("engine_sound", None), ("launches", None), ("flames", None)]
    jobs += [("car", c) for c in sorted(cars, key=lambda c: -len(cars[c])) if len(cars[c]) >= 3]
    last = [s.get("series") for s in recut.all_recuts() if s.get("series") in recut.SERIES][:2]
    jobs.sort(key=lambda j: j[0] in last)                   # not the same kind again right after the last ones
    for series, car in jobs:
        if len(made) >= k:
            break
        side = recut.make(db, series, car, cands=cands)
        if "id" in side and not side.get("existing"):
            made.append(side)
            cands = fresh(db)
        else:
            skipped[car or series] = side.get("skipped") or "already made"
        db.commit()
    return {"made": len(made), "skipped": skipped}


# --------------------------------------------------------------------------- approve -> goes out by itself
def approve(db: Session, rid: str) -> dict:
    side = recut.load(rid)
    if side.get("status") == "published" or side.get("approved_at"):
        return side
    from .plate import busy
    if busy(side):
        raise ValueError("the number plate is still being hidden")
    if side.get("status") != "ready":
        raise ValueError("only an edit that passed every check can be approved")
    side.update(approved_at=utcnow().isoformat(timespec="microseconds"), tries=0, error=None)
    from ..office import memory
    memory.decide(db, "video", rid, "approved", features=memory.features_of(side))
    activity.log(db, "editor", f"Owner approved: {side['title']}", "ok", evidence={"recut": rid})
    return recut.save(side)


def unapprove(db: Session, rid: str) -> dict:
    side = recut.load(rid)
    if side.get("status") != "ready":
        raise ValueError("this edit is already going up" if side.get("status") == "uploading" else f"this edit is {side.get('status')}")
    side.pop("approved_at", None)
    return recut.save(side)


def tick(db: Session, now: datetime | None = None) -> dict:
    """studio_queue job: hand the next approved edit to studio_publish when there is room on the channel."""
    from ..crosspost import core as xp
    from ..crosspost import youtube
    line = line_up(db)
    if not line:
        return {"line": 0}
    if not settings.get(db, "autopilot.enabled"):
        return {"line": len(line), "waiting": "AUTOPILOT is OFF (emergency stop)"}
    if not youtube.connected(db):
        return {"line": len(line), "waiting": "YouTube is not connected"}
    if db.query(Job.id).filter(Job.kind == "studio_publish", Job.status.in_(("queued", "running", "retry"))).count():
        return {"line": len(line), "waiting": "one is going up now"}
    if not xp.upload_room(db, now or utcnow()):
        return {"line": len(line), "waiting": "the next free time on the channel"}
    for side in line:
        if int(side.get("tries") or 0) >= MAX_TRIES:
            side.pop("approved_at", None)                   # back to him, with the reason
            recut.save(side)
            activity.notify(db, "studio_failed", "An approved edit could not go up", side.get("error") or "tried three times",
                            level="warning", dedupe_key=f"studio_failed:{side['id']}")
            continue
        if side.get("status") == "ready":
            side["tries"] = int(side.get("tries") or 0) + 1
            recut.save(side)
        recut.request_publish(db, side["id"], owner=bool(side.get("approved_at"))) if side["status"] == "ready" else None
        return {"line": len(line), "sent": side["id"]}
    return {"line": 0}


def times(db: Session, n: int, now: datetime | None = None) -> list[str]:
    """When the next n approved edits can go up (UTC), from the same rules upload_room uses. A forecast: his own new
    Reels go first and move it."""
    from ..crosspost import core as xp
    t = now or utcnow()
    ups = xp.recent_uploads(db, t)
    out = []
    for _ in range(n):
        for _step in range(6 * 24 * 14):
            hour = (t + timedelta(hours=3)).hour
            day = [u for u in ups if t - timedelta(hours=24) < u <= t]
            if (len(day) < xp.YT_DAY_OLD and xp.YT_HOURS_BH[0] <= hour < xp.YT_HOURS_BH[1]
                    and (not day or t - max(day) >= timedelta(minutes=xp.YT_GAP_MIN))):
                break
            t += timedelta(minutes=10)
        ups.append(t)
        out.append(t.isoformat(timespec="minutes"))
    return out


def desk(db: Session) -> dict:
    """Everything the approvals page shows, in one answer."""
    from ..crosspost import core as xp
    from . import service
    now = utcnow()
    daily.refresh(db)
    st = service.status(db)
    auto = bool(settings.get(db, recut.K_AUTO))
    line = line_up(db)
    if auto:                                      # also what today's number leaves for tomorrow
        ids = {s["id"] for s in line}
        line += [s for s in waiting() if s["id"] not in ids and int(s.get("tries") or 0) < MAX_TRIES]
    when = times(db, len(line) or 1, now)
    rows = db.query(Media).filter(Media.media_type == "VIDEO", Media.is_story.is_(False)).all()
    group = dupes.clusters(rows)
    size: dict[int, int] = {}
    for r in group.values():
        size[r] = size.get(r, 0) + 1
    # new Reels of the last week that need his word before YouTube (Instagram music) or could not go up
    held = sum(1 for m in rows if m.timestamp and m.timestamp > now - timedelta(days=7) and not xp.deleted(m)
               and xp.get_ps(m, "youtube").get("status") in ("held", "failed"))
    out = [s for s in recut.all_recuts() if s.get("status") == "published"]
    out.sort(key=lambda s: s.get("published_at") or "", reverse=True)
    ig_line = sorted((s for s in daily.sides("ready") if s.get("approved_at")), key=lambda s: s["goes_up_at"])
    ig = daily.waiting()
    first = now if ig and daily.missed(db, ig[0]) else daily.next_slot(db, now)
    return {"daily": ig, "daily_line": ig_line, "daily_next": first.isoformat(timespec="minutes"),
            "waiting": [] if auto else waiting(), "auto": auto, "line": [{**s, "goes_up_at": when[i]} for i, s in enumerate(line)], "published": out[:12],
            "next_free": when[0], "uploads_24h": len(xp.recent_uploads(db, now)), "uploads_max": xp.YT_DAY_OLD,
            "analyzed": st["analyzed"], "total": st["total"], "working": st["queue"],
            "youtube_needs_you": held, "same_footage": sum(n - 1 for n in size.values() if n > 1),
            "autopilot": bool(settings.get(db, "autopilot.enabled")), "waiting_max": WAITING_MAX}
