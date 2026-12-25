"""Photo posts: his own photographs, chosen and edited, waiting on their own page for his approval.

A post arrives as a folder in Movies/AK Studio/Photos with a post.json: {"title", "caption", "place", "photos": [file names], "rev"}.
Its pictures are copied into the app's data on first sight, so what goes up is exactly what he looked at and approved, and his folders are only read.
Nothing is uploaded before he presses Approve on that post; then it is an ordinary approved PublishItem (ig/publish.py sends it)."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from .. import activity
from ..config import get_config
from ..models import LocalAsset, Media, PublishItem, utcnow

BAHRAIN = timedelta(hours=3)
HOUR = 19
MAX = 10                                         # pictures in one post through Meta's API
MAX_BYTES = 8_000_000                            # Meta: a JPEG of at most 8 MB
ID = re.compile(r"[0-9a-f]{12}")
STUCK = timedelta(hours=1)
_lock = threading.RLock()


def inbox() -> Path:
    home = Path.home()
    return next((home / n for n in ("Movies", "Videos") if (home / n).is_dir()), home) / "AK Studio" / "Photos"


def store() -> Path:
    d = get_config().data_dir / "photo_posts"
    d.mkdir(parents=True, exist_ok=True)
    return d


def load(pid: str) -> dict:
    f = store() / pid / "state.json"
    if not ID.fullmatch(pid) or not f.is_file():
        raise ValueError("this post does not exist")
    return json.loads(f.read_text(encoding="utf-8"))


def save(p: dict) -> dict:
    p["updated_at"] = utcnow().isoformat(timespec="seconds")
    f = store() / p["id"] / "state.json"
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, f)
    return p


def picture(pid: str, n: int, small: bool = False) -> Path:
    p = load(pid)
    if not 0 <= n < len(p["files"]):
        raise ValueError("this picture does not exist")
    return store() / pid / (("s_" if small else "") + p["files"][n])


def _take(folder: Path, spec: dict, pid: str, rev: int) -> dict:
    """Check and copy the pictures of one post."""
    from PIL import Image
    names = spec.get("photos")
    if not isinstance(names, list) or not 1 <= len(names) <= MAX or not all(isinstance(n, str) and n == Path(n).name for n in names):
        raise ValueError(f"post.json needs 1 to {MAX} file names")
    d = store() / pid
    d.mkdir(exist_ok=True)
    files, sizes = [], []
    for i, n in enumerate(names):
        src = folder / n
        if src.is_symlink() or not src.is_file() or src.stat().st_size > MAX_BYTES:
            raise ValueError(f"{n}: not a file, or larger than 8 MB")
        with Image.open(src) as im:
            if im.format != "JPEG" or im.width < 320 or not 0.79 <= im.width / im.height <= 1.92:
                raise ValueError(f"{n}: Instagram takes JPEG between 4:5 and 1.91:1")
            sizes.append([im.width, im.height])
            name = f"r{rev}_{i:02d}.jpg"
            shutil.copyfile(src, d / name)
            im.thumbnail((480, 600))
            im.convert("RGB").save(d / f"s_{name}", quality=85)
        files.append(name)
    return {"id": pid, "folder": folder.name, "rev": rev, "title": str(spec.get("title") or folder.name)[:120], "caption": str(spec.get("caption") or "")[:2200],
            "place": str(spec.get("place") or "")[:80] or None, "files": files, "sizes": sizes, "order": list(range(len(files))), "status": "waiting",
            "created_at": utcnow().isoformat(timespec="seconds"), "note": None, "error": None, "goes_up_at": None, "publish_item_id": None, "url": None}


def scan() -> list[str]:
    """New posts in his folder, and newer versions of posts that wait or were sent back. An approved or published post never changes."""
    said, root = [], inbox()
    if not root.is_dir():
        return said
    with _lock:
        for f in sorted(root.glob("*/post.json")):
            pid = hashlib.sha256(f.parent.name.encode()).hexdigest()[:12]
            try:
                spec = json.loads(f.read_text(encoding="utf-8"))
                rev = int(spec.get("rev") or 1)
                try:
                    old = load(pid)
                except ValueError:
                    old = None
                if old and (old["rev"] >= rev or old["status"] not in ("waiting", "rejected")):
                    continue
                save(_take(f.parent, spec, pid, rev))
            except (OSError, ValueError, TypeError, AttributeError) as e:
                said.append(f"{f.parent.name}: {e}"[:300])
    return said


def posts() -> list[dict]:
    out = []
    for f in store().glob("*/state.json"):
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda p: p["created_at"], reverse=True)


def free_day(db: Session, now: datetime | None = None) -> datetime:
    """The next day at 19:00 in Bahrain on which nothing else goes up, in UTC."""
    now = now or utcnow()
    busy = {(i.scheduled_for + BAHRAIN).date() for i in db.query(PublishItem).filter(PublishItem.status.in_(("pending", "uploading", "processing"))) if i.scheduled_for}
    busy |= {(m.timestamp + BAHRAIN).date() for m in db.query(Media).filter(Media.timestamp > now - timedelta(days=2)) if m.media_product_type != "STORY"}
    d = (now + BAHRAIN).replace(hour=HOUR, minute=0, second=0, microsecond=0)
    while d <= now + BAHRAIN + timedelta(minutes=5) or d.date() in busy:
        d += timedelta(days=1)
    return d - BAHRAIN


def approve(db: Session, pid: str, *, caption: str, order: list[int], at: datetime | None = None) -> dict:
    """His approval of exactly these pictures in this order with exactly this text. `at` is UTC."""
    from ..jobs.core import enqueue
    with _lock:
        p = load(pid)
        if p["status"] != "waiting":
            raise ValueError("this post is not waiting for approval")
        text = caption.strip()
        if not text or len(text) > 2200:
            raise ValueError("the caption must have 1 to 2,200 characters")
        if len(re.findall(r"#[\w\u0600-\u06FF]+", text)) > 30:
            raise ValueError("Instagram allows up to 30 hashtags")
        if not order or len(set(order)) != len(order) or any(not 0 <= n < len(p["files"]) for n in order):
            raise ValueError("choose at least one picture")
        if at is not None and not utcnow() - timedelta(minutes=5) <= at <= utcnow() + timedelta(days=60):
            raise ValueError("choose a time from now up to 60 days ahead")
        when = at or free_day(db)
        first = picture(pid, order[0])
        a = db.query(LocalAsset).filter(LocalAsset.path == str(first)).first()
        if a is None:
            st = first.stat()
            a = LocalAsset(path=str(first), filename=f"{p['title']}.jpg", kind="photo", ext=".jpg", size=st.st_size, mtime=st.st_mtime, status="edit")   # never analysed as footage
            db.add(a)
            db.flush()
        item = PublishItem(asset_id=a.id, caption=text, mode="approved_queue", approved_by_owner=True, scheduled_for=when, collaborators=[], user_tags=[])
        db.add(item)
        db.flush()
        enqueue(db, "publish_execute", {}, priority=6, dedupe_key=f"publish_execute:photos:{item.id}", run_after=when, trigger="owner")
        db.commit()
        p.update(status="approved", caption=text, order=order, goes_up_at=when.isoformat(timespec="minutes"), publish_item_id=item.id, error=None, note=None)
        activity.log(db, "publishing_strategist", f"Owner approved a photo post: {p['title']}", "ok", evidence={"post": pid, "publish_item": item.id, "pictures": len(order)})
        return save(p)


def take_back(db: Session, pid: str) -> dict:
    with _lock:
        p = load(pid)
        item = db.get(PublishItem, p.get("publish_item_id") or 0)
        if p["status"] != "approved" or item is None or item.status != "pending":
            raise ValueError("this post is already going up")
        item.status = "cancelled"
        db.commit()
        p.update(status="waiting", goes_up_at=None, publish_item_id=None)
        return save(p)


def reject(db: Session, pid: str, note: str | None) -> dict:
    with _lock:
        p = load(pid)
        if p["status"] != "waiting":
            raise ValueError("this post is not waiting for approval")
        p.update(status="rejected", note=(note or "").strip()[:500] or None)
        activity.log(db, "publishing_strategist", f"Owner sent a photo post back: {p['title']}", "ok", evidence={"post": pid, "note": p["note"]})
        return save(p)


def chosen(item: PublishItem) -> list[Path]:
    """The pictures he approved with this item, in his order. Nothing when the approval was taken back."""
    p = next((x for x in posts() if x.get("publish_item_id") == item.id and x["status"] == "approved"), None)
    return [store() / p["id"] / p["files"][n] for n in p["order"]] if p else []


def refresh(db: Session) -> None:
    """Bring the page in line with what the upload really did."""
    with _lock:
        for p in posts():
            if p["status"] == "published" and not p.get("url"):
                m = db.query(Media).filter(Media.ig_media_id == p.get("ig_media_id")).first()
                if m and m.permalink:
                    save({**p, "url": m.permalink})
                continue
            item = db.get(PublishItem, p.get("publish_item_id") or 0) if p["status"] == "approved" else None
            if item is None:
                continue
            if item.status == "published":
                p.update(status="published", published_at=utcnow().isoformat(timespec="seconds"), ig_media_id=item.published_ig_media_id, error=None)
                save(p)
                if p.get("place"):
                    activity.notify(db, "photo_place", "نزل بوست الصور، باقي اللوكيشن من الإنستغرام", f"{p['title']}: {p['place']}", dedupe_key=f"photo_place:{p['id']}")
            elif item.status in ("failed", "cancelled"):
                p.update(status="waiting", goes_up_at=None, publish_item_id=None, error=item.error)
                save(p)
            elif item.status in ("uploading", "processing") and item.scheduled_for and utcnow() - item.scheduled_for > STUCK:
                p["error"] = "the upload was interrupted: look at Instagram before approving it again"
                save(p)
