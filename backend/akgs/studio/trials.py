"""One strong Reel, several openings, all as Trial Reels; the numbers choose (his idea, 22 Dec 2026).

  * prepare: a finished daily Reel plus up to four more edits of the same footage. Only the opening differs, the caption is the same,
    so a difference in views says something about the opening. Shown to him as one card.
  * start: only his Approve. The first one goes up alone and is checked: when Instagram does not report it as a trial, the others are cancelled.
  * follow: same age for all (24 h, at the latest 72 h), then a winner or "no clear difference". Sharing it with everyone is his tap in Instagram;
    Meta gives apps no way to do that."""
from __future__ import annotations

import copy
import hashlib
import json
from datetime import timedelta
from pathlib import Path

import numpy as np
from sqlalchemy.orm import Session

from .. import activity, settings
from ..ig import onelink
from ..media import probe as P
from ..models import LocalAsset, Media, PublishItem, utcnow
from . import album, daily, eye, logo, moments, qc, recut, rescue, score

SERIES, KIND = "trial", "trials"
MOST, LEAST = 5, 2
APART = timedelta(hours=1)
CLEAR, FAIR, ENOUGH = 1.3, 1.15, 300            # times the second one after 24 h / after 72 h; views the winner needs at least
K_STOP = "studio.trials.stopped"                 # why trials are off, when Instagram showed one to everyone
K_LINK = "studio.trials.link_ok"
KIND_AR = {"rev": "صوت المكينة", "flyby": "مرور السيارة", "launch": "الانطلاقة", "highlight": "أقوى لحظة", "possible_flames": "لمعة قوية", "visual": "لقطة مختلفة"}


def _versions(entry: dict) -> list[dict]:
    out, skip = [], []
    while len(out) < MOST:
        try:
            pl = rescue.plan(entry, skip=skip)
        except rescue.Refused:
            break
        out.append(pl)
        skip.append(pl["segments"][0]["in"])
    return out


def build(db: Session, side: dict, *, client=None) -> list[dict]:
    """The daily Reel itself and its other openings, as finished files that really look different from each other."""
    from ..crosspost import core as xp
    if side.get("album_id"):
        entry = score.score_entry(db, album.entry_of(side["album_id"]), m=None, ctx=None)
        eye.look(db, f"album:{side['album_id']}", entry)
        db.commit()
        if len(_versions(entry)) < LEAST:                        # no second opening: do not fetch gigabytes for nothing
            return [{"rid": side["id"], "at": side["sources"][0]["in"], "kind": side["sources"][0]["kind"]}]
        with album.original(db, side["album_id"]) as best:
            return _build(db, side, entry, best, best, "icloud_original")
    m = db.get(Media, side["media_id"])
    path, source, _ = xp.source_file(db, m, client=client)
    db.commit()
    entry, _now = moments.for_media(db, m, path=path, source=source)
    db.commit()
    entry = score.score_entry(db, copy.deepcopy(entry), m=m, ctx=None)
    eye.look(db, f"media:{m.id}", entry, path)
    with album.best_file(db, m, path) as (best, better):
        return _build(db, side, entry, path, best, better)


def _build(db: Session, side: dict, entry: dict, path: Path, best: Path, better: str) -> list[dict]:
    mid, src = side.get("media_id"), side["sources"][0]
    first = side["sources"][0]
    made, looks = [{"rid": side["id"], "at": first["in"], "kind": first["kind"]}], [rescue._opening(Path(side["file"]))]
    marked = not logo.on(best)
    for pl in _versions(entry):
        s0 = pl["segments"][0]
        if len(made) >= MOST or any(abs(s0["in"] - v["at"]) < rescue.HOOK_S for v in made):
            continue
        clips = [{**s, "key": src["key"], "media_id": mid, "asset_id": None, "path": str(best), "has_audio": True, "label": None,
                  "car_source": None, "caption": src.get("caption") or ""} for s in pl["segments"]]
        rid = hashlib.sha1(json.dumps([SERIES, side.get("album_id") or mid, side["width"], [(c["in"], c["out"]) for c in clips]]).encode()).hexdigest()[:16]
        out = recut.recuts_dir() / f"{rid}.mp4"
        recut.render(clips, out, width=side["width"], height=side["height"], mark=marked, crf=17 if better else 20)
        diff, checks = rescue.difference(out, path, pl)
        look = rescue._opening(out)
        same = any(float(np.abs(look[:n] - o[:n]).mean()) < rescue.OPENING_DIFF for o in looks if (n := min(len(look), len(o))))
        new = {**{k: side[k] for k in ("car", "media_id", "width", "height", "title", "caption", "description", "tags", "original", "target")},
               "id": rid, "series": SERIES, "album_id": side.get("album_id"), "footage": better or "instagram_copy", "created_at": utcnow().isoformat(timespec="microseconds"), "file": str(out), "duration": diff["duration_s"],
               "loop": pl["loop"], "difference": diff, "collaborators": [], "user_tags": [], "status": "draft",
               "sources": [{k: c[k] for k in ("key", "media_id", "asset_id", "in", "out", "peak", "kind", "score", "label", "car_source", "caption", "role")} for c in clips]}
        if not same:
            new["qc"] = qc.check(out, new, width=side["width"], height=side["height"], known_cars={}, limits=(rescue.MIN_S, rescue.MAX_S), extra=checks)
        if same or not new["qc"]["passed"]:
            out.unlink(missing_ok=True)
            continue
        new["status"] = "ready"
        recut.save(new)
        made.append({"rid": rid, "at": s0["in"], "kind": s0["kind"]})
        looks.append(look)
    return made


def _drop(versions: list[dict]) -> None:
    for v in versions[1:]:
        try:
            recut.discard(v["rid"])
        except ValueError:
            pass
    try:                                                          # the daily Reel goes back to his normal line
        s = recut.load(versions[0]["rid"])
        s.pop("trial", None)
        recut.save(s)
    except ValueError:
        pass


def open_tests(db: Session):
    from ..office.models import Proposal, ensure
    ensure(db)
    return [p for p in db.query(Proposal).filter(Proposal.kind == KIND, Proposal.status.in_(("new", "pending", "done"))).order_by(Proposal.id)
            if not (p.payload or {}).get("closed")]


def prepare(db: Session, *, client=None) -> dict:
    from ..office import research
    if settings.get(db, K_STOP):
        return {"prepared": 0, "waiting": settings.get(db, K_STOP)}
    if open_tests(db):
        return {"prepared": 0, "waiting": "one test at a time", "link": check_link(db)}
    for side in daily.waiting()[:4]:
        if side.get("trial_tried"):
            continue
        vs = build(db, side, client=client)
        if len(vs) < LEAST:
            recut.save({**side, "trial_tried": utcnow().isoformat(timespec="seconds")})
            continue
        p = research.propose(db, KIND, "editor", side["title"], side["caption"], key=f"trials:{side['id']}", payload={"versions": vs},
                             evidence={"instagram_views": (side.get("original") or {}).get("instagram_views")})
        if p is None:
            _drop(vs)
            continue
        recut.save({**recut.load(side["id"]), "trial": p.id, "trial_tried": utcnow().isoformat(timespec="seconds")})
        activity.log(db, "editor", f"Trial test ready: {side['title']}", "ok", result=f"{len(vs)} openings", evidence={"proposal": p.id, "versions": vs})
        return {"prepared": len(vs), "link": check_link(db)}
    return {"prepared": 0}


def choose(p, keep: list[str]) -> None:
    """Only the versions he left ticked go up."""
    vs = [v for v in p.payload["versions"] if v["rid"] in keep]
    if len(vs) < LEAST:
        raise ValueError("اختر نسختين على الأقل عشان نقارن")
    p.payload = {**p.payload, "versions": vs, "left_out": [v["rid"] for v in p.payload["versions"] if v["rid"] not in keep]}


def check_link(db: Session) -> str:
    """Does the public address work on this computer? The videos are shown to him either way; the upload waits for a working one."""
    if settings.get(db, K_LINK):
        return "ok"
    db.commit()
    try:
        onelink.selftest()
    except (onelink.NoLink, OSError) as e:
        return str(e)[:200]
    settings.set_(db, K_LINK, utcnow().isoformat(timespec="seconds"))
    return "ok"


def start(db: Session, p) -> str:
    """Carries out his Approve: these files, with exactly this caption, as Trial Reels."""
    from ..jobs.core import enqueue
    text, vs = p.body.strip(), copy.deepcopy(p.payload["versions"])
    if not text or len(text) > 2200:
        raise ValueError("الكابشن لازم يكون من 1 إلى 2200 حرف")
    files = [Path(recut.load(v["rid"])["file"]) for v in vs]
    if not all(f.is_file() for f in files):
        raise ValueError("ملف من الملفات مو موجود")
    settings.set_(db, "publishing.trial_reels_allowed", True)
    for i, (v, f) in enumerate(zip(vs, files)):
        a = db.query(LocalAsset).filter(LocalAsset.path == str(f)).first()
        if a is None:
            a = LocalAsset(path=str(f), filename=f.name, kind="video", ext=".mp4", size=f.stat().st_size, mtime=f.stat().st_mtime, status="edit",
                           probe=P.summarize_probe(P.ffprobe(f)))
            db.add(a)
            db.flush()
        when = utcnow() + i * APART
        it = PublishItem(asset_id=a.id, caption=text, mode="approved_queue", approved_by_owner=True, scheduled_for=when, trial=True, trial_graduation="MANUAL",
                         collaborators=[], user_tags=[])
        db.add(it)
        db.flush()
        v["item"] = it.id
        enqueue(db, "publish_execute", {}, priority=6, dedupe_key=f"publish_execute:trial:{it.id}", run_after=when, trigger="owner")
    p.payload = {**p.payload, "versions": vs}
    return f"{len(vs)} نسخ بتنزل تجريبي، وحدة كل ساعة. الأولى الحين"


def rejected(db: Session, p) -> None:
    _drop((p.payload or {}).get("versions") or [])
    p.payload = {**(p.payload or {}), "closed": True}


def name(v: dict, i: int) -> str:
    return f"نسخة {i + 1} ({KIND_AR.get(v.get('kind'), 'لقطة ثانية')})"


def follow(db: Session, *, client=None) -> dict:
    """Results of running tests. A view count that Instagram did not give stays unknown."""
    from ..ig import sync
    from ..intel import perf
    from ..office import memory
    out = {"running": 0, "decided": 0}
    for p in open_tests(db):
        vs = copy.deepcopy(p.payload["versions"])
        if p.status != "done" or not vs[0].get("item"):
            continue
        items = [db.get(PublishItem, v["item"]) for v in vs]
        for it in items:                                             # the app was closed in the middle of an upload
            if it.status in ("uploading", "processing") and it.scheduled_for < utcnow() - timedelta(hours=6):
                it.status, it.error = "failed", "the upload was interrupted"
        if any(it.status in ("pending", "uploading", "processing") for it in items):
            out["running"] += 1
            continue
        live = [(i, v, db.query(Media).filter(Media.ig_media_id == it.published_ig_media_id).first()) for i, (v, it) in enumerate(zip(vs, items)) if it.status == "published"]
        if len(live) < LEAST:
            bad = next((it.error for it in items if it.error), None)
            p.payload, p.result = {**p.payload, "closed": True}, f"ما كملت التجربة: {(bad or 'ما نزلت نسختين')[:200]}"
            if not live:
                _drop(vs)
            activity.notify(db, "trial_result", "التجربة ما كملت", p.result, level="warning", dedupe_key=f"trials:{p.id}")
            continue
        if any(m is None or not m.timestamp for _, _, m in live):
            out["running"] += 1                                      # not read from Instagram yet
            continue
        youngest = min((utcnow() - m.timestamp).total_seconds() / 3600 for *_, m in live)
        if youngest < 24.5:
            out["running"] += 1
            continue
        for _, v, m in live:
            if client is not None:
                sync.capture_media_metrics(db, m, client)
            v["views"], v["skip"] = perf.value_at_age(db, m.id, "views", 24), perf.latest(db, m.id, "reels_skip_rate")
            if youngest >= 72:
                v["views"] = perf.value_at_age(db, m.id, "views", 72) or v["views"]
            v["url"] = m.permalink
        known = sorted((x for x in live if x[1].get("views") is not None), key=lambda x: -x[1]["views"])
        p.payload = {**p.payload, "versions": vs}
        if len(known) < len(live) and youngest < 96:
            out["running"] += 1
            continue
        if len(known) < LEAST:
            p.payload, p.result = {**p.payload, "closed": True}, "إنستغرام ما عطانا أرقام كافية، ما أقدر أحكم"
            continue
        (i, best, m), second = known[0], known[1][1]
        ratio = best["views"] / max(1.0, second["views"])
        clear = best["views"] >= ENOUGH and ratio >= (FAIR if youngest >= 72 else CLEAR)
        if not clear and youngest < 72:
            out["running"] += 1
            continue
        nums = "، ".join(f"{name(v, j)}: {int(v['views']):,}" for j, v, _ in known)
        if clear:
            p.result = f"الأفضل {name(best, i)}. {nums}. إذا تبيها للكل: افتحها في إنستغرام واضغط Share to everyone"
            memory.remember(db, "content", f"تجربة تريل: الافتتاحية بـ{KIND_AR.get(best['kind'], 'لقطة ثانية')} جابت {ratio:.1f} مرة أكثر من الثانية بعدها", source="results",
                            key=f"trials:{p.id}", evidence={"proposal": p.id, "versions": vs})
        else:
            p.result = f"ما في فرق واضح. {nums}"
        p.payload = {**p.payload, "closed": True, "winner": i if clear else None}
        activity.notify(db, "trial_result", "نتيجة التجربة", p.result, level="action" if clear else "info", dedupe_key=f"trials:{p.id}")
        out["decided"] += 1
    db.commit()
    return out


def seen_by_everyone(db: Session, it: PublishItem) -> None:
    """Instagram did not confirm the trial: nothing more goes up this way until someone looked."""
    why = "إنستغرام ما أكد إن الريل نزل كتجريبي. وقفت الباقي لين نتأكد"
    settings.set_(db, "publishing.trial_reels_allowed", False)
    settings.set_(db, K_STOP, why)
    for o in db.query(PublishItem).filter(PublishItem.trial.is_(True), PublishItem.status == "pending"):
        o.status, o.error = "cancelled", why
    activity.notify(db, "trial_stopped", "وقفت التجارب", why, level="warning", dedupe_key=f"trial_stopped:{it.id}")
