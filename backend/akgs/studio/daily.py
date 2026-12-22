"""One Reel a day for his Instagram, ready with everything: a new edit of his own footage exactly like his posts (no text,
no effects, original sound), a caption in his format, his usual tags, and Collab invites for the people who are on that car.
Nothing is uploaded and nobody is invited before he presses Approve on that one video (POST /api/studio/daily/{id}/approve).

Where names come from (never guessed):
  collaborators  the Collab partners Instagram lists on his earlier posts: the two he puts on nearly every Reel, then the
                 people of this very Reel / car, then his other regulars. The publishing API takes three; the regulars that
                 do not fit are tagged in the video instead
  tags           his two fixed credits, people he credited in that Reel's caption, what he added himself for this brand
                 the last time, and the maker / its Bahrain dealer - only after Instagram confirmed the account's name
  caption        his format; the car only from his own hashtags/caption or a verified fact"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from .. import activity, settings
from ..media import probe as P
from ..models import LocalAsset, Media, PublishItem, utcnow
from . import dupes, moments, qc, recut, rescue, score

SERIES = "daily"
MAX_PARTNERS = 3               # resumable upload: "up to 3 Instagram usernames" (Meta docs, 2026-12)
MIN_POSTS = 8                  # a posting window measured on 2-3 posts is chance, not a rule
KEEP = 7                       # a week ahead
PER_RUN = 4
OLD_DAYS = 90                  # footage his followers saw at least this long ago
K_HOUR = "studio.daily_hour"   # Bahrain hour
K_KNOWN = "studio.known_accounts"
K_LEARNED = "studio.learned_tags"
BAHRAIN = timedelta(hours=3)
FIXED = ("insta360", "theghostmount")
HANDLE = re.compile(r"(?<![\w.])@([A-Za-z0-9_.]{2,30})")
# brand -> (accounts of the maker, possible accounts of the Bahrain dealer). Each is looked up before it is ever used:
# the name or bio must carry the brand, and for a dealer also Bahrain.
ACCOUNTS = {
    "porsche": (("porsche",), ("porschebahrain", "porschecentrebahrain", "porsche_bahrain")),
    "ferrari": (("ferrari",), ("ferraribahrain", "ferrari_bahrain", "euromotorsbahrain")),
    "nissan": (("nissan",), ("nissaninbahrain",)),
    "toyota": (("toyotagazooracing", "toyota"), ("toyotabahrain", "toyota_bahrain")),
    "bmw": (("bmwm", "bmw"), ("bmwbahrain", "bmw_bahrain")),
    "audi": (("audisport", "audi"), ("audibahrain", "audi_bahrain")),
    "lamborghini": (("lamborghini",), ("lamborghinimanama", "lamborghinibahrain")),
    "mclaren": (("mclarenauto",), ("mclarenbahrain", "mclarenmanama")),
    "mercedes": (("mercedesamg",), ("mercedesbenzbahrain", "mercedesbahrain")),
    "chevrolet": (("chevrolet", "corvette"), ("chevroletbahrain",)),
    "ford": (("ford", "fordperformance"), ("fordbahrain",)),
    "honda": (("honda",), ("hondabahrain", "honda_bahrain")),
    "lotus": (("lotuscars",), ("lotusbahrain",)),
    "mitsubishi": (("mitsubishimotors",), ("mitsubishibahrain",)),
    "dodge": (("dodgeofficial",), ()),
    "lexus": (("lexus",), ("lexusbahrain",)),
}
# models he writes without the brand
BRAND_OF = (("porsche", r"911|gt[234]\b|carrera|cayman|taycan"), ("ferrari", r"488|458|296|f8|sf90|812|pista|laferrari"),
            ("nissan", r"gt-?r|r3[2-5]|skyline|godzilla"), ("toyota", r"supra|mk[45]"), ("honda", r"s2000|nsx"),
            ("audi", r"\br8|rs[3-7]"), ("bmw", r"\bm[2-8]\b"), ("mclaren", r"\d{3}s|senna|artura"),
            ("lamborghini", r"huracan|aventador|revuelto|urus|svj"), ("chevrolet", r"corvette|camaro|c[678]\b"),
            ("lotus", r"emira|evora|exige"), ("mitsubishi", r"\bevo"), ("mercedes", r"amg|[ceg]63"), ("ford", r"mustang"))
LINES = {
    "car": ("Never get tired of the {c} 🔥", "More {c} content please 😍", "{c} kind of day ❤️", "The {c} is awake 😮‍💨",
            "One more with the {c} 🔥", "This {c} 🖤", "The {c} never disappoints 🔥", "{c} 🔥", "Had to bring the {c} back 😍",
            "The {c} from this angle 😮‍💨"),
    "sound": ("Volume up for this one 🔊", "That sound 😮‍💨", "Turn it up 🔊", "Sound on, trust me 🔊", "Pure sound 🔥"),
    "launch": ("Gone 🚀", "Blink and it's gone 💨", "Hold on tight 😮‍💨", "Full send 🚀"),
    "flames": ("Wait for the flames 🔥", "Flames for days 🔥", "It spits fire 🔥"),
    "any": ("Wait for it 🔥", "Never gets old 🖤", "One more time 🔥", "Night well spent 🖤", "Can't stop watching this 😮‍💨"),
}


class NoPeople(Exception):
    """Instagram does not list Collab partners for this connection."""


# --------------------------------------------------------------------------- people
def read_partners(db: Session, client, limit: int = 120, only: list[Media] | None = None) -> int:
    """Who is on his posts as a Collab partner, from Instagram's own list (one small read per Reel, once)."""
    rows = only or (db.query(Media).filter(Media.media_type == "VIDEO", Media.is_story.is_(False),
                                   Media.timestamp < utcnow() - timedelta(days=1)).order_by(Media.timestamp.desc()).all())
    n = bad = 0
    for m in rows:
        f = m.features or {}
        if n >= limit:
            break
        if f.get("collaborators") is not None or f.get("collaborators_unreadable") or f.get("deleted_on_instagram"):
            continue
        try:
            got = client.get(f"{m.ig_media_id}/collaborators").get("data") or []
        except Exception as e:  # noqa: BLE001 - this information is an extra; the edit is made without it
            bad += 1
            if getattr(e, "kind", "") in ("permission", "token", "throttled", "network", "transient") or (bad >= 5 and bad > n):
                db.commit()
                raise NoPeople(str(e)[:200]) from e
            m.features = {**f, "collaborators_unreadable": True}
            got = None
        n += 1
        if got is not None:
            m.features = {**(m.features or {}), "collaborators": [
                {"username": c["username"], "status": str(c.get("invite_status") or "").lower()} for c in got if c.get("username")]}
        if n % 20 == 0:
            db.commit()
    db.commit()
    return n


def _accepted(m: Media) -> list[str]:
    # Instagram's own documentation spells it "Accpeted": anything but pending / declined counts
    return [c["username"] for c in (m.features or {}).get("collaborators") or [] if c["status"] not in ("pending", "declined")]


def brand_of(car: str | None) -> str | None:
    s = (car or "").lower()
    return next((b for b in ACCOUNTS if b in s), None) or next((b for b, pat in BRAND_OF if s and re.search(pat, s)), None)


def regulars(rows: list[Media]) -> list[str]:
    """Partners on at least a quarter of his last 60 Reels that have any partner, the most frequent first."""
    recent = [p for p in (_accepted(m) for m in sorted(rows, key=lambda m: m.timestamp or datetime.min, reverse=True)) if p][:60]
    n = Counter(u for p in recent for u in p)
    return [u for u, k in n.most_common() if k >= 3 and k >= len(recent) / 4]


def partners(db: Session, m: Media, car: str | None, rows: list[Media]) -> list[dict]:
    group = dupes.clusters(rows)
    usual = regulars(rows)
    out: list[dict] = []

    def add(names, why):
        for u in names:
            if len(out) < MAX_PARTNERS and u.lower() not in [x["username"].lower() for x in out]:
                out.append({"username": u, "why": why})
    learned = (settings.get(db, K_LEARNED) or {}).get("partners") or {}
    if car:
        add(learned.get(car.lower()) or [], "you_added")
    add(usual[:2], "usual")
    for o in sorted(rows, key=lambda o: o.id != m.id):
        if group.get(o.id) == group.get(m.id):
            add([u for u in _accepted(o) if u not in usual], "same_reel")
    if car:
        same = Counter(u for o in rows if (score.car_of(db, o) or {}).get("label", "").lower() == car.lower() for u in _accepted(o))
        add([u for u, _ in same.most_common(2) if u not in usual], "same_car")
    add(usual, "usual")
    return out


def people_for(db: Session, m: Media, car: str | None, rows: list[Media], client, acct_id: str) -> tuple[list[dict], list[dict]]:
    who = partners(db, m, car, rows)
    names = {p["username"].lower() for p in who}
    tags = tags_for(db, m, car, client, acct_id)
    have = {t["username"].lower() for t in tags}
    tags += [{"username": u, "why": "usual"} for u in regulars(rows) if u.lower() not in have]
    return who, [t for t in tags if t["username"].lower() not in names][:20]


def confirmed(db: Session, client, acct_id: str, handle: str, words: tuple[str, ...]) -> bool:
    """Does this account exist and does its own name / bio say what we think it is? Asked once a month."""
    known = dict(settings.get(db, K_KNOWN) or {})
    old = known.get(handle)
    if old and old["at"] > (utcnow() - timedelta(days=30)).isoformat():
        return bool(old["ok"])
    if client is None:
        return False
    try:
        d = (client.business_discovery(acct_id, handle) or {}).get("business_discovery") or {}
        text = f"{d.get('username')} {d.get('name')} {d.get('biography')}".lower().replace("البحرين", "bahrain")
        ok = bool(d.get("username")) and all(w in text for w in words)
    except Exception as e:  # noqa: BLE001
        if getattr(e, "kind", "") in ("network", "transient", "throttled", "token", "permission"):
            return False                                          # not answered: ask again next time
        ok = False
    known[handle] = {"ok": ok, "at": utcnow().isoformat(timespec="seconds")}
    settings.set_(db, K_KNOWN, known)
    return ok


def tags_for(db: Session, m: Media, car: str | None, client, acct_id: str) -> list[dict]:
    out = [{"username": u, "why": "always"} for u in FIXED]

    def add(u, why):
        if u.lower().rstrip(".") not in [x["username"].lower() for x in out] and len(out) < 12:
            out.append({"username": u.rstrip("."), "why": why})
    for u in HANDLE.findall(m.caption or ""):
        add(u, "your_caption")
    brand = brand_of(car)
    if brand:
        mine = ((settings.get(db, K_LEARNED) or {}).get("tags") or {}).get(brand)
        if mine is not None:                                      # his own choice for this brand replaces ours
            for u in mine:
                add(u, "you_added")
        else:
            maker, dealer = ACCOUNTS[brand]
            for names, words in ((maker, (brand,)), (dealer, (brand, "bahrain"))):
                hit = next((u for u in names if confirmed(db, client, acct_id, u, words)), None)
                if hit:
                    add(hit, "brand")
    return out


# --------------------------------------------------------------------------- caption
def _plain(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def car_tag(m: Media, car: str | None) -> str | None:
    from ..crosspost.cars import car_from_tags
    own = [t for t in recut.HASHTAG.findall(m.caption or "") if t.lower() not in recut._NOT_TAGS]
    best = next((t for t in own if (car_from_tags([t]) or ("", ""))[1]), None)
    return best or (re.sub(r"[^A-Za-z0-9]", "", car) if car else None)


def caption(db: Session, m: Media, car: str | None, kind: str, used: set[str]) -> tuple[str, str]:
    """(first line, whole caption) in the format of his last posts; a first line he never used before."""
    flames = bool(recut.FLAME_WORDS.search(m.caption or ""))
    groups = (["flames"] if flames else []) + (["launch"] if kind == "launch" else [])
    groups += ["car"] if car else []
    groups += ["sound"] if kind in ("rev", "flyby", "highlight") else []
    groups = [groups[(m.id + i) % len(groups)] for i in range(len(groups))] + ["any"]
    options = []
    for g in groups:
        ls = [x.format(c=car or "") for x in LINES[g]]
        options += ls[m.id % len(ls):] + ls[:m.id % len(ls)]
    line = next((x for x in options if _plain(x) not in used), options[0])
    cam = re.search(r"insta360\s?x\d", m.caption or "", re.I)
    tags = ["#risingtalents", f"#{car_tag(m, car)}" if car_tag(m, car) else "", "#Bahrain", "#insta360"]
    return line, (f"{line}\n\nما شاء الله\n\nCamera: @insta360{' #' + cam.group(0).lower().replace(' ', '') if cam else ''}\n"
                  f"Mount: @theghostmount\n\n{' '.join(t for t in tags if t)}")


# --------------------------------------------------------------------------- making
def sides(status: str | None = None) -> list[dict]:
    rows = [s for s in recut.all_recuts() if s.get("series") == SERIES and (status is None or s.get("status") == status)]
    return sorted(rows, key=lambda s: s["created_at"])


def waiting() -> list[dict]:
    return [s for s in sides("ready") if not s.get("approved_at")]


def candidates(db: Session, rows: list[Media]) -> list[Media]:
    """Analysed older Reels, the most watched first, one per take, never one that already became a new edit."""
    from ..crosspost import core as xp
    group = dupes.clusters(rows)
    used = {group.get(s["media_id"]) for s in recut.all_recuts() if s.get("series") in (SERIES, "rescue") and s.get("media_id")}
    old, now = (utcnow() - timedelta(days=30)).isoformat(), utcnow()
    out = []
    for m in rows:
        f = m.features or {}
        if (not f.get("moments") or not xp.is_reel(m) or xp.deleted(m) or m.is_trial or (m.audio_type or "").upper() == "MUSIC"
                or group.get(m.id) in used or (m.timestamp or now) > now - timedelta(days=OLD_DAYS)
                or (f.get("daily_refused") or {}).get("at", "") > old):
            continue
        out.append(m)
    out.sort(key=lambda m: -(score.views(db, m) or 0))
    seen: set = set()
    return [m for m in out if not (group[m.id] in seen or seen.add(group[m.id]))]


def make(db: Session, m: Media, rows: list[Media], *, client=None, acct_id: str = "", width: int = 1080, height: int = 1920) -> dict:
    from ..crosspost import core as xp
    path, source, _ = xp.source_file(db, m, client=client)
    db.commit()
    entry, _now = moments.for_media(db, m, path=path, source=source)
    db.commit()
    entry = score.score_entry(db, copy.deepcopy(entry), m=m, ctx=None)
    pl = rescue.plan(entry)
    clips = [{**s, "key": f"media:{m.id}", "media_id": m.id, "asset_id": None, "path": str(path), "has_audio": True,
              "label": None, "car_source": None, "caption": recut._first_line(m.caption)} for s in pl["segments"]]
    rid = hashlib.sha1(json.dumps([SERIES, m.id, width, [(c["in"], c["out"]) for c in clips]]).encode()).hexdigest()[:16]
    out = recut.recuts_dir() / f"{rid}.mp4"
    recut.render(clips, out, width=width, height=height)
    diff, checks = rescue.difference(out, path, pl)
    bad = [f"{n}: {d}" for n, ok, d in checks if not ok]
    if bad:
        out.unlink(missing_ok=True)
        raise rescue.Refused("too close to the original - " + "; ".join(bad))
    car = (score.car_of(db, m) or {}).get("label")
    used = {_plain((x.caption or "").strip().split("\n")[0]) for x in rows if x.caption} | {_plain(s.get("title") or "") for s in sides()}
    line, cap = caption(db, m, car, clips[0]["kind"], used)
    if client is not None and (m.features or {}).get("collaborators") is None:
        read_partners(db, client, only=[m])
    people, tags = people_for(db, m, car, rows, client, acct_id)
    db.commit()                                                  # looked-up accounts are kept; no write lock during the checks
    side = {"id": rid, "series": SERIES, "target": "instagram", "car": car, "media_id": m.id,
            "created_at": utcnow().isoformat(timespec="microseconds"), "file": str(out), "width": width, "height": height,
            "duration": diff["duration_s"], "loop": pl["loop"], "difference": diff, "title": line, "caption": cap,
            "collaborators": people, "user_tags": tags,
            "description": "#Shorts", "tags": [],                 # only the shared checks read this; it never goes to YouTube
            "original": {"instagram_views": score.views(db, m), "permalink": m.permalink,
                         "posted": m.timestamp.isoformat() if m.timestamp else None},
            "sources": [{k: c[k] for k in ("key", "media_id", "asset_id", "in", "out", "peak", "kind", "score", "label",
                                            "car_source", "caption", "role")} for c in clips], "status": "draft"}
    side["qc"] = qc.check(out, side, width=width, height=height, known_cars={}, limits=(rescue.MIN_S, rescue.MAX_S), extra=checks)
    side["status"] = "ready" if side["qc"]["passed"] else "draft"
    recut.save(side)
    activity.log(db, "editor", f"Daily Reel ready: {line}", "ok" if side["qc"]["passed"] else "warn", source="ffmpeg",
                 result=side["status"], evidence={"recut": rid, "media_id": m.id, "qc": side["qc"]["reasons"][:5]})
    return side


def run(db: Session, *, client=None, acct_id: str = "", width: int = 1080, height: int = 1920) -> dict:
    """The studio_daily job: keep a week of finished Reels waiting for him."""
    note = None
    if client is not None:
        try:
            read_partners(db, client)
        except NoPeople as e:
            note = f"Collab partners could not be read: {e}"
    want = min(PER_RUN, KEEP - len(waiting()))
    made, refused = [], 0
    rows = dupes._library(db)
    for s in waiting():                                           # names learned since then also reach the ones already waiting
        m = db.get(Media, s["media_id"])
        if client is None or m is None:
            break
        if (m.features or {}).get("collaborators") is None and note is None:
            read_partners(db, client, only=[m])
        s["collaborators"], s["user_tags"] = people_for(db, m, s.get("car"), rows, client, acct_id)
        recut.save(s)
    db.commit()
    pool = candidates(db, rows) if want > 0 else []
    while pool and len(made) < want and refused < 8:
        last = [s.get("car") for s in sides()[-2:]]
        m = next((x for x in pool[:25] if (score.car_of(db, x) or {}).get("label") not in last or not last), pool[0])
        pool.remove(m)
        try:
            made.append(make(db, m, rows, client=client, acct_id=acct_id, width=width, height=height))
            db.commit()
        except Exception as e:  # noqa: BLE001 - one Reel must not stop the others
            db.rollback()
            refused += 1
            if not getattr(e, "retry", False):
                db.refresh(m)
                m.features = {**(m.features or {}), "daily_refused": {"at": utcnow().isoformat(), "reason": str(e)[:200]}}
                db.commit()
    day = (utcnow() + BAHRAIN).date().isoformat()
    if waiting():
        activity.notify(db, "daily_reel", "فيديو اليوم جاهز لموافقتك", waiting()[0]["title"], dedupe_key=f"daily_reel:{day}")
        db.commit()
    return {"made": len(made), "refused": refused, "waiting": len(waiting()), "note": note}


# --------------------------------------------------------------------------- approve -> Instagram
def next_slot(db: Session, now: datetime | None = None) -> datetime:
    """The next day (his hour, Bahrain) that has no approved daily Reel yet, in UTC."""
    now = now or utcnow()
    wins = (settings.get(db, "intel.posting_times", {}) or {}).get("windows") or []
    fixed = settings.get(db, K_HOUR)

    def at(d: datetime) -> datetime:                             # the measured hour of that weekday once enough posts back it, else 19:00
        hour = fixed if fixed is not None else next((w["start_hour"] for w in wins if w.get("dow") == d.weekday() and (w.get("n") or 0) >= MIN_POSTS), 19)
        return d.replace(hour=int(hour), minute=0, second=0, microsecond=0)
    taken = {(datetime.fromisoformat(s["goes_up_at"]) + BAHRAIN).date() for s in sides() if s.get("approved_at") and s.get("goes_up_at")}
    d = at(now + BAHRAIN)
    if d <= now + BAHRAIN + timedelta(minutes=5):
        d = at(d + timedelta(days=1))
    while d.date() in taken:
        d = at(d + timedelta(days=1))
    return d - BAHRAIN


def _names(xs: list[str], n: int) -> list[str]:
    out = [x.strip().lstrip("@") for x in xs if x and x.strip().lstrip("@")]
    if any(not re.fullmatch(r"[A-Za-z0-9_.]{1,30}", x) for x in out):
        raise ValueError("an account name can only have letters, numbers, dots and underscores")
    return list(dict.fromkeys(out))[:n]


def approve(db: Session, rid: str, *, caption: str, collaborators: list[str], user_tags: list[str]) -> dict:
    """The owner's approval of this one video with exactly this text and these people."""
    from ..jobs.core import enqueue
    side = recut.load(rid)
    if side.get("series") != SERIES:
        raise ValueError("this is not a daily Reel")
    if side.get("status") != "ready" or side.get("approved_at"):
        raise ValueError("this video is already approved" if side.get("approved_at") else "this video is not ready")
    text = caption.strip()
    if not text or len(text) > 2200:
        raise ValueError("the caption must have 1 to 2,200 characters")
    if len(re.findall(r"#[\w\u0600-\u06FF]+", text)) > 30:
        raise ValueError("Instagram allows up to 30 hashtags")
    if len(_names(collaborators, 99)) > MAX_PARTNERS:
        raise ValueError("Instagram allows up to 3 Collab partners for videos posted from an app")
    people, tags, f = _names(collaborators, 3), _names(user_tags, 20), Path(side["file"])
    if not f.is_file():
        raise ValueError("the video file is gone")
    a = db.query(LocalAsset).filter(LocalAsset.path == str(f)).first()
    if a is None:
        # status "edit": a finished edit, so it is never analysed or cut again like new footage
        a = LocalAsset(path=str(f), filename=f.name, kind="video", ext=".mp4", size=f.stat().st_size, mtime=f.stat().st_mtime,
                       status="edit", probe=P.summarize_probe(P.ffprobe(f)))
        db.add(a)
        db.flush()
    when = next_slot(db)
    item = PublishItem(asset_id=a.id, caption=text, mode="approved_queue", approved_by_owner=True, scheduled_for=when,
                       collaborators=people, user_tags=[t for t in tags if t.lower() not in [p.lower() for p in people]])
    db.add(item)
    db.flush()
    enqueue(db, "publish_execute", {}, priority=6, dedupe_key=f"publish_execute:{item.id}", run_after=when, trigger="owner")
    # what he changed is what he wants next time for this brand / car
    learned = dict(settings.get(db, K_LEARNED) or {})
    brand, before = brand_of(side.get("car")), {t["username"].lower() for t in side["user_tags"]}
    if brand and {t.lower() for t in tags} != before:
        own = {h.lower() for h in HANDLE.findall(text)} | set(FIXED)
        learned["tags"] = {**(learned.get("tags") or {}), brand: [t for t in tags if t.lower() not in own]}
    new = [p for p in people if p.lower() not in {c["username"].lower() for c in side["collaborators"]}]
    if side.get("car") and new:
        learned["partners"] = {**(learned.get("partners") or {}), side["car"].lower(): new}
    settings.set_(db, K_LEARNED, learned)
    side.update(caption=text, title=text.split("\n")[0][:100], approved_at=utcnow().isoformat(timespec="microseconds"),
                goes_up_at=when.isoformat(timespec="minutes"), publish_item_id=item.id, error=None,
                collaborators=[{"username": p, "why": "approved"} for p in people], user_tags=[{"username": t, "why": "approved"} for t in tags])
    activity.log(db, "editor", f"Owner approved the daily Reel: {side['title']}", "ok",
                 evidence={"recut": rid, "publish_item": item.id, "collaborators": people, "tags": tags})
    return recut.save(side)


def take_back(db: Session, rid: str) -> dict:
    side = recut.load(rid)
    item = db.get(PublishItem, side.get("publish_item_id") or 0)
    if item is None or item.status != "pending":
        raise ValueError("this video is already going up")
    item.status = "cancelled"
    side.update(approved_at=None, goes_up_at=None, publish_item_id=None)
    return recut.save(side)


def refresh(db: Session) -> None:
    """Bring the page in line with what the upload really did."""
    for s in sides("ready"):
        item = db.get(PublishItem, s.get("publish_item_id") or 0) if s.get("approved_at") else None
        if item is None:
            continue
        if item.status == "published":
            m = db.query(Media).filter(Media.ig_media_id == item.published_ig_media_id).first()
            s.update(status="published", published_at=utcnow().isoformat(timespec="seconds"), url=m.permalink if m else None)
            recut.save(s)
        elif item.status in ("failed", "cancelled"):
            s.update(approved_at=None, goes_up_at=None, publish_item_id=None, error=item.error)
            recut.save(s)
