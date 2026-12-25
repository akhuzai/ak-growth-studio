"""One Reel a day for his Instagram, ready with everything: a new edit of his own footage exactly like his posts (no text,
no effects, original sound), a caption in his format, his usual tags, and Collab invites for the people who are on that car.
Nothing is uploaded and nobody is invited before he presses Approve on that one video (POST /api/studio/daily/{id}/approve).

Where names come from (never guessed):
  collaborators  the three he chose (settings studio.daily_partners; his picture, 2026-12-22), the same on every Reel
  tags           his two fixed credits, people he credited in that Reel's caption, what he added himself for this brand
                 the last time, and the maker / its Bahrain dealer - only after Instagram confirmed the account's name
  caption        his format; the car only from his own hashtags/caption or a verified fact"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy.orm import Session

from .. import activity, settings
from ..media import probe as P
from ..models import LocalAsset, Media, PublishItem, utcnow
from . import album, alike, dupes, eye, logo, moments, qc, recut, rescue, score

SERIES = "daily"
MAX_PARTNERS = 3               # resumable upload: "up to 3 Instagram usernames" (Meta docs, 2026-12)
MAX_INVITES = 5                # in Instagram itself
MIN_POSTS = 8                  # a posting window measured on 2-3 posts is chance, not a rule
KEEP = 7                       # a week ahead
PER_RUN = 4
OLD_DAYS = 90                  # footage his followers saw at least this long ago
K_HOUR = "studio.daily_hour"   # Bahrain hour
K_EVERY = "studio.daily_every"     # one Reel every this many days
EVERY = 2                      # his words, 24 Dec 2026: "every two days a video"
K_PARTNERS = "studio.daily_partners"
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
    "aston martin": (("astonmartin",), ("astonmartinbahrain",)),
}
# 25 Dec 2026, his words: many more tags, by the kind of car - the maker, its Gulf and Bahrain accounts, the big pages and the owners' groups.
# Every name was looked up on Instagram by hand that day. The first line that fits the car is used.
BOOK = (
    ("porsche", r"gt[234] ?rs", ("porsche", "porsche.middleeast", "porschecentrebahrain", "porscheclubbahrain", "porsche_collection_bh", "porschesaudiarabia",
                                 "poc.sa_", "porscheclubq8", "porschecentredubai", "pcqtr", "911legendsneverdie", "gt3rs.only", "gt3rs.community", "gt3rs")),
    ("porsche", r"", ("porsche", "porsche.middleeast", "porschecentrebahrain", "porscheclubbahrain", "porsche_collection_bh", "porschesaudiarabia",
                      "poc.sa_", "porscheclubq8", "porschecentredubai", "pcqtr", "911legendsneverdie")),
    ("nissan", r"gt-?r|r35|skyline", ("nissan", "nissanmiddleeast", "nissaninbahrain", "nissansaudi", "nismo", "nissan_gtr_lovers", "nissangtrpage",
                                      "gtrbahrainclub", "bahraingtr", "kuwait.gtr.club", "uae.gtr", "oman_gtr_club")),
    ("nissan", r"", ("nissan", "nissanmiddleeast", "nissaninbahrain", "nissansaudi")),
    ("toyota", r"supra|mk[45]", ("toyota_gazoo_racing", "toyotabahrain", "toyotakw", "tgruae", "supramk5", "supra_bhclub", "grsupra.bh", "a9x.club")),
    ("toyota", r"yaris", ("toyota_gazoo_racing", "toyotabahrain", "toyotakw", "tgruae", "gryarisdaily")),
    ("toyota", r"", ("toyota_gazoo_racing", "toyotabahrain", "toyotakw", "tgruae")),
    ("honda", r"type ?r|fl5", ("honda", "hondamena", "honda_bah", "honda_saudia", "typerclub", "typer_bh")),
    ("honda", r"", ("honda", "hondamena", "honda_bah", "honda_saudia")),
    ("aston martin", r"", ("astonmartin", "astonmartinbahrain", "astonmartinuae")),
    ("chevrolet", r"camaro", ("chevrolet", "chevroletarabia", "chevrolet_bah", "bahraincamaroclub", "camaro.bh", "camaro_maniacs", "dailycamaros_", "badass_camaros")),
    ("chevrolet", r"", ("chevrolet", "chevroletarabia", "chevrolet_bah")),
    ("ferrari", r"", ("ferrari", "ferrarimiddleeast", "ferraribahrain", "ferrariownersclubbh", "ferrari_saudi", "focsaudiarabia", "ferrarialzayanikuwait", "ferrarigroupkuwait")),
)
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
    "any": ("Never gets old 🖤", "One more time 🔥", "Can't stop watching this 😮‍💨", "Follow me 👀", "Best seat in the house 😮‍💨", "Stay close 👀",
            "This view 😍", "Keep up 💨", "All day, every day 🖤", "Therapy 🖤", "Right behind it 👀", "No words needed 🔥", "Again please 😍", "Track therapy 🏁"),
}


# --------------------------------------------------------------------------- people
def brand_of(car: str | None) -> str | None:
    s = (car or "").lower()
    return next((b for b in ACCOUNTS if b in s), None) or next((b for b, pat in BRAND_OF if s and re.search(pat, s)), None)


def partners(db: Session) -> list[dict]:
    return [{"username": u, "why": "always"} for u in (settings.get(db, K_PARTNERS) or [])[:MAX_PARTNERS]]


def people_for(db: Session, m: Media, car: str | None, client, acct_id: str) -> tuple[list[dict], list[dict]]:
    who = partners(db)
    names = {p["username"].lower() for p in who}
    return who, [t for t in tags_for(db, m, car, client, acct_id) if t["username"].lower() not in names]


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
        if u.lower().rstrip(".") not in [x["username"].lower() for x in out] and len(out) < 20:                 # Instagram's own limit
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
            book = next((names for b, pat, names in BOOK if b == brand and re.search(pat, car.lower())), ())
            for u in book:
                add(u, "brand")
            for names, words in ((maker, (brand,)), (dealer, (brand, "bahrain"))) if not book else ():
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
    from ..office import memory
    mine = [x for x in memory.own_lines(db) if "{c}" in x][:6]    # lines he wrote himself come before ours
    options = []
    for g in groups:
        ls = [x.format(c=car or "") for x in (*mine, *LINES[g]) if car or "{c}" not in x]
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
    return [s for s in sides("ready") if not s.get("approved_at") and not s.get("trial")]


def worn(rows: list[Media], group: dict[int, int]) -> set[int]:
    """Takes his followers know too well: any Reel with that take is newer than OLD_DAYS, or he posted it three times already."""
    now, times = utcnow(), {}
    for m in rows:
        times.setdefault(group[m.id], []).append(m.timestamp or now)
    return {g for g, t in times.items() if len(t) >= 3 or max(t) > now - timedelta(days=OLD_DAYS)}


def candidates(db: Session, rows: list[Media]) -> list[Media]:
    """Analysed older Reels, the most watched first, one per take, never one that already became a new edit."""
    from ..crosspost import core as xp
    group = dupes.clusters(rows)
    used = {group.get(s["media_id"]) for s in recut.all_recuts() if s.get("series") in (SERIES, "rescue") and s.get("media_id") and not recut.old_cut(s)}
    used |= worn(rows, group)
    old = (utcnow() - timedelta(days=30)).isoformat()
    out = []
    for m in rows:
        f = m.features or {}
        if (not f.get("moments") or not xp.is_reel(m) or xp.deleted(m) or m.is_trial or (m.audio_type or "").upper() == "MUSIC"
                or group.get(m.id) in used
                or (f.get("daily_refused") or {}).get("at", "") > old):
            continue
        out.append(m)
    from ..office import memory, results
    plan_w = (settings.get(db, results.K_STRATEGY) or {}).get("weights") or {}
    liked: dict = {}                                              # his approvals and rejections move a car up or down the list

    def rank(m: Media) -> float:
        b = brand_of((score.car_of(db, m) or {}).get("label"))
        if b not in liked:
            liked[b] = memory.weight(db, b, None)
        return -(score.views(db, m) or 0) * liked[b] * results.strategy_weight(db, m, plan_w)
    out.sort(key=rank)
    seen: set = set()
    return [m for m in out if not (group[m.id] in seen or seen.add(group[m.id]))]


def full_size(best: Path) -> tuple[int, int, int, str]:
    """(width, height, frames per second, what the original is). His words, 24 Dec 2026: the file keeps the original's own size.
    Upright 9:16 like every Reel; an original of another shape loses its edges, never its sharpness."""
    pr = P.summarize_probe(P.ffprobe(best))
    w, h = int(pr["width"]), int(pr["height"])
    if abs(w / h - 9 / 16) > 0.01:
        w, h = min(w, round(h * 9 / 16)), min(h, round(w * 16 / 9))
    rate = float(pr.get("fps") or recut.FPS)
    return w // 2 * 2, h // 2 * 2, min(60, round(rate)) if rate > 31 else recut.FPS, f"{pr['width']}x{pr['height']} {rate:g} fps {(pr.get('bit_rate') or 0) / 1e6:.0f} Mbps"


def _line_todo(db: Session) -> list[dict]:
    """Finished videos from his album that are still smaller than their original, the next to go up first."""
    soon = (utcnow() + timedelta(minutes=45)).isoformat()
    return sorted((s for s in sides("ready") if s.get("album_id") and not s.get("trial") and not (s.get("difference") or {}).get("original_file")
                   and not s.get("full_failed") and not s.get("plate") and (s.get("goes_up_at") or "9") > soon), key=lambda s: s.get("goes_up_at") or "9")


def full_line(db: Session, *, seconds: float = 1500) -> dict | None:
    """The same edit again, cut for cut, in the size of the original. Text, people, day and his approval stay as they are."""
    from ..jobs.core import enqueue
    t0, done, todo = time.monotonic(), 0, _line_todo(db)
    if not todo:
        return None
    note = None
    for old in todo:
        if time.monotonic() - t0 > seconds:
            break
        out = recut.recuts_dir() / f"{old['id']}.full.mp4"
        try:
            with album.original(db, old["album_id"]) as best:
                w, h, fps, src = full_size(best)
                clips = [{**c, "path": str(best), "has_audio": True, "label": None} for c in old["sources"]]
                recut.render(clips, out, width=w, height=h, mark=not logo.on(best), crf=17, fps=fps)
                diff, checks = rescue.difference(out, best, {"segments": clips})
            res = qc.check(out, old, width=w, height=h, known_cars={}, limits=(rescue.MIN_S, rescue.MAX_S),
                           extra=[c for c in checks if c[0] == "race_shown_whole"], fps=fps)
            if not res["passed"]:
                raise ValueError("; ".join(res["reasons"])[:300])
            db.rollback()
            try:
                side = recut.load(old["id"])                       # as it is now: he may have rejected it meanwhile
            except ValueError:
                continue
            if side.get("status") != "ready" or side.get("trial") or (side.get("goes_up_at") or "9") <= (utcnow() + timedelta(minutes=5)).isoformat():
                continue
            f = Path(side["file"])
            os.replace(out, f)
            a = db.query(LocalAsset).filter(LocalAsset.path == str(f)).first()
            if a is not None:
                a.size, a.mtime, a.probe = f.stat().st_size, f.stat().st_mtime, P.summarize_probe(P.ffprobe(f))
            side.update(width=w, height=h, duration=diff["duration_s"], difference={**diff, "original_file": src}, qc=res)
            recut.save(side)
            activity.log(db, "editor", f"Now in the original size {w}x{h}: {side['title']}", "ok", source="ffmpeg", evidence={"recut": side["id"], "original": src})
            db.commit()
            done += 1
        except album.Unusable as e:                                # this one stays as it is; it is said, not hidden
            db.rollback()
            note = _not_full(old["id"], str(e))
        except album.NoAlbum as e:
            db.rollback()
            note = str(e)[:200]
            break
        except Exception as e:  # noqa: BLE001 - one video must not stop the others
            db.rollback()
            note = _not_full(old["id"], str(e) or type(e).__name__)
        finally:
            out.unlink(missing_ok=True)
    left = len(_line_todo(db))
    if left and done:
        enqueue(db, "studio_daily", {}, priority=4, dedupe_key=f"studio_daily:full:{left}", trigger="event")
    db.commit()
    return {"done": done, "left": left, **({"note": note} if note else {})}


def _not_full(rid: str, why: str) -> str:
    side = recut.load(rid)
    side["full_failed"] = why[:300]
    recut.save(side)
    return f"{rid[:5]}: {why}"[:200]


def make(db: Session, m: Media, rows: list[Media], *, client=None, acct_id: str = "", width: int | None = None, height: int | None = None) -> dict:
    from ..crosspost import core as xp
    path, source, _ = xp.source_file(db, m, client=client)
    db.commit()
    entry, _now = moments.for_media(db, m, path=path, source=source)
    db.commit()
    entry = score.score_entry(db, copy.deepcopy(entry), m=m, ctx=None)
    eye.look(db, f"media:{m.id}", entry, path)
    with album.best_file(db, m, path) as (best, better):
        return _finish(db, m, entry, path, best, better, rows, client=client, acct_id=acct_id, width=width, height=height)


def album_rank(db: Session, rid: str) -> int:
    """The measured strength of its best moment, in steps of ten: the measurement is too rough for finer differences."""
    try:
        e = score.score_entry(db, album.entry_of(rid), m=None, ctx=None)
    except (OSError, ValueError, KeyError):
        return 0
    return max((m["estimate"]["score"] for m in e["moments"] if m["kind"] != "calm"), default=0) // 10


def album_plan(entry: dict) -> dict:
    """Nobody saw this video, so nothing has to look different from an earlier post. When the eye finds no later shot stronger than
    the first seconds (a launch), the video simply starts there: no weaker shot in front of it."""
    pl = rescue.plan(entry)
    hook, whole = pl["segments"]

    def power(a: float, b: float) -> int | None:
        return max((m["seen"]["power"] for m in entry["moments"] if m.get("seen") and a <= m["peak"] <= b), default=None)
    first, later = power(whole["in"], whole["in"] + rescue.HOOK_S + rescue.START_MIN_S), power(hook["in"] - 0.1, hook["out"])
    # an opening goes in front only when it is stronger than the start (or, with the start unseen, clearly strong)
    if later is not None and (first >= later if first is not None else later < 6):
        return {**pl, "segments": [whole], "duration": round(whole["out"] - whole["in"], 2), "loop": "from_start"}
    return pl


def make_new(db: Session, rid: str, rows: list[Media], *, client=None, acct_id: str = "", width: int | None = None, height: int | None = None) -> dict:
    """A video of his album that he never posted. Nobody told us which car it is, so the caption does not name one."""
    entry = score.score_entry(db, album.entry_of(rid), m=None, ctx=None)
    db.commit()
    rescue.plan(entry)                                           # Refused before anything is downloaded
    m = SimpleNamespace(id=int(hashlib.sha1(rid.encode()).hexdigest()[:6], 16), caption="", permalink=None, timestamp=None)
    with album.original(db, rid) as best:
        eye.look(db, f"album:{rid}", entry, best)
        return _finish(db, m, entry, best, best, "icloud_original", rows, album_id=rid, client=client, acct_id=acct_id, width=width, height=height)


def _finish(db: Session, m, entry: dict, path: Path, best: Path, better: str, rows: list[Media], *, album_id: str | None = None, client=None,
            acct_id: str = "", width: int | None, height: int | None) -> dict:
    width, height, fps, src = (width, height, recut.FPS, None) if width else full_size(best) if better else (1080, 1920, recut.FPS, None)
    pl, mid, key = album_plan(entry) if album_id else rescue.plan(entry), None if album_id else m.id, f"album:{album_id}" if album_id else f"media:{m.id}"
    clips = [{**s, "key": key, "media_id": mid, "asset_id": None, "path": str(best), "has_audio": True,
              "label": None, "car_source": None, "caption": recut._first_line(m.caption)} for s in pl["segments"]]
    rid = hashlib.sha1(json.dumps([SERIES, album_id or m.id, width, [(c["in"], c["out"]) for c in clips]]).encode()).hexdigest()[:16]
    out = recut.recuts_dir() / f"{rid}.mp4"
    recut.render(clips, out, width=width, height=height, mark=not logo.on(best), crf=17 if better else 20, fps=fps)
    diff, checks = rescue.difference(out, path, pl)
    if album_id:                                                 # there is no earlier post that it could be too close to
        checks = [c for c in checks if c[0] == "race_shown_whole"]
    bad = [f"{n}: {d}" for n, ok, d in checks if not ok]
    if bad:
        out.unlink(missing_ok=True)
        raise rescue.Refused("too close to the original - " + "; ".join(bad))
    car = None if album_id else (score.car_of(db, m) or {}).get("label")
    used = {_plain((x.caption or "").strip().split("\n")[0]) for x in rows if x.caption} | {_plain(s.get("title") or "") for s in sides() if not recut.old_cut(s)}
    line, cap = caption(db, m, car, clips[0]["kind"], used)
    people, tags = people_for(db, m, car, client, acct_id)
    db.commit()                                                  # looked-up accounts are kept; no write lock during the checks
    side = {"id": rid, "series": SERIES, "target": "instagram", "car": car, "media_id": mid, "album_id": album_id, "footage": better or "instagram_copy",
            "created_at": utcnow().isoformat(timespec="microseconds"), "file": str(out), "width": width, "height": height,
            "duration": diff["duration_s"], "loop": pl["loop"], "difference": diff, "title": line, "caption": cap,
            "collaborators": people, "user_tags": tags,
            "description": "#Shorts", "tags": [],                 # only the shared checks read this; it never goes to YouTube
            "original": {"instagram_views": None if album_id else score.views(db, m), "permalink": m.permalink,
                         "posted": m.timestamp.isoformat() if m.timestamp else None},
            "sources": [{k: c[k] for k in ("key", "media_id", "asset_id", "in", "out", "peak", "kind", "score", "label",
                                            "car_source", "caption", "role")} for c in clips], "status": "draft"}
    side["qc"] = qc.check(out, side, width=width, height=height, known_cars={}, limits=(rescue.MIN_S, rescue.MAX_S), extra=checks, fps=fps)
    if src:
        side["difference"]["original_file"] = src
    side["status"] = "ready" if side["qc"]["passed"] else "draft"
    recut.save(side)
    activity.log(db, "editor", f"Daily Reel ready: {line}", "ok" if side["qc"]["passed"] else "warn", source="ffmpeg",
                 result=side["status"], evidence={"recut": rid, "media_id": mid, "album_id": album_id, "footage": side["footage"], "qc": side["qc"]["reasons"][:5]})
    return side


def run(db: Session, *, media_id: int | None = None, client=None, acct_id: str = "", width: int | None = None, height: int | None = None) -> dict:
    """The studio_daily job: keep a week of finished Reels waiting for him."""
    made, refused = [], 0
    dupes.index_missing(db, 200)
    rows = dupes._library(db)
    group = dupes.clusters(rows)
    old_takes = worn(rows, group)
    for s in waiting():                                           # a change of the names also reaches the ones already waiting
        m = db.get(Media, s["media_id"]) if s.get("media_id") else None
        if m is not None and group.get(m.id) in old_takes:        # found out after it was made: he never has to see it
            recut.discard(s["id"])
            activity.log(db, "editor", f"Daily Reel dropped: {s['title']}", "ok", result="the same footage was posted recently or three times")
            continue
        if client is None or m is None:
            continue
        s["collaborators"], s["user_tags"] = people_for(db, m, s.get("car"), client, acct_id)
        recut.save(s)
    db.commit()
    if media_id is not None:                                      # he (or an employee) asked for this Reel by name
        m = db.get(Media, int(media_id))
        if m is None:
            raise ValueError("no such Reel")
        if group.get(m.id) in old_takes:
            return {"made": 0, "refused": 1, "reason": "his followers saw this footage in the last 90 days, or three times already"}
        if any(s.get("media_id") == m.id and not recut.old_cut(s) for s in sides()):
            return {"made": 0, "refused": 1, "reason": "this Reel already has a new edit"}
        try:
            s = make(db, m, rows, client=client, acct_id=acct_id, width=width, height=height)
        except rescue.Refused as e:
            return {"made": 0, "refused": 1, "reason": str(e)[:200]}
        db.commit()
        return {"made": 1, "refused": 0, "title": s["title"], "ready": s["status"] == "ready"}
    # only videos nobody saw yet. What he already posted is never offered again by itself (24 Dec 2026: "no need to repeat everything")
    fresh = album.unseen(db, {s["album_id"] for s in recut.all_recuts() if s.get("album_id")}, rows) if album.guid(db) else []
    note = None
    try:
        got = alike.given(db, rows) if fresh or waiting() else {}
        db.commit()
        for s in waiting():                                       # a repeat that was made before this check existed
            own = alike.key_of(s)
            if own in got and not s.get("error") and alike.twin(got[own], {k: v for k, v in got.items() if k not in {alike.key_of(w) for w in waiting() if w["created_at"] >= s["created_at"]}}, own):
                recut.discard(s["id"])
                activity.log(db, "editor", f"Daily Reel dropped: {s['title']}", "ok", result="the same car on the same outing as another video")
        want = min(PER_RUN, KEEP - len(waiting()))
        fresh.sort(key=lambda x: -album_rank(db, x[0]))           # stable: the newest first among equals
        while fresh and len(made) < want and len(waiting()) < KEEP:
            rid, _it = fresh.pop(0)
            try:
                d = alike.look_album(db, rid)
                old = alike.twin(d, got, f"album:{rid}") if d else None
                if old:
                    album.refuse(rid, f"the same car on the same outing as {old}")
                    continue
                made.append(make_new(db, rid, rows, client=client, acct_id=acct_id, width=width, height=height))
                if d:
                    got[f"album:{rid}"] = d
                db.commit()
            except album.Unusable as e:
                db.rollback()
                album.refuse(rid, str(e))
            except (album.NoAlbum, alike.Wait):
                raise
            except Exception as e:  # noqa: BLE001 - one video must not stop the others
                db.rollback()
                refused += 1
                album.refuse(rid, str(e) or type(e).__name__)
                if refused >= 8:
                    break
    except alike.Wait as e:
        db.rollback()
        note = f"the model could not compare yet: {e}"
    except album.NoAlbum as e:
        db.rollback()
        note = str(e)[:200]
        activity.log(db, "editor", "The iCloud album did not answer", "warn", result=note)
    full = full_line(db) if width is None else None
    day = (utcnow() + BAHRAIN).date().isoformat()
    if waiting():
        activity.notify(db, "daily_reel", "فيديو اليوم جاهز لموافقتك", waiting()[0]["title"], dedupe_key=f"daily_reel:{day}")
        db.commit()
    return {"made": len(made), "refused": refused, "waiting": len(waiting()), **({"note": note} if note else {}), **({"full_size": full} if full else {})}


# --------------------------------------------------------------------------- approve -> Instagram
def _days(db: Session, but: set | None = None) -> set:
    """The days (Bahrain) that already have a Reel: approved here, or on his profile however it got there (Trial Reels do not count)."""
    posted = {(m.timestamp + BAHRAIN).date() for m in db.query(Media).filter(Media.media_product_type == "REELS", Media.timestamp > utcnow() - timedelta(days=30))
              if not m.is_trial}
    return posted | {(datetime.fromisoformat(s["goes_up_at"]) + BAHRAIN).date() for s in sides()
            if s.get("approved_at") and s.get("goes_up_at") and s["id"] not in (but or ())}


def next_slot(db: Session, now: datetime | None = None, taken: set | None = None) -> datetime:
    """The next day (his hour, Bahrain) that is far enough from every other approved daily Reel, in UTC."""
    now = now or utcnow()
    wins = (settings.get(db, "intel.posting_times", {}) or {}).get("windows") or []
    fixed = settings.get(db, K_HOUR)
    every = max(1, int(settings.get(db, K_EVERY) or EVERY))

    def at(d: datetime) -> datetime:                             # the measured hour of that weekday once enough posts back it, else 19:00
        hour = fixed if fixed is not None else next((w["start_hour"] for w in wins if w.get("dow") == d.weekday() and (w.get("n") or 0) >= MIN_POSTS), 19)
        return d.replace(hour=int(hour), minute=0, second=0, microsecond=0)
    taken = _days(db) if taken is None else taken
    d = at(now + BAHRAIN)
    if d <= now + BAHRAIN + timedelta(minutes=5):
        d = at(d + timedelta(days=1))
    while any(abs((d.date() - t).days) < every for t in taken):
        d = at(d + timedelta(days=1))
    return d - BAHRAIN


def arrange(db: Session, order: list[str]) -> list[dict]:
    """New days for videos he already approved, in this order. Nothing else about them changes and nothing new is approved."""
    from ..jobs.core import enqueue
    line, seen = [], set()
    for rid in order:
        side = recut.load(rid)
        item = db.get(PublishItem, side.get("publish_item_id") or 0)
        if rid in seen or side.get("series") != SERIES or not side.get("approved_at") or item is None or item.status != "pending":
            raise ValueError("only approved videos that did not go up yet can move")
        seen.add(rid)
        line.append((side, item))
    if any(it.scheduled_for and it.scheduled_for <= utcnow() + timedelta(minutes=5) for _, it in line):
        raise ValueError("one of these videos is about to go up")
    taken = _days(db, but=seen)
    for side, item in line:
        when = next_slot(db, taken=taken)
        taken.add((when + BAHRAIN).date())
        item.scheduled_for = when
        enqueue(db, "publish_execute", {}, priority=6, dedupe_key=f"publish_execute:{when.isoformat()}", run_after=when, trigger="owner")
        side["goes_up_at"] = when.isoformat(timespec="minutes")
    db.commit()                                                  # the upload times first: the page only shows them
    activity.log(db, "editor", f"New days for {len(line)} approved Reels", "ok", evidence={"order": order})
    return [recut.save(s) for s, _ in line]


def _names(xs: list[str], n: int) -> list[str]:
    out = [x.strip().lstrip("@") for x in xs if x and x.strip().lstrip("@")]
    if any(not re.fullmatch(r"[A-Za-z0-9_.]{1,30}", x) for x in out):
        raise ValueError("an account name can only have letters, numbers, dots and underscores")
    return list(dict.fromkeys(out))[:n]


def missed(db: Session, side: dict) -> bool:
    """He approved this video for today and only its upload failed: a new approval sends it now, not at the end of the line."""
    a = db.query(LocalAsset).filter(LocalAsset.path == str(side.get("file"))).first()
    return a is not None and db.query(PublishItem).filter(PublishItem.asset_id == a.id, PublishItem.status == "failed", PublishItem.trial.is_(False),
                                                          PublishItem.scheduled_for > utcnow() - timedelta(days=1)).count() > 0


def approve(db: Session, rid: str, *, caption: str, collaborators: list[str], user_tags: list[str]) -> dict:
    """The owner's approval of this one video with exactly this text and these people."""
    from ..jobs.core import enqueue
    side = recut.load(rid)
    if side.get("series") != SERIES:
        raise ValueError("this is not a daily Reel")
    if side.get("trial"):
        raise ValueError("this video is in a Trial test")
    from .plate import busy
    if busy(side):
        raise ValueError("the number plate is still being hidden")
    if side.get("status") != "ready" or side.get("approved_at"):
        raise ValueError("this video is already approved" if side.get("approved_at") else "this video is not ready")
    text = caption.strip()
    if not text or len(text) > 2200:
        raise ValueError("the caption must have 1 to 2,200 characters")
    if len(re.findall(r"#[\w\u0600-\u06FF]+", text)) > 30:
        raise ValueError("Instagram allows up to 30 hashtags")
    who = _names(collaborators, 99)
    if len(who) > MAX_INVITES:
        raise ValueError("Instagram allows up to 5 Collab partners")
    by_hand = who if side.get("invite_by_hand") or len(who) > MAX_PARTNERS else []      # invited from Instagram itself after the upload (see people)
    people, tags, f = [] if by_hand else who, _names(user_tags, 20), Path(side["file"])
    if not f.is_file():
        raise ValueError("the video file is gone")
    a = db.query(LocalAsset).filter(LocalAsset.path == str(f)).first()
    if a is None:
        # status "edit": a finished edit, so it is never analysed or cut again like new footage
        a = LocalAsset(path=str(f), filename=f.name, kind="video", ext=".mp4", size=f.stat().st_size, mtime=f.stat().st_mtime,
                       status="edit", probe=P.summarize_probe(P.ffprobe(f)))
        db.add(a)
        db.flush()
    when = utcnow() if missed(db, side) else next_slot(db)
    item = PublishItem(asset_id=a.id, caption=text, mode="approved_queue", approved_by_owner=True, scheduled_for=when,
                       collaborators=people, user_tags=[t for t in tags if t.lower() not in [p.lower() for p in who]])
    db.add(item)
    db.flush()
    enqueue(db, "publish_execute", {}, priority=6, dedupe_key=f"publish_execute:{when.isoformat()}", run_after=when, trigger="owner")
    # what he changed in the tags is what he wants next time for this brand
    learned = dict(settings.get(db, K_LEARNED) or {})
    brand, before = brand_of(side.get("car")), {t["username"].lower() for t in side["user_tags"]}
    if brand and {t.lower() for t in tags} != before:
        own = {h.lower() for h in HANDLE.findall(text)} | set(FIXED)
        learned["tags"] = {**(learned.get("tags") or {}), brand: [t for t in tags if t.lower() not in own]}
    settings.set_(db, K_LEARNED, learned)
    from ..office import memory
    was, now_ = side["caption"].strip(), text
    changes = {"line": {"from": was.split("\n")[0], "to": text.split("\n")[0]}} if was.split("\n")[0] != text.split("\n")[0] else {"caption": True} if was != now_ else {}
    if {t.lower() for t in tags} != before:
        changes["tags"] = tags
    memory.decide(db, "video", rid, "edited" if changes else "approved", features=memory.features_of(side), changes=changes)
    side.update(caption=text, title=text.split("\n")[0][:100], approved_at=utcnow().isoformat(timespec="microseconds"),
                goes_up_at=when.isoformat(timespec="minutes"), publish_item_id=item.id, error=None,
                collaborators=[{"username": p, "why": "approved"} for p in who], user_tags=[{"username": t, "why": "approved"} for t in tags],
                invite_by_hand=by_hand)
    activity.log(db, "editor", f"Owner approved the daily Reel: {side['title']}", "ok",
                 evidence={"recut": rid, "publish_item": item.id, "collaborators": who, "tags": tags})
    return recut.save(side)


def people(db: Session, rid: str, *, collaborators: list[str], user_tags: list[str], place: str | None = None, car: str | None = None) -> dict:
    """Other people on a video he already approved and that did not go up yet. Text, file, day and his approval stay as they are.
    Up to 5 Collab partners, invited from Instagram itself after the upload: an app can name only 3, and Instagram then lists the invite
    without telling the person (25 Dec 2026: "it was put there but it never reached them")."""
    side = recut.load(rid)
    item = db.get(PublishItem, side.get("publish_item_id") or 0)
    if side.get("series") != SERIES or not side.get("approved_at") or item is None or item.status != "pending":
        raise ValueError("only an approved video that did not go up yet can change")
    if item.scheduled_for and item.scheduled_for <= utcnow() + timedelta(minutes=5):
        raise ValueError("this video is about to go up")
    if len(_names(collaborators, 99)) > MAX_INVITES or len(_names(user_tags, 99)) > 20:
        raise ValueError("Instagram allows up to 5 Collab partners and 20 tags")
    who = _names(collaborators, MAX_INVITES)
    tags = [t for t in _names(user_tags, 20) if t.lower() not in {p.lower() for p in who}]
    item.collaborators, item.user_tags = [], tags
    db.commit()
    side.update(collaborators=[{"username": p, "why": "approved"} for p in who], user_tags=[{"username": t, "why": "approved"} for t in tags],
                invite_by_hand=who, place=(place or "").strip()[:80] or None, car=(car or "").strip()[:60] or side.get("car"))
    activity.log(db, "editor", f"Tags, Collab and place changed: {side['title']}", "ok", evidence={"recut": rid, "collaborators": who, "tags": tags, "place": side["place"]})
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
        if item is None and s.get("error") and not s.get("trial"):          # its upload failed, then this very file went up through the queue
            item = (db.query(PublishItem).join(LocalAsset, LocalAsset.id == PublishItem.asset_id)
                    .filter(LocalAsset.path == str(s.get("file")), PublishItem.status == "published", PublishItem.trial.is_(False)).first())
        if item is None:
            continue
        if item.status == "published":
            m = db.query(Media).filter(Media.ig_media_id == item.published_ig_media_id).first()
            s.update(status="published", published_at=utcnow().isoformat(timespec="seconds"), url=m.permalink if m else None, error=None)
            recut.save(s)
            if s.get("invite_by_hand"):
                activity.notify(db, "collab_invites", "نزل الريل، باقي دعوات الكولاب واللوكيشن من الإنستغرام",
                                f"{s['title']}: {'، '.join(s['invite_by_hand'])} · {s.get('place') or ''}", dedupe_key=f"collab_invites:{s['id']}")
        elif item.status in ("failed", "cancelled"):
            s.update(approved_at=None, goes_up_at=None, publish_item_id=None, error=item.error)
            recut.save(s)
