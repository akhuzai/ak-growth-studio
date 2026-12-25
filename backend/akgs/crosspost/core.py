"""Cross-post (2.0.46): the owner posts a Reel on Instagram himself; the app re-publishes it to his
YouTube channel (as a Short) and his TikTok, with no step from him.

Only official APIs:
  * the file comes from the Instagram Graph API (media_url of his own Reel), or from the matching original
    in his Library when it is the same cut (same length within 0.6 s, vertical) - better quality;
  * YouTube Data API v3 uploads it (youtube.py), TikTok's Content Posting API sends it to his TikTok inbox
    (tiktok.py), or his own Upload-Post account publishes it (uploadpost.py) if he connected one.

Flow: crosspost_scan (every 10 min) finds new Reels posted after the switch was turned on, at least
`delay` minutes old, and queues one crosspost_upload job per platform that is switched on.

State lives on the post: Media.features["crosspost"][platform] =
    {status, at, attempts, source, remote_id, url, error, note}
status: queued | held | uploading | processing | in_tiktok_inbox | published | failed | skipped
Idempotent: a platform in uploading/processing/in_tiktok_inbox/published is never uploaded again; jobs
dedupe on xpost:{media_id}:{platform}; an interrupted upload is looked up on the platform before any retry.

Reels that use Instagram's music library are held by default: Instagram gives no file for them through the
API, and that music is not licensed for YouTube/TikTok (they may mute or claim it).
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from .. import activity, settings
from ..config import get_config
from ..models import IGAccount, LocalAsset, Media, utcnow

PLATFORMS = ("youtube", "tiktok")
LABEL = {"youtube": "YouTube", "tiktok": "TikTok"}
DONE = {"published", "in_tiktok_inbox"}
BUSY = {"uploading", "processing"}
MAX_ATTEMPTS = 3
DURATION_TOLERANCE_S = 0.6
LOOKBACK_DAYS = 3          # the scan never reaches further back than this
STALE_UPLOAD_H = 2         # an 'uploading' state older than this was interrupted
TRANSPORT = None           # httpx transport for YouTube/TikTok/Upload-Post calls; tests inject a mock here

K_ENABLED = "publishing.crosspost_enabled"
K_SINCE = "publishing.crosspost_since"
K_YT = "publishing.crosspost_youtube"
K_TT = "publishing.crosspost_tiktok"
K_YT_VIA = "publishing.crosspost_youtube_via"       # youtube_api | upload_post
K_TT_VIA = "publishing.crosspost_tiktok_via"        # tiktok_app | upload_post
K_YT_PRIVACY = "publishing.crosspost_youtube_privacy"
K_TT_PRIVACY = "publishing.crosspost_tiktok_privacy"
K_TT_MODE = "publishing.crosspost_tiktok_mode"      # draft | direct (direct only through Upload-Post)
K_DELAY = "publishing.crosspost_delay_min"
K_MUSIC = "publishing.crosspost_music"              # hold | skip | post
K_TRIALS = "publishing.crosspost_include_trials"
K_UP_USER = "publishing.crosspost_uploadpost_user"
K_YT_CHANNEL = "publishing.crosspost_youtube_channel"
K_CHILD_HOLD = "publishing.crosspost_child_hold"   # off by the owner's choice: a possible child is only logged
K_BACKFILL = "publishing.crosspost_backfill_per_day"   # older Reels (most liked first) sent to YouTube each day
K_BACKFILL_DAY = "publishing.crosspost_backfill_day"
K_UPLOADS = "publishing.crosspost_youtube_uploads"     # this app's own YouTube uploads of the last days: [[id, utc]]
# His channel, 767 Shorts 2023-2026: a Short that went up after 10+ other videos of the same 24 h got a median of
# 6-12 views (142 Shorts); after 0-9 others about 430-570. So uploads are spread out and capped.
YT_DAY_HARD = 9            # nothing (new or pressed by him) goes up as the 10th+ video of 24 h: it waits
YT_DAY_OLD = 6             # older Reels / recuts only while the last 24 h had fewer than this
YT_GAP_MIN = 150           # minutes between an older Reel / recut and the upload before it
YT_HOURS_BH = (7, 20)      # older Reels / recuts only between these Bahrain hours
K_TT_ACCOUNT = "publishing.crosspost_tiktok_account"


class Gate(Exception):
    """Cannot run now (switch off, Autopilot off, not connected). The job waits, nothing is lost."""


class NoFile(Exception):
    pass


class NotConnected(Exception):
    pass


GONE = "This Reel no longer exists on Instagram (deleted or archived)"


class PublishError(Exception):
    def __init__(self, msg: str, *, retry: bool = False, delay_s: int = 900):
        super().__init__(msg)
        self.retry, self.delay_s = retry, delay_s


# --------------------------------------------------------------------------- settings helpers
def _since(db: Session) -> datetime | None:
    v = settings.get(db, K_SINCE)
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).replace("Z", "")).replace(tzinfo=None)
    except ValueError:
        return None


def delay_min(db: Session) -> int:
    try:
        return max(0, min(240, int(settings.get(db, K_DELAY) or 0)))
    except (TypeError, ValueError):
        return 15


def platform_on(db: Session, p: str) -> bool:
    return bool(settings.get(db, K_YT if p == "youtube" else K_TT))


def via(db: Session, p: str) -> str:
    if p == "youtube":
        return settings.get(db, K_YT_VIA) or "youtube_api"
    return settings.get(db, K_TT_VIA) or "tiktok_app"


def publisher(db: Session, p: str):
    from . import tiktok, uploadpost, youtube
    if via(db, p) == "upload_post":
        return uploadpost
    return youtube if p == "youtube" else tiktok


def connected(db: Session, p: str) -> bool:
    return publisher(db, p).connected(db)


def turn_on(db: Session, on: bool) -> None:
    """Switching on starts from now: only Reels posted after this moment are cross-posted automatically."""
    was = bool(settings.get(db, K_ENABLED))
    settings.set_(db, K_ENABLED, bool(on))
    if on and not was:
        settings.set_(db, K_SINCE, utcnow().isoformat(timespec="seconds"))


def gate(db: Session, p: str, *, manual: bool = False) -> None:
    if not manual:
        if not settings.get(db, "autopilot.enabled"):
            raise Gate("AUTOPILOT is OFF (emergency stop)")
        if not settings.get(db, K_ENABLED):
            raise Gate("Cross-post is off")
        if not platform_on(db, p):
            raise Gate(f"{LABEL[p]} cross-post is off")
    if not connected(db, p):
        raise Gate(f"{LABEL[p]} is not connected")


# --------------------------------------------------------------------------- state
def state(m: Media) -> dict:
    return dict((m.features or {}).get("crosspost") or {})


def get_ps(m: Media, p: str) -> dict:
    return dict(state(m).get(p) or {})


def set_ps(db: Session, m: Media, p: str, **kw) -> dict:
    feats = dict(m.features or {})
    xs = dict(feats.get("crosspost") or {})
    cur = dict(xs.get(p) or {})
    cur.update(kw)
    cur["at"] = utcnow().isoformat(timespec="seconds")
    xs[p] = cur
    feats["crosspost"] = xs
    m.features = feats
    db.flush()
    return cur


def _stale(ps: dict, hours: float) -> bool:
    try:
        return utcnow() - datetime.fromisoformat(ps.get("at", "")) > timedelta(hours=hours)
    except ValueError:
        return True


# --------------------------------------------------------------------------- what qualifies
def deleted(m: Media) -> bool:
    return bool((m.features or {}).get("deleted_on_instagram"))


def is_reel(m: Media) -> bool:
    return (m.media_type == "VIDEO" and not m.is_story
            and (m.media_product_type or "REELS") in ("REELS", "FEED"))


def eligible(db: Session, m: Media, now: datetime | None = None) -> tuple[bool, str]:
    now = now or utcnow()
    if not is_reel(m):
        return False, "not a Reel"
    if deleted(m):
        return False, "deleted on Instagram"
    if m.is_trial and not settings.get(db, K_TRIALS):
        return False, "trial reel"
    since = _since(db)
    if since is None or not m.timestamp or m.timestamp < since:
        return False, "posted before cross-post was turned on"
    if m.timestamp < now - timedelta(days=LOOKBACK_DAYS):
        return False, f"older than {LOOKBACK_DAYS} days"
    d = delay_min(db)
    if m.timestamp > now - timedelta(minutes=d):
        return False, f"waiting {d} min after posting"
    return True, ""


# --------------------------------------------------------------------------- captions
HASHTAG = re.compile(r"(?<![\w&])#([\w\u0600-\u06FF]+)")


def _username(db: Session, m: Media) -> str:
    acct = db.get(IGAccount, m.account_id) if m.account_id else None
    return (getattr(acct, "username", None) or "").strip()


# hashtags about gear/programs/reach say nothing about the video itself: kept in tags, never in the title
_NOT_TITLE_TAGS = {"insta360", "insta360x6", "insta360x5", "insta360x4", "insta360x3", "theghostmount", "ghostmount",
                   "risingtalents", "reels", "reel", "reelsinstagram", "explore", "explorepage", "viral", "fyp", "foryou",
                   "foryoupage", "trending", "instagood", "shorts", "youtubeshorts", "risingtalent", "insta360go",
                   "insta360x2", "insta360oner", "insta360ace", "akhuzai", "inruiep"}
K_META = "crosspost_meta"  # Media.features[K_META]["youtube"] = {"title", "description"} written by the owner/the team


MENTION = re.compile(r"(?<![\w.@])@([A-Za-z0-9_.]{2,30})")


# reach/feel hashtags: fine as tags, say nothing about which car it is
_GENERIC_TAGS = {"car", "cars", "carlife", "carlifestyle", "carsofinstagram", "instacars", "carporn", "carculture",
                 "supercarculture", "luxuryonwheels", "luxury", "supercar", "supercars", "hypercar", "amazingcars",
                 "carswithoutlimits", "automotive", "carlover", "carlovers", "carspotting", "speed", "fast", "love",
                 "fun", "trackbeast", "beast", "sound", "exhaust", "masha_allah", "mashallah"}
_BRANDS = ("porsche", "ferrari", "lamborghini", "nissan", "bmw", "audi", "mercedes", "amg", "toyota", "mclaren", "ford",
           "chevrolet", "dodge", "lexus", "honda", "mazda", "subaru", "mitsubishi", "bentley", "rollsroyce", "astonmartin",
           "maserati", "bugatti", "koenigsegg", "pagani", "corvette", "camaro", "mustang", "supra", "jeep", "cadillac",
           "genesis", "hyundai", "kia", "volkswagen", "tesla", "lotus", "skyline", "silvia")
_ACRONYMS = {"bmw", "amg", "jdm", "gt", "rs", "gts", "gtr", "svj", "sto", "evo", "sti", "trd", "mk4", "mk5", "v8", "v10",
             "v12", "awd", "rwd", "pov", "hp", "kmh"}
_FILLER = re.compile(r"ما\s*شاء\s*الله|ماشاءالله|تبارك\s*الله|masha'?\s*allah|mashallah", re.I)
_EMOJI = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")


def _pretty_tag(t: str) -> str:
    """#PorscheGT2rs -> 'Porsche GT2 RS', #BMWM2 -> 'BMW M2', #porschegt -> 'Porsche GT' (his hashtag, only readable)."""
    if re.search(r"[\u0600-\u06FF]", t):
        return t.replace("_", " ")
    s = t.replace("_", " ")
    if s.islower() or s.isupper():
        low = s.lower()
        s = next((b + " " + low[len(b):] for b in _BRANDS if low.startswith(b) and len(low) > len(b)), low)
    s = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s)
    s = re.sub(r"(?<=[0-9])(?=[A-Za-z]{2,})", " ", s)
    words = []
    for w in s.split():
        lw = w.lower()
        if lw in _ACRONYMS or re.fullmatch(r"[a-z]{1,3}[0-9]+[a-z]?|[a-z]{1,2}", lw):
            words.append(w.upper())
        else:
            words.append(w[:1].upper() + w[1:] if w.islower() else w)
    return " ".join(words)


def _fold(s: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))


def _title_words(tags: list[str], already: str, n: int = 2) -> list[str]:
    low = _fold(already)
    flat = low.replace(" ", "")
    out, seen = [], []
    for t in tags:
        k = _fold(t)
        if k in _NOT_TITLE_TAGS or k in _GENERIC_TAGS or len(k) < 3 or k in flat:
            continue
        if any(k in s or s in k for s in seen):          # PorscheGT2rs, PorscheGT2, GT2rs: one of them
            continue
        p = _pretty_tag(t)
        if all(w.lower() in low for w in p.split()):     # every word is already in the title
            continue
        out.append(p)
        seen.append(k)
        if len(out) == n:
            break
    return out


# YouTube child-safety warning on the channel (17 May 2026): anything that may show a child waits for the owner's eyes
_CHILD = re.compile(r"\b(kids?|child|children|toddler|bab(?:y|ies)|my (?:son|daughter|boy|girl)|little (?:boy|girl)|"
                    r"son'?s|daughter'?s)\b|طفل|أطفال|اطفال|ياهل|يهال|ولدي|بنتي|عيالي|بزر|ولدنا|بنتنا", re.I)


def child_hold(m: Media) -> str | None:
    hit = _CHILD.search(m.caption or "")
    if not hit:
        return None
    return (f"May show a child ('{hit.group(0)}'): the channel has a child-safety warning (May 2026), so this waits "
            f"for the owner to check it, then Post now")


def _weak(base: str) -> bool:
    """A first line with nothing to search for: only emojis, an @name or 'ma sha Allah'."""
    core = MENTION.sub("", _FILLER.sub("", base))
    return len(re.findall(r"[A-Za-z0-9\u0600-\u06FF]", core)) < 3


def captions(db: Session, m: Media) -> dict:
    """YouTube/TikTok text from the owner's own caption only (nothing invented). YouTube rules (team research,
    21 Dec): short title with the car/place from his own hashtags as words (no hashtags in the title), caption
    without the Instagram @-syntax, 3-5 hashtags incl. #Shorts, the Instagram link, 5-8 tags.
    An owner/team override in features["crosspost_meta"]["youtube"] wins."""
    cap = (m.caption or "").strip()
    tags = list(dict.fromkeys(t for t in HASHTAG.findall(cap)))[:15]
    body = MENTION.sub(r"\1", HASHTAG.sub("", cap)).replace("<", "").replace(">", "")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in body.splitlines()]
    body = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    first = next((ln for ln in lines if ln), "")
    base = first.strip(" -|·•")
    if len(base) > 70:
        base = base[:67].rstrip() + "..."
    if _weak(base):
        # nothing searchable in his first line: the car from a verified fact or his own hashtags, his emojis kept
        from ..comments.facts import facts_for_media
        f = facts_for_media(db, m)
        named = [v for v in (f.get("car"),) if v]
        words = named + [w for w in _title_words(tags, " ".join(named), 3) if w.lower() not in " ".join(named).lower()]
        emo = "".join(_EMOJI.findall(base)[:2])
        title = (" · ".join(words[:3]) + (f" {emo}" if emo else "")) if words else base
    else:
        words = _title_words(tags, base)
        title = f"{base} | {' · '.join(words)}" if words else base
    if not title:
        user = _username(db, m)
        title = f"@{user}" if user else "New Reel"
    keep = [t for t in tags if t.lower() not in _NOT_TITLE_TAGS][:4]
    hashline = " ".join(f"#{t}" for t in keep + ["Shorts"])
    desc = body + ("\n\n" if body else "") + hashline
    if m.permalink:
        desc += f"\n\nInstagram: {m.permalink}"
    out = {"title": title[:100], "youtube_description": desc.strip()[:4900], "tags": tags[:8],
           "tiktok": cap[:2200], "marker": m.shortcode or m.ig_media_id}
    over = ((m.features or {}).get(K_META) or {}).get("youtube") or {}
    if (over.get("title") or "").strip():
        out["title"] = over["title"].strip().replace("<", "").replace(">", "")[:100]
    if (over.get("description") or "").strip():
        d = over["description"].strip().replace("<", "").replace(">", "")
        if m.permalink and out["marker"] not in d:  # keep the Instagram link: it is how an interrupted upload is found
            d += f"\n\nInstagram: {m.permalink}"
        out["youtube_description"] = d[:4900]
    return out


def set_meta(db: Session, m: Media, title: str | None, description: str | None) -> dict:
    feats = dict(m.features or {})
    meta = dict(feats.get(K_META) or {})
    yt = dict(meta.get("youtube") or {})
    if title is not None:
        yt["title"] = title.strip()[:100]
    if description is not None:
        yt["description"] = description.strip()[:4900]
    meta["youtube"] = yt
    feats[K_META] = meta
    m.features = feats
    db.flush()
    return yt


# --------------------------------------------------------------------------- the file
def _probe_duration(path: Path) -> float | None:
    try:
        from ..media import probe as P
        return P.summarize_probe(P.ffprobe(path)).get("duration")
    except Exception:  # noqa: BLE001 - probing is best effort
        return None


def library_original(db: Session, m: Media) -> LocalAsset | None:
    if not m.local_asset_id:
        return None
    a = db.get(LocalAsset, m.local_asset_id)
    if not a or a.kind != "video" or a.status == "missing" or not Path(a.path).is_file():
        return None
    pr = a.probe or {}
    w, h = pr.get("width") or 0, pr.get("height") or 0
    if w and h and w > h * 1.05:  # landscape original of a vertical Reel = a different cut
        return None
    return a


def _fresh_media_url(db: Session, m: Media, client) -> str | None:
    fresh = m.media_url and m.media_url_fetched_at and utcnow() - m.media_url_fetched_at < timedelta(hours=6)
    if fresh:
        return m.media_url
    if client is None:
        from ..ig.account import client_for
        client = client_for(db)
    d = client.get_media(m.ig_media_id, fields="id,media_url,media_type,media_audio_type")
    m.media_url, m.media_url_fetched_at = d.get("media_url"), utcnow()
    if d.get("media_audio_type"):
        m.audio_type = d["media_audio_type"]
    db.flush()
    return m.media_url


def source_file(db: Session, m: Media, *, client=None, transport=None, allow_library_only: bool = False
                ) -> tuple[Path, str, str]:
    """(path, source, note). Prefers the Library original only when it is the same cut as the Reel."""
    from ..media.service import _download
    ig_path: Path | None = None
    if m.local_cache_path and Path(m.local_cache_path).is_file():
        ig_path = Path(m.local_cache_path)
    else:
        from ..ig.graph import GraphError
        try:
            url = _fresh_media_url(db, m, client)
        except GraphError as e:
            if re.search(r"does not exist|Unsupported get request", str(e), re.I):
                raise NoFile(GONE) from e
            raise PublishError(f"Instagram did not give the file right now ({e})", retry=True, delay_s=900) from e
        if url:
            ig_path = _download(url, get_config().sub("media_cache") / f"media_{m.id}.mp4", transport)
            m.local_cache_path = str(ig_path)
            db.flush()
    lib = library_original(db, m)
    if ig_path:
        ig_dur = ((m.features or {}).get("probe") or {}).get("duration") or _probe_duration(ig_path)
        lib_dur = (lib.probe or {}).get("duration") if lib else None
        if lib and ig_dur and lib_dur and abs(float(lib_dur) - float(ig_dur)) <= DURATION_TOLERANCE_S:
            return Path(lib.path), "library_original", f"your original file {lib.filename} (same cut, better quality)"
        return ig_path, "instagram_copy", "the file of the Reel from Instagram"
    if lib and allow_library_only:
        return Path(lib.path), "library_original", f"your original file {lib.filename} (Instagram gave no file)"
    raise NoFile("Instagram gives no file for this Reel through the API (Reels with Instagram music have none)"
                 + ("; your Library has a matching original - press Post to use it" if lib else ""))


# --------------------------------------------------------------------------- scan
def scan(db: Session) -> dict:
    if not settings.get(db, K_ENABLED):
        return {"skipped": "cross-post is off"}
    if _since(db) is None:
        settings.set_(db, K_SINCE, utcnow().isoformat(timespec="seconds"))
        return {"started": True}
    plats = [p for p in PLATFORMS if platform_on(db, p)]
    if not plats:
        return {"skipped": "no platform switched on"}
    from ..jobs.core import enqueue
    now = utcnow()
    lo = max(_since(db), now - timedelta(days=LOOKBACK_DAYS))
    hi = now - timedelta(minutes=delay_min(db))
    out = {"queued": 0, "held": 0, "skipped": 0, "rechecked": 0}
    rows = (db.query(Media).filter(Media.timestamp >= lo, Media.timestamp <= hi, Media.media_type == "VIDEO")
            .order_by(Media.timestamp).limit(60).all())
    for m in rows:
        ok, _why = eligible(db, m, now)
        if not ok:
            continue
        for p in plats:
            ps = get_ps(m, p)
            st = ps.get("status")
            if st in BUSY and _stale(ps, STALE_UPLOAD_H if st == "uploading" else 0.25):
                # interrupted upload or a platform still processing: look it up before anything else
                enqueue(db, "crosspost_upload", {"media_id": m.id, "platform": p}, priority=4,
                        dedupe_key=f"xpost:{m.id}:{p}", trigger="schedule")
                out["rechecked"] += 1
                continue
            if st:
                continue
            if (m.audio_type or "").upper() == "MUSIC":
                mode = settings.get(db, K_MUSIC) or "hold"
                if mode == "skip":
                    set_ps(db, m, p, status="skipped", note="uses Instagram music")
                    out["skipped"] += 1
                    continue
                if mode == "hold":
                    set_ps(db, m, p, status="held",
                           note="uses Instagram music: YouTube/TikTok may mute or claim it. Press Post to send it anyway, or Skip.")
                    activity.notify(db, "crosspost_held", f"{LABEL[p]}: a Reel is waiting for you",
                                    "It uses Instagram music. Open Cross-post to send it anyway or skip it.",
                                    level="info", ref={"media_id": m.id}, dedupe_key=f"xpost_held:{m.id}:{p}")
                    out["held"] += 1
                    continue
            set_ps(db, m, p, status="queued", attempts=int(ps.get("attempts") or 0))
            enqueue(db, "crosspost_upload", {"media_id": m.id, "platform": p}, priority=4,
                    dedupe_key=f"xpost:{m.id}:{p}", trigger="schedule")
            out["queued"] += 1
    out["backfill"] = _backfill(db, now)
    from .compile import schedule_tick; out["long_video"] = schedule_tick(db, now)  # noqa: E702 - long-video slots
    return out


def note_upload(db: Session, video_id: str | None, now: datetime | None = None) -> None:
    now = now or utcnow()
    rows = [r for r in (settings.get(db, K_UPLOADS) or []) if r[1] > (now - timedelta(days=3)).isoformat()]
    settings.set_(db, K_UPLOADS, rows + [[str(video_id or f"?{now.isoformat()}"), now.isoformat(timespec="seconds")]])


def recent_uploads(db: Session, now: datetime | None = None) -> list[datetime]:
    """When each video of the last 24 h went up on the channel (this app's and his own), oldest first.
    His long videos (own.py) take no place from the Shorts."""
    from . import inventory, own
    now = now or utcnow()
    long_ones = {r.get("id") for r in own.rows(db).values()}
    got: dict[str, datetime] = {}
    for v in inventory.load(db).get("videos") or []:
        t = inventory.parse_ts(v.get("published_at"))
        if t and v.get("privacy") in (None, "public"):
            got[v.get("id")] = t
    for vid, at in settings.get(db, K_UPLOADS) or []:
        got.setdefault(vid, datetime.fromisoformat(at))
    return sorted(t for vid, t in got.items() if vid not in long_ones and now - timedelta(hours=24) < t <= now)


def upload_room(db: Session, now: datetime | None = None, *, old: bool = True) -> bool:
    """May another video go up now without being buried? old=True: older Reels and recuts (stricter)."""
    now = now or utcnow()
    ups = recent_uploads(db, now)
    if not old:
        return len(ups) < YT_DAY_HARD
    hour = (now + timedelta(hours=3)).hour
    return (len(ups) < YT_DAY_OLD and YT_HOURS_BH[0] <= hour < YT_HOURS_BH[1]
            and (not ups or now - ups[-1] >= timedelta(minutes=YT_GAP_MIN)))


def _backfill(db: Session, now: datetime) -> int:
    """YouTube monetization push: each day also send N older Reels (most liked first) that are not on YouTube yet.
    Quiet uploads (subscribers are not notified); never deleted, trial, story or Instagram-music Reels."""
    try:
        per_day = max(0, min(20, int(settings.get(db, K_BACKFILL, 0) or 0)))
    except (TypeError, ValueError):
        per_day = 0
    if not per_day or not platform_on(db, "youtube") or not connected(db, "youtube"):
        return 0
    from ..jobs.core import enqueue
    today = now.date().isoformat()
    day = dict(settings.get(db, K_BACKFILL_DAY, {}) or {})
    used = int(day.get("n", 0)) if day.get("date") == today else 0
    if used >= per_day or not upload_room(db, now):
        return 0
    from ..studio import factory
    if factory.line_up(db):                        # new edits go first
        return 0
    room = 1                                       # one at a time, spread over the day
    since = _since(db) or now
    picked = 0
    from . import inventory
    data = inventory.load(db)
    if inventory._age_s(data.get("full_at")) > (inventory.FULL_EVERY_H + 6) * 3600:
        # 2.0.47: older Reels only go out once the whole channel was read (duplicate protection)
        enqueue(db, "youtube_inventory", {}, priority=4, dedupe_key="youtube_inventory:backfill", trigger="schedule")
        return 0
    from ..intel.perf import latest
    rows = db.query(Media).filter(Media.media_type == "VIDEO", Media.timestamp < since).limit(2000).all()
    rows = [m for m in rows if is_reel(m) and not m.is_trial and not deleted(m)
            and (m.audio_type or "").upper() != "MUSIC" and not get_ps(m, "youtube").get("status")]
    views = {m.id: latest(db, m.id, "views") for m in rows}   # most viewed on Instagram first (likes if no views)
    rows.sort(key=lambda m: views[m.id] if views[m.id] is not None else float(m.like_count or 0), reverse=True)
    for m in rows:
        if picked >= room:
            break
        dup = inventory.match_media(db, m, inv=data)
        if dup:   # marked once, so it is not checked again every day
            set_ps(db, m, "youtube", status="skipped", note=f"Already on YouTube: {dup.get('url')}",
                   existing_video_id=dup.get("id"), match_reason=dup.get("match_reason"))
            continue
        set_ps(db, m, "youtube", status="queued", attempts=0, backfill=True, note="older Reel (most liked first)")
        enqueue(db, "crosspost_upload", {"media_id": m.id, "platform": "youtube"}, priority=6,
                dedupe_key=f"xpost:{m.id}:youtube", trigger="schedule")
        picked += 1
    if picked:
        settings.set_(db, K_BACKFILL_DAY, {"date": today, "n": used + picked})
    return picked


def already_on_youtube(db: Session, m: Media, path: Path, transport=None) -> dict | None:
    """2.0.47: the channel's video that already is this Reel (inventory.match_media), or None. Once the channel
    was read (youtube_inventory job), the newest uploads are read again first when that list is over 15 min old;
    if YouTube cannot be read then, the upload waits instead of risking a second copy."""
    from . import inventory, youtube
    if inventory.exists() and youtube.connected(db):
        try:
            inventory.ensure_fresh(db, transport)
        except NotConnected as e:
            raise Gate(str(e)) from e
        except (PublishError, ValueError) as e:
            raise PublishError(f"Could not check your YouTube channel for this Reel ({e}); trying again later",
                               retry=True, delay_s=1800) from e
    dur = ((m.features or {}).get("probe") or {}).get("duration") or _probe_duration(path)
    return inventory.match_media(db, m, dur)


def _yt_extra(db: Session) -> dict:
    """2.0.47: channel inventory summary and approximate YouTube Partner Program progress for overview()."""
    from . import analytics, inventory
    out = {}
    for key, fn in (("inventory", inventory.summary), ("ypp", analytics.ypp)):
        try:
            out[key] = fn(db)
        except Exception as e:  # noqa: BLE001 - the page must load even if a file is unreadable
            out[key] = {"available": False, "reason": str(e)[:200]}
    return out


# --------------------------------------------------------------------------- upload
def upload(db: Session, media_id: int, p: str, *, force: bool = False, client=None, transport=None) -> dict:
    transport = transport or TRANSPORT
    m = db.get(Media, media_id)
    if not m:
        return {"skipped": "post not found"}
    if deleted(m) and get_ps(m, p).get("status") not in DONE:
        set_ps(db, m, p, status="skipped", note=GONE, error=None)
        return {"skipped": GONE}
    ps = get_ps(m, p)
    st = ps.get("status")
    pub = publisher(db, p)
    if st in DONE:
        return {"already": st, "url": ps.get("url")}
    if st in ("held", "skipped") and not force:
        return {st: ps.get("note")}
    if st in BUSY:
        found = pub.check(db, m, ps, platform=p, transport=transport)
        if found:
            set_ps(db, m, p, **found)
            if found.get("status") in DONE:
                _log_done(db, m, p, found)
            return found
        if st == "processing" or (st == "uploading" and not _stale(ps, STALE_UPLOAD_H)):
            return {"busy": st}
    if p == "youtube" and not force and not upload_room(db, old=False):      # force: he asked for this one himself
        why = f"waiting: {YT_DAY_HARD} videos went up in the last 24 h, one more would get almost no views"
        set_ps(db, m, p, status="queued", note=why)
        raise Gate(why)
    attempts = int(ps.get("attempts") or 0) + 1
    if attempts > MAX_ATTEMPTS and not force:
        set_ps(db, m, p, status="failed", error=ps.get("error") or "too many attempts")
        return {"failed": "too many attempts"}
    why = None if force else child_hold(m)
    if why and settings.get(db, K_CHILD_HOLD, False):
        set_ps(db, m, p, status="held", note=why, error=None)
        activity.log(db, "crossposter", f"{LABEL[p]}: held for the owner (child safety)", "ok",
                     evidence={"media_id": m.id, "permalink": m.permalink})
        return {"held": why}
    if why:  # the owner chose to upload everything: kept on record only
        activity.log(db, "crossposter", f"{LABEL[p]}: caption may show a child - uploaded by the owner's rule", "ok",
                     evidence={"media_id": m.id, "permalink": m.permalink})
    try:
        path, source, src_note = source_file(db, m, client=client, transport=transport, allow_library_only=force)
    except NoFile as e:
        if str(e) == GONE:
            set_ps(db, m, p, status="skipped", note=GONE, error=None, attempts=attempts)
            return {"skipped": GONE}
        set_ps(db, m, p, status="held" if "Library" in str(e) else "failed", error=str(e), attempts=attempts)
        activity.log(db, "crossposter", f"{LABEL[p]}: no file for the Reel", "failed", error=str(e),
                     evidence={"media_id": m.id, "permalink": m.permalink})
        return {"failed": str(e)}
    if p == "youtube":   # 2.0.47 duplicate protection: never upload a Reel that already is on the channel
        dup = already_on_youtube(db, m, path, transport)
        if dup:
            set_ps(db, m, p, status="skipped", note=f"Already on YouTube: {dup.get('url')}", existing_video_id=dup.get("id"),
                   match_reason=dup.get("match_reason"), error=None, attempts=attempts - 1)
            activity.log(db, "crossposter", "Reel already on YouTube - not uploaded again", "ok", result=dup.get("url"),
                         evidence={"media_id": m.id, "video_id": dup.get("id"), "reason": dup.get("match_reason")})
            return {"skipped": f"Already on YouTube: {dup.get('url')}", "existing_video_id": dup.get("id")}
        from ..studio import dupes
        same = None if force else dupes.on_youtube(db, m, path)   # another Reel with the same footage (he can still press Post)
        if same:
            note = f"Same footage as a video already on YouTube ({same['seconds']:.0f} of {same['length']:.0f} s): {same['url']}"
            set_ps(db, m, p, status="skipped", note=note, same_as=same["media_id"], error=None, attempts=attempts - 1)
            activity.log(db, "crossposter", "Same footage already on YouTube - not uploaded", "ok", result=same["url"],
                         evidence={"media_id": m.id, **same})
            return {"skipped": note}
    caps = captions(db, m)
    set_ps(db, m, p, status="uploading", attempts=attempts, source=source, error=None, note=src_note)
    db.commit()  # the 'uploading' mark must survive a crash mid-upload (idempotency)
    try:
        caps["notify"] = not (force or ps.get("backfill"))  # older Reels go out quietly; new Reels notify
        res = pub.publish(db, m, path, caps, platform=p, transport=transport)
    except NotConnected as e:
        set_ps(db, m, p, status="queued", error=str(e), attempts=attempts - 1)
        activity.notify(db, "crosspost_disconnected", f"{LABEL[p]} needs reconnecting", str(e), level="warning",
                        dedupe_key=f"xpost_disc:{p}")
        raise Gate(str(e)) from e
    except PublishError as e:
        final = not e.retry or attempts >= MAX_ATTEMPTS
        set_ps(db, m, p, status="failed" if final else "queued", error=str(e)[:500])
        activity.log(db, "crossposter", f"{LABEL[p]} upload failed", "failed", error=str(e)[:500],
                     source=via(db, p), evidence={"media_id": m.id, "attempt": attempts}, external_write=True)
        if final:
            activity.notify(db, "crosspost_failed", f"{LABEL[p]}: a Reel could not be posted", str(e)[:200],
                            level="warning", ref={"media_id": m.id}, dedupe_key=f"xpost_fail:{m.id}:{p}")
        db.commit()
        if not final:
            raise
        return {"failed": str(e)}
    cur = set_ps(db, m, p, status=res.get("status", "published"), remote_id=res.get("id"), url=res.get("url"),
                 note=res.get("note") or src_note, error=None, title=caps["title"],
                 meta_sig=f"{caps['title']}\x00{caps['youtube_description']}" if p == "youtube" else None)
    if cur["status"] in DONE:
        _log_done(db, m, p, cur)
    else:
        activity.log(db, "crossposter", f"{LABEL[p]}: sent, waiting for the platform", "ok", source=via(db, p),
                     evidence={"media_id": m.id, "remote_id": res.get("id")}, external_write=True)
    return cur


def _log_done(db: Session, m: Media, p: str, cur: dict) -> None:
    what = "sent to your TikTok inbox - open TikTok and press Post" if cur.get("status") == "in_tiktok_inbox" \
        else f"posted on {LABEL[p]}"
    activity.log(db, "crossposter", f"Reel {what}", "ok", source=via(db, p), result=cur.get("url"),
                 evidence={"media_id": m.id, "permalink": m.permalink, "remote_id": cur.get("remote_id"),
                           "file": cur.get("source")}, external_write=True)
    if cur.get("status") == "in_tiktok_inbox":
        activity.notify(db, "crosspost_tiktok_inbox", "TikTok: your Reel is in the TikTok inbox",
                        "Open TikTok, tap the notification and press Post.", level="info",
                        ref={"media_id": m.id}, dedupe_key=f"xpost_inbox:{m.id}")


# --------------------------------------------------------------------------- owner actions
def send_now(db: Session, media_id: int, p: str) -> dict:
    """The owner pressed Post on one Reel (also older ones, held ones and failed ones)."""
    from ..jobs.core import enqueue
    m = db.get(Media, media_id)
    if not m or not is_reel(m):
        raise ValueError("Not a Reel")
    if deleted(m):
        raise ValueError(GONE)
    ps = get_ps(m, p)
    if ps.get("status") in DONE or ps.get("status") in BUSY:
        return {"already": ps.get("status"), "url": ps.get("url")}
    set_ps(db, m, p, status="queued", attempts=0, error=None, note="you pressed Post")
    enqueue(db, "crosspost_upload", {"media_id": m.id, "platform": p, "force": True}, priority=3,
            dedupe_key=f"xpost:{m.id}:{p}", trigger="owner")
    return {"queued": True}


def skip(db: Session, media_id: int, p: str) -> dict:
    m = db.get(Media, media_id)
    if not m:
        raise ValueError("Post not found")
    if get_ps(m, p).get("status") in DONE:
        return {"already": True}
    set_ps(db, m, p, status="skipped", note="you skipped it")
    return {"skipped": True}


def item(db: Session, m: Media) -> dict:
    from ..api.deps import iso
    ok, why = eligible(db, m)
    return {"id": m.id, "caption": (m.caption or "")[:200], "permalink": m.permalink, "thumbnail_url": m.thumbnail_url,
            "timestamp": iso(m.timestamp), "music": (m.audio_type or "").upper() == "MUSIC", "trial": bool(m.is_trial),
            "deleted": deleted(m),
            "has_library_original": library_original(db, m) is not None, "auto": ok, "why_not_auto": why,
            "platforms": {p: get_ps(m, p) for p in PLATFORMS}}


def overview(db: Session) -> dict:
    from . import tiktok, uploadpost, youtube
    rows = (db.query(Media).filter(Media.media_type == "VIDEO", Media.is_story.is_(False))
            .order_by(Media.timestamp.desc()).limit(25).all())
    items = [item(db, m) for m in rows if is_reel(m)]
    counts: dict[str, dict[str, int]] = {p: {} for p in PLATFORMS}
    for it in items:
        for p in PLATFORMS:
            s = it["platforms"][p].get("status") or "none"
            counts[p][s] = counts[p].get(s, 0) + 1
    since = _since(db)
    return {
        "enabled": bool(settings.get(db, K_ENABLED)), "since": since.isoformat() if since else None,
        "autopilot": bool(settings.get(db, "autopilot.enabled")),
        "settings": {k.split(".", 1)[1]: settings.get(db, k) for k in (
            K_YT, K_TT, K_YT_VIA, K_TT_VIA, K_YT_PRIVACY, K_TT_PRIVACY, K_TT_MODE, K_DELAY, K_MUSIC, K_TRIALS, K_UP_USER, K_BACKFILL)},
        "youtube": youtube.status(db), "tiktok": tiktok.status(db), "upload_post": uploadpost.status(db),
        "compilations": list(settings.get(db, "publishing.crosspost_compilations", []) or [])[:3],
        "items": items, "counts": counts,
        **_yt_extra(db),
        "pacing": {"last_24h": len(recent_uploads(db)), "hard_cap": YT_DAY_HARD, "older_cap": YT_DAY_OLD,
                   "gap_minutes": YT_GAP_MIN, "hours_bh": list(YT_HOURS_BH)},
    }


# --------------------------------------------------------------------------- fix metadata of Shorts already posted
def refresh_youtube_meta(db: Session, limit: int = 25, transport=None) -> dict:
    """Re-apply titles/descriptions (current rules + owner/team overrides) to Shorts already on YouTube.
    Only videos whose text changed are touched; each costs one videos.update."""
    from . import youtube
    transport = transport or TRANSPORT
    done, same, failed = 0, 0, []
    rows = (db.query(Media).filter(Media.media_type == "VIDEO").order_by(Media.timestamp.desc()).limit(600).all())
    for m in rows:
        ps = get_ps(m, "youtube")
        if ps.get("status") != "published" or not ps.get("remote_id"):
            continue
        caps = captions(db, m)
        sig = f"{caps['title']}\x00{caps['youtube_description']}"
        if ps.get("meta_sig") == sig:
            same += 1
            continue
        if done >= limit:
            break
        try:
            youtube.update_meta(db, ps["remote_id"], caps, transport=transport)
        except NotConnected:
            raise
        except PublishError as e:
            failed.append({"media_id": m.id, "error": str(e)[:200]})
            if e.retry:
                break
            continue
        set_ps(db, m, "youtube", meta_sig=sig, title=caps["title"])
        done += 1
    left = sum(1 for m in rows if get_ps(m, "youtube").get("status") == "published"
               and get_ps(m, "youtube").get("meta_sig") != f"{captions(db, m)['title']}\x00{captions(db, m)['youtube_description']}")
    if done:
        activity.log(db, "crossposter", f"Updated the titles of {done} YouTube Shorts", "ok", source="youtube_api",
                     evidence={"updated": done, "left": left, "failed": failed[:5]}, external_write=True)
    return {"updated": done, "unchanged": same, "left": left, "failed": failed}
