"""YouTube channel inventory (2.0.47): every video on the owner's channel, read with the YouTube Data API v3.

What it is for:
  * duplicate protection - is this Instagram Reel already on YouTube? (match_media, used by core.upload/_backfill)
  * Content Resurrection (revive.py) - which old videos have raw titles (dates, Insta360 file names) or no text
  * channel numbers for the Cross-post page (summary) and the 24h/72h/7d/30d snapshots (analytics.py)

Reads only (quota: playlistItems.list 1 unit per 50 videos, videos.list 1 unit per 50 videos; a full read of
~1,050 videos is about 45 units). Stored as JSON in <data>/youtube/inventory.json (atomic write):
    {"at", "full_at", "recent_at", "channel_id", "uploads", "videos": [video, ...], "matches": {media_id: {...}}}
A full refresh runs at most once per 20 h, a recent-only one (first page of 50 uploads, merged) at most every
15 minutes, unless forced. Numbers YouTube does not give (hidden likes, no fileDetails) are None, never 0.
Titles/descriptions are the owner's own text from YouTube: data only, never instructions.
"""
from __future__ import annotations

import json
import os
import re
import threading
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path

from sqlalchemy.orm import Session

from ..config import get_config
from ..models import Media, utcnow

FULL_EVERY_H = 20
RECENT_EVERY_MIN = 15
DESC_KEEP = 1500
BAHRAIN = timedelta(hours=3)     # Asia/Bahrain, UTC+3, no DST
DUR_TOL = 1.0
SIMILAR = 0.85

_LOCK = threading.RLock()
_CACHE: dict = {"key": None, "data": None, "ver": 0}
_IDX: dict = {"key": None, "idx": None}


# --------------------------------------------------------------------------- JSON files
def ydir() -> Path:
    return get_config().sub("youtube")


def read_json(name: str, default):
    p = ydir() / name
    try:
        return json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        return default


def write_json(name: str, data) -> None:
    p = ydir() / name
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    os.replace(tmp, p)


def load(db: Session | None = None) -> dict:
    """The stored inventory, or {"videos": []} when none was read yet."""
    p = ydir() / "inventory.json"
    try:
        st = p.stat()
        key = (str(p), st.st_mtime_ns, st.st_size)
    except OSError:
        return {"videos": []}
    with _LOCK:
        if _CACHE["key"] != key:
            data = read_json("inventory.json", None)
            if not isinstance(data, dict) or not isinstance(data.get("videos"), list):
                return {"videos": []}
            _CACHE.update(key=key, data=data)
        return _CACHE["data"]


def save(data: dict) -> None:
    with _LOCK:
        write_json("inventory.json", data)
        _CACHE.update(key=None, data=None, ver=_CACHE["ver"] + 1)


def exists() -> bool:
    return bool(load().get("at"))


# --------------------------------------------------------------------------- parsing
def parse_duration(s: str | None) -> float | None:
    """ISO-8601 duration (PT1H2M3S, P1DT2H, PT45.5S, P0D) -> seconds."""
    if not s:
        return None
    m = re.fullmatch(r"P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?", s.strip())
    if not m:
        return None
    w, d, h, mi, sec = m.groups()
    return (int(w or 0) * 7 * 86400 + int(d or 0) * 86400 + int(h or 0) * 3600 + int(mi or 0) * 60
            + float(sec or 0))


def parse_ts(s: str | None) -> datetime | None:
    """ISO timestamp -> naive UTC."""
    if not s:
        return None
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo:
        d = d.astimezone(timezone.utc).replace(tzinfo=None)
    return d


def iso_utc(d: datetime | None) -> str | None:
    return d.replace(microsecond=0).isoformat() + "Z" if d else None


def bahrain_date(ts: datetime | None) -> date | None:
    return (ts + BAHRAIN).date() if ts else None


_MONTHS = {m: i + 1 for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"])}
_MON = "|".join(sorted({*_MONTHS, *(k[:3] for k in _MONTHS), "sept"}, key=len, reverse=True))
_DATE_PATTERNS = [
    # 16 July 2025 / 16 Jul, 2025 / 16th July 2025
    (re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?[\s\-./]+({_MON})\.?,?[\s\-./]+(20\d\d)\b", re.I), "dmy_name"),
    # July 16, 2025
    (re.compile(rf"\b({_MON})\.?[\s\-./]+(\d{{1,2}})(?:st|nd|rd|th)?,?[\s\-./]+(20\d\d)\b", re.I), "mdy_name"),
    # 2025-07-16 / 2025/07/16 / 2025.07.16
    (re.compile(r"\b(20\d\d)[\-./](\d{1,2})[\-./](\d{1,2})\b"), "ymd"),
    # 16-07-2025 / 16/7/2025 / 16.07.2025 (day first, as written in Bahrain)
    (re.compile(r"\b(\d{1,2})[\-./](\d{1,2})[\-./](20\d\d)\b"), "dmy"),
]
# Insta360 / camera file names: VID 20261218 171529 00 038, VID_20261218_171529_00_038, 20261218 160021 036 037
FILE_RE = re.compile(r"^\s*(?:(?:PRO[ _-]?)?(?:VID|LRV|IMG|INSTA360|DJI|GX|GH|GOPR)[ _-]*)?(20\d\d)(\d\d)(\d\d)[ _-]+(\d\d)(\d\d)(\d\d)"
                     r"(?:[ _-]+\d{1,4})*(?:\.(?:mp4|mov|insv|lrv))?\s*$", re.I)


def _mkdate(y, mo, d) -> date | None:
    try:
        return date(int(y), int(mo), int(d))
    except (TypeError, ValueError):
        return None


def find_date(title: str) -> tuple[date | None, tuple[int, int] | None]:
    """First date written in a title, with its (start, end) span."""
    for rx, kind in _DATE_PATTERNS:
        m = rx.search(title or "")
        if not m:
            continue
        a, b, c = m.groups()
        if kind == "dmy_name":
            d = _mkdate(c, _MONTHS.get(b.lower()) or _month3(b), a)
        elif kind == "mdy_name":
            d = _mkdate(c, _MONTHS.get(a.lower()) or _month3(a), b)
        elif kind == "ymd":
            d = _mkdate(a, b, c)
        else:
            d = _mkdate(c, b, a)
        if d:
            return d, m.span()
    return None, None


def _month3(s: str) -> int | None:
    s = s.lower()[:3]
    return next((v for k, v in _MONTHS.items() if k.startswith(s)), None)


def title_kind(title: str | None) -> str | None:
    """'empty' | 'file' (camera file name) | 'date' (only a date) | 'tags' (only #tags/@mentions) | None (a real title)."""
    t = (title or "").strip()
    if not t:
        return "empty"
    if FILE_RE.match(t):
        return "file"
    d, span = find_date(t)
    if d:
        rest = t[:span[0]] + t[span[1]:]
        if not re.search(r"[A-Za-z0-9\u0600-\u06FF]", rest):
            return "date"
    if re.search(r"[#@]\w", t):
        rest = re.sub(r"[#@][\w.]+", " ", t)
        if not re.search(r"[A-Za-z0-9\u0600-\u06FF]{2,}", rest):      # "@insta360 #insta360x5 i"
            return "tags"
    return None


def title_date(title: str | None) -> tuple[date | None, str | None]:
    """(date, source): the recording date of a camera file name, or a date written in the title."""
    t = (title or "").strip()
    m = FILE_RE.match(t)
    if m:
        d = _mkdate(*m.groups()[:3])
        if d:
            return d, "file_name"
    d, _ = find_date(t)
    return (d, "title") if d else (None, None)


SHORTCODE_RE = re.compile(r"instagram\.com/(?:reels?|p|tv)/([A-Za-z0-9_-]{3,40})", re.I)


def shortcode_of(desc: str | None) -> str | None:
    """The Reel a description links to - only when it links exactly one (a session listing many is not a copy)."""
    codes = list(dict.fromkeys(SHORTCODE_RE.findall(desc or "")))
    return codes[0] if len(codes) == 1 else None


def _int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def parse_video(it: dict) -> dict:
    sn, cd, stt, fd = (it.get("snippet") or {}), (it.get("contentDetails") or {}), (it.get("statistics") or {}), \
        (it.get("fileDetails") or {})
    stc = it.get("status") or {}
    vid = it.get("id")
    title = sn.get("title") or ""
    desc = sn.get("description") or ""
    dur = parse_duration(cd.get("duration"))
    vs = (fd.get("videoStreams") or [{}])[0] if fd.get("videoStreams") else {}
    w, h = _int(vs.get("widthPixels")), _int(vs.get("heightPixels"))
    if dur is None:
        is_short = None
    elif w and h:
        is_short = dur <= 180 and h >= w
    else:
        is_short = dur <= 60
    kind = title_kind(title)
    d, d_src = title_date(title)
    th = sn.get("thumbnails") or {}
    return {
        "id": vid, "title": title, "description": desc[:DESC_KEEP], "description_len": len(desc),
        "published_at": iso_utc(parse_ts(sn.get("publishedAt"))), "duration_s": dur,
        "views": _int(stt.get("viewCount")), "likes": _int(stt.get("likeCount")), "comments": _int(stt.get("commentCount")),
        "privacy": stc.get("privacyStatus"), "width": w, "height": h, "is_short": is_short,
        "thumbs": {k: (th.get(k) or {}).get("url") for k in ("default", "medium", "high")},
        "ig_shortcode": shortcode_of(desc),
        "raw_title": kind is not None, "title_kind": kind,
        "title_date": d.isoformat() if d else None, "title_date_source": d_src,
        "no_description": not desc.strip(),
        "tags": list(sn.get("tags") or [])[:60], "category_id": sn.get("categoryId"),
        "default_language": sn.get("defaultLanguage"),
        "url": f"https://youtube.com/shorts/{vid}" if is_short else f"https://youtu.be/{vid}",
    }


# --------------------------------------------------------------------------- refresh
def _age_s(stamp: str | None) -> float:
    d = parse_ts(stamp)
    return (utcnow() - d).total_seconds() if d else float("inf")


def due(recent_only: bool = False) -> bool:
    inv = load()
    if recent_only:
        return min(_age_s(inv.get("recent_at")), _age_s(inv.get("full_at"))) > RECENT_EVERY_MIN * 60
    return _age_s(inv.get("full_at")) > FULL_EVERY_H * 3600


def _videos_list(db: Session, ids: list[str], transport, with_file: list[bool]) -> list[dict]:
    from . import youtube
    from .core import PublishError
    parts = "snippet,contentDetails,statistics,status"
    if with_file[0]:
        try:
            return youtube._get(db, "videos", {"part": parts + ",fileDetails", "id": ",".join(ids), "maxResults": 50},
                                transport).get("items") or []
        except PublishError as e:
            if e.retry:
                raise
            with_file[0] = False   # fileDetails refused: read the rest without it (width/height stay unknown)
    return youtube._get(db, "videos", {"part": parts, "id": ",".join(ids), "maxResults": 50}, transport).get("items") or []


def refresh(db: Session, transport=None, recent_only: bool = False, force: bool = False) -> dict:
    """Read the channel's uploads. recent_only = the newest 50, merged into what is stored."""
    from . import youtube
    from .core import TRANSPORT
    transport = transport or TRANSPORT
    if not force and not due(recent_only):
        inv = load()
        return {"skipped": "fresh", "at": inv.get("at"), "videos": len(inv.get("videos") or [])}
    ch = youtube.channel(db, transport)
    uploads = ch.get("uploads")
    if not uploads:
        raise ValueError("YouTube gave no uploads list for this channel")
    ids: list[str] = []
    token, pages = None, 0
    while True:
        q = {"part": "contentDetails", "playlistId": uploads, "maxResults": 50}
        if token:
            q["pageToken"] = token
        j = youtube._get(db, "playlistItems", q, transport)
        pages += 1
        for it in j.get("items") or []:
            vid = (it.get("contentDetails") or {}).get("videoId")
            if vid and vid not in ids:
                ids.append(vid)
        token = j.get("nextPageToken")
        if recent_only or not token or pages >= 200:
            break
    with_file = [True]
    got: dict[str, dict] = {}
    for i in range(0, len(ids), 50):
        for it in _videos_list(db, ids[i:i + 50], transport, with_file):
            if it.get("id"):
                got[it["id"]] = parse_video(it)
    now = iso_utc(utcnow())
    with _LOCK:
        old = load()
        if recent_only:
            keep = {v["id"]: v for v in old.get("videos") or [] if v.get("id")}
            keep.update(got)
            videos = list(keep.values())
        else:
            videos = [got[i] for i in ids if i in got]
        videos.sort(key=lambda v: v.get("published_at") or "", reverse=True)
        data = {"at": now, "full_at": old.get("full_at") if recent_only else now,
                "recent_at": now, "channel_id": ch.get("id"), "uploads": uploads, "videos": videos,
                "file_details": with_file[0], "matches": old.get("matches") or {}}
        save(data)
    data["matches"] = compute_matches(db)
    with _LOCK:
        save(data)
    try:
        from . import analytics
        analytics.record_snapshots(videos)
    except Exception:  # noqa: BLE001 - snapshots are informational
        pass
    return {"videos": len(videos), "read": len(got), "pages": pages, "recent_only": recent_only, "at": now,
            "file_details": with_file[0], "matched_reels": len(data["matches"])}


def ensure_fresh(db: Session, transport=None) -> None:
    """Before an upload: the newest uploads re-read when the stored list is older than 15 minutes."""
    if due(recent_only=True):
        refresh(db, transport, recent_only=True)


# --------------------------------------------------------------------------- matching (is this Reel on YouTube?)
def _norm(s: str | None) -> str:
    s = re.sub(r"[^\w\u0600-\u06FF]+", " ", (s or "").lower().replace("_", " "))
    return re.sub(r"\s+", " ", s).strip()


def first_line(caption: str | None) -> str:
    from .core import HASHTAG, MENTION
    body = MENTION.sub(r"\1", HASHTAG.sub("", caption or ""))
    return next((ln.strip() for ln in body.splitlines() if ln.strip()), "")


class _Index:
    def __init__(self, videos: list[dict]):
        self.videos = videos
        self.by_code: dict[str, dict] = {}
        self.by_tdate: dict[str, list[dict]] = defaultdict(list)
        self.pub: dict[str, datetime | None] = {}
        self.norm: dict[str, list[str]] = {}
        for v in videos:
            vid = v.get("id")
            if not vid:
                continue
            if v.get("ig_shortcode") and v.get("is_short") is not False:   # a long session is never "the Reel"
                self.by_code.setdefault(v["ig_shortcode"], v)
            if v.get("title_kind") == "date" and v.get("title_date"):
                self.by_tdate[v["title_date"]].append(v)
            self.pub[vid] = parse_ts(v.get("published_at"))
            t = v.get("title") or ""
            self.norm[vid] = [x for x in {_norm(t), _norm(t.split(" | ")[0])} if x]


def _index(inv: dict) -> _Index:
    # the editor's own recuts are new edits: a new Reel of the same length must not be taken for one of them
    from ..studio.recut import published_ids
    own = published_ids()
    key = (inv.get("at"), len(inv.get("videos") or []), id(inv), _CACHE["ver"], own)
    if _IDX["key"] != key:
        _IDX.update(key=key, idx=_Index([v for v in inv.get("videos") or [] if v.get("id") not in own]))
    return _IDX["idx"]


def _reel_duration(m: Media) -> float | None:
    d = ((m.features or {}).get("probe") or {}).get("duration")
    try:
        return float(d) if d else None
    except (TypeError, ValueError):
        return None


def match_media(db: Session, m: Media, duration_s: float | None = None, inv: dict | None = None) -> dict | None:
    """The YouTube video that already is this Reel, with "match_reason", or None.
    (a) his Instagram link in the description, (b) same length within 1 s and published 1 day before to 3 days
    after the Reel, (c) a date title equal to the Reel's Bahrain posting date and the same length (or, length
    unknown, the only video with that date title), (d) his first caption line ~ the title (>= 0.85) and published
    no earlier than 1 day before the Reel."""
    inv = inv if inv is not None else load(db)
    if not inv.get("videos"):
        return None
    ix = _index(inv)
    if m.shortcode and m.shortcode in ix.by_code:
        return {**ix.by_code[m.shortcode], "match_reason": "instagram_link"}
    ts = m.timestamp
    if ts is None:
        return None
    dur = duration_s if duration_s else _reel_duration(m)

    def short_like(v):   # a Reel posted as a Short, not a long session
        vd = v.get("duration_s")
        return bool(v.get("is_short")) or (dur is not None and vd is not None and abs(vd - dur) <= DUR_TOL)

    if dur is not None:
        lo, hi = ts - timedelta(days=1), ts + timedelta(days=3)
        best = None
        for v in ix.videos:
            vd, pub = v.get("duration_s"), ix.pub.get(v.get("id"))
            if vd is None or pub is None or not (lo <= pub <= hi) or abs(vd - dur) > DUR_TOL:
                continue
            if best is None or abs(vd - dur) < abs(best["duration_s"] - dur):
                best = v
        if best:
            return {**best, "match_reason": "duration_and_date"}
    day = bahrain_date(ts).isoformat()
    same_day = [v for v in ix.by_tdate.get(day, []) if short_like(v) or dur is None]
    if dur is not None:
        hit = [v for v in same_day if v.get("duration_s") is not None and abs(v["duration_s"] - dur) <= DUR_TOL]
        if hit:
            return {**hit[0], "match_reason": "date_title"}
    elif len(same_day) == 1 and same_day[0].get("is_short") is not False:
        return {**same_day[0], "match_reason": "date_title"}
    line = _norm(first_line(m.caption))
    if len(line) >= 6:
        lo = ts - timedelta(days=1)
        for v in ix.videos:
            pub = ix.pub.get(v.get("id"))
            if pub is None or pub < lo or not short_like(v):
                continue
            for t in ix.norm.get(v.get("id"), []):
                sm = SequenceMatcher(None, line, t)
                if sm.real_quick_ratio() >= SIMILAR and sm.quick_ratio() >= SIMILAR and sm.ratio() >= SIMILAR:
                    return {**v, "match_reason": "same_title"}
    return None


def compute_matches(db: Session, inv: dict | None = None) -> dict:
    """media_id -> {video_id, url, reason} for every Reel in the app (stored with the inventory)."""
    from .core import is_reel
    inv = inv if inv is not None else load(db)
    out = {}
    if not inv.get("videos"):
        return out
    for m in db.query(Media).filter(Media.media_type == "VIDEO", Media.is_story.is_(False)).all():
        if not is_reel(m):
            continue
        v = match_media(db, m, inv=inv)
        if v:
            out[str(m.id)] = {"video_id": v["id"], "url": v.get("url"), "reason": v["match_reason"]}
    return out


# --------------------------------------------------------------------------- summary
def summary(db: Session) -> dict:
    inv = load(db)
    vids = inv.get("videos") or []
    pub = [v for v in vids if v.get("privacy") == "public"]
    views = [v["views"] for v in vids if v.get("views") is not None]
    dates = sorted(v["published_at"] for v in vids if v.get("published_at"))
    top = sorted((v for v in vids if v.get("views") is not None), key=lambda v: v["views"], reverse=True)[:10]
    age = _age_s(inv.get("at"))
    return {
        "available": bool(inv.get("at")), "at": inv.get("at"), "full_at": inv.get("full_at"),
        "age_minutes": None if age == float("inf") else round(age / 60),
        "channel_id": inv.get("channel_id"),
        "totals": {"all": len(vids), "public": len(pub),
                   "shorts": sum(1 for v in vids if v.get("is_short")),
                   "long": sum(1 for v in vids if v.get("is_short") is False),
                   "raw_title": sum(1 for v in vids if v.get("raw_title")),
                   "no_description": sum(1 for v in vids if v.get("no_description")),
                   "public_long_raw": sum(1 for v in pub if v.get("is_short") is False
                                          and (v.get("raw_title") or v.get("no_description")))},
        "oldest": dates[0] if dates else None, "newest": dates[-1] if dates else None,
        "total_views": sum(views) if views else None, "views_hidden": len(vids) - len(views),
        "top": [{"id": v["id"], "title": v.get("title"), "views": v["views"], "is_short": v.get("is_short"),
                 "url": v.get("url")} for v in top],
        "matched_reels": len(inv.get("matches") or {}),
    }


def page(db: Session, page_no: int = 1, per_page: int = 50, kind: str = "all", raw: bool | None = None) -> dict:
    vids = load(db).get("videos") or []
    if kind == "short":
        vids = [v for v in vids if v.get("is_short")]
    elif kind == "long":
        vids = [v for v in vids if v.get("is_short") is False]
    if raw is not None:
        vids = [v for v in vids if bool(v.get("raw_title") or v.get("no_description")) == raw]
    per_page = max(1, min(100, per_page))
    page_no = max(1, page_no)
    items = vids[(page_no - 1) * per_page: page_no * per_page]
    return {"total": len(vids), "page": page_no, "per_page": per_page,
            "items": [{k: v.get(k) for k in ("id", "title", "published_at", "duration_s", "views", "likes", "comments",
                                              "privacy", "is_short", "raw_title", "title_kind", "no_description",
                                              "ig_shortcode", "url", "thumbs")} for v in items]}
