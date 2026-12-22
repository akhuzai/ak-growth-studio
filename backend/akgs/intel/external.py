"""External intelligence from authorized sources: trend feeds, event calendars, official
Business Discovery (competitors), Instagram Audio API, sponsorship detection and reports.

No scraping. Feeds are owner-configured RSS/Atom/ICS URLs; Instagram data comes from the
official Graph API only.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import httpx
from defusedxml import ElementTree as ET
from sqlalchemy.orm import Session

from .. import activity, settings
from ..config import get_config
from ..ig.account import active_account, cap_ok, client_for, set_cap
from ..ig.graph import GraphError
from ..models import Competitor, EventItem, Media, RequestCluster, Sponsor, TrendItem, utcnow
from . import perf

TRANSPORT: httpx.BaseTransport | None = None
MAX_FEED_BYTES = 3 * 1024 * 1024
AUTO_TERMS = re.compile(r"\b(car|cars|auto|motor|motorsport|drift|drag|race|racing|track|circuit|gt|f1|formula|rally|jdm|"
                        r"supercar|porsche|ferrari|lamborghini|nissan|toyota|bmw|mercedes|audi|camera|insta360|reel|video|"
                        r"bahrain|bic|sakhir)\b|سيار|سباق|حلب|البحرين", re.I)


def _fetch(url: str) -> bytes:
    if not url.lower().startswith(("https://", "http://")):
        raise ValueError("only http(s) feeds are supported")
    with httpx.Client(transport=TRANSPORT, timeout=20, follow_redirects=True,
                      headers={"User-Agent": "AKGrowthStudio/2.0 (+feed reader)"}) as http:
        r = http.get(url)
        r.raise_for_status()
        if len(r.content) > MAX_FEED_BYTES:
            raise ValueError("feed too large")
        return r.content


def _date(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return parsedate_to_datetime(s).astimezone(timezone.utc).replace(tzinfo=None)
    except (TypeError, ValueError):
        try:
            return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc).replace(tzinfo=None)
        except ValueError:
            return None


def parse_feed(raw: bytes) -> list[dict]:
    root = ET.fromstring(raw)
    items = []
    for it in root.iter():
        tag = it.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        get = lambda name: next((c for c in it if c.tag.split("}")[-1] == name), None)  # noqa: E731
        title = (get("title").text or "").strip() if get("title") is not None else ""
        link_el = get("link")
        link = (link_el.get("href") or link_el.text) if link_el is not None else None
        first = lambda *names: next((e for e in map(get, names) if e is not None), None)  # noqa: E731 - an element without children is falsy
        pub = first("pubDate", "published", "updated")
        desc = first("description", "summary")
        items.append({"title": title[:500], "url": (link or "").strip() or None, "published": _date(pub.text if pub is not None else None),
                      "summary": re.sub("<[^>]+>", "", (desc.text or "") if desc is not None else "")[:600]})
    return items


def trends_refresh(db: Session) -> dict:
    srcs = settings.get(db, "trends.sources") or []
    added, errors = 0, []
    for s in srcs:
        try:
            for it in parse_feed(_fetch(s["url"])):
                if not it["title"] or not AUTO_TERMS.search(it["title"] + " " + it["summary"]):
                    continue
                if db.query(TrendItem.id).filter_by(source=s.get("name") or s["url"], title=it["title"]).first():
                    continue
                db.add(TrendItem(source=s.get("name") or s["url"], title=it["title"], url=it["url"],
                                 published_at=it["published"], summary=it["summary"], kind="article"))
                added += 1
        except Exception as e:  # noqa: BLE001
            errors.append(f"{s.get('name') or s.get('url')}: {e}")
    db.flush()
    return {"added": added, "errors": errors, "sources": len(srcs)}


def audio_trends(db: Session) -> dict:
    """Instagram Audio API (June 2026, Facebook Login). Records licensing type; never auto-attaches audio."""
    acct = active_account(db)
    if not acct or acct.login_type != "facebook":
        set_cap(db, "audio_api", "unavailable", "Requires Instagram API with Facebook Login")
        return {"skipped": "audio api unavailable"}
    client = client_for(db, acct)
    n = 0
    for atype in ("original_sound", "music"):
        try:
            body = client.search_audio(acct.ig_user_id, atype)
        except GraphError as e:
            set_cap(db, "audio_api", "requires_app_review" if e.kind == "permission" else "unavailable", f"probe: {e}")
            return {"error": str(e)}
        for a in body.get("data", [])[:25]:
            title = a.get("title") or a.get("name") or a.get("id")
            if not title or db.query(TrendItem.id).filter_by(source="instagram_audio_api", title=str(title)).first():
                continue
            lic = "original_sound" if atype == "original_sound" else "licensed_music (commercial use may be restricted)"
            db.add(TrendItem(source="instagram_audio_api", kind="audio", title=str(title)[:500],
                             data={"audio_id": a.get("id"), "type": atype, "licensing": lic, "raw": a}))
            n += 1
    set_cap(db, "audio_api", "authorized", "Audio search returned data")
    return {"audio": n}


# --------------------------------------------------------------------------- events
def parse_ics(raw: str) -> list[dict]:
    raw = re.sub(r"\r?\n[ \t]", "", raw)  # unfold
    events, cur = [], None
    for line in raw.splitlines():
        if line == "BEGIN:VEVENT":
            cur = {}
        elif line == "END:VEVENT" and cur is not None:
            events.append(cur)
            cur = None
        elif cur is not None and ":" in line:
            k, v = line.split(":", 1)
            cur[k.split(";")[0].upper()] = v.strip()

    def dt(v):
        if not v:
            return None
        v = v.rstrip("Z")
        for f in ("%Y%m%dT%H%M%S", "%Y%m%d"):
            try:
                return datetime.strptime(v, f)
            except ValueError:
                continue
        return None
    return [{"uid": e.get("UID") or f"{e.get('SUMMARY')}-{e.get('DTSTART')}", "title": e.get("SUMMARY", "Event"),
             "start": dt(e.get("DTSTART")), "end": dt(e.get("DTEND")), "location": e.get("LOCATION"), "url": e.get("URL")}
            for e in events]


def events_refresh(db: Session) -> dict:
    added = 0
    errors = []
    for s in settings.get(db, "events.sources") or []:
        try:
            raw = _fetch(s["url"])
            evs = parse_ics(raw.decode("utf-8", "ignore")) if b"BEGIN:VCALENDAR" in raw[:2000] else [
                {"uid": i["url"] or i["title"], "title": i["title"], "start": i["published"], "end": None, "location": None,
                 "url": i["url"]} for i in parse_feed(raw)]
            for e in evs:
                if db.query(EventItem.id).filter_by(uid=e["uid"][:300]).first():
                    continue
                db.add(EventItem(source=s.get("name") or s["url"], uid=e["uid"][:300], title=e["title"][:400], start=e["start"],
                                 end=e["end"], location=e["location"], url=e["url"]))
                added += 1
        except Exception as e:  # noqa: BLE001
            errors.append(f"{s.get('name')}: {e}")
    db.flush()
    for ev in db.query(EventItem).filter(EventItem.start >= utcnow(), EventItem.start <= utcnow() + timedelta(days=10),
                                         EventItem.shooting_plan.is_(None)):
        ev.shooting_plan = shooting_plan(db, ev)
    return {"added": added, "errors": errors}


def shooting_plan(db: Session, ev: EventItem) -> dict:
    t = (ev.title or "").lower()
    kind = "drag" if re.search(r"drag|1/4|تسارع", t) else "drift" if "drift" in t else "track" if re.search(r"track|open|circuit|lap", t) else "meet"
    reqs = [r.key for r in db.query(RequestCluster).filter_by(genuine=True).limit(5)]
    shots = {
        "drag": ["Launch from the side at the tree (authorised area only)", "Rear 3/4 tracking as it leaves", "Exhaust/turbo close-up audio in pits",
                 "Timing board reveal (only show real results)", "Driver prep BTS"],
        "drift": ["Low-angle entry from behind the barrier", "Smoke pass at shutter 1/50 for blur", "Tyre change BTS", "Crowd reaction"],
        "track": ["Pit lane rolling shot", "Insta360 on-car POV (mount checked by team)", "Corner exit pan from marshal-approved spot",
                  "Engine bay detail + idle sound", "Golden hour static portraits"],
        "meet": ["Walk-around details", "Night lights cinematic", "Owner interview (with consent)", "Start-up sound clips"],
    }[kind]
    return {"kind": kind, "shot_list": shots,
            "equipment": ["Insta360 (verify which body you bring)", "spare batteries x3", "ND filters", "mount + safety tether",
                          "lav/recorder for engine audio", "lens cloth", "SD cards formatted"],
            "audio_ideas": ["Clean idle + rev for an original-sound Reel", "Fly-by doppler pass", "Turbo flutter close-up"],
            "reel_concepts": [f"{kind} highlights in 7-10s", "POV + reaction split", "BTS: how this shot was filmed"],
            "safety": "Film only from authorised positions; follow marshal/track instructions; never public-road driving.",
            "requests_considered": reqs}


# --------------------------------------------------------------------------- competitors
def competitors_refresh(db: Session) -> dict:
    acct = active_account(db)
    if not acct or acct.login_type != "facebook":
        set_cap(db, "business_discovery", "unavailable", "Requires Instagram API with Facebook Login")
        return {"skipped": "business discovery unavailable"}
    from ..office.research import outliers
    client = client_for(db, acct)
    done = 0
    for c in db.query(Competitor).all():
        try:
            bd = client.business_discovery(acct.ig_user_id, c.username).get("business_discovery", {})
        except GraphError as e:
            c.status = f"unavailable: {e.kind}"
            if e.kind == "permission":
                set_cap(db, "business_discovery", "requires_permission", f"probe: {e}")
            continue
        media = (bd.get("media") or {}).get("data", [])
        ts = [m.get("timestamp") for m in media if m.get("timestamp")]
        days = None
        if len(ts) >= 2:
            d0 = datetime.fromisoformat(ts[-1].replace("+0000", "+00:00"))
            d1 = datetime.fromisoformat(ts[0].replace("+0000", "+00:00"))
            days = max(1, (d1 - d0).days)
        reels = [m for m in media if m.get("media_product_type") == "REELS"]
        likes = [m.get("like_count") for m in media if m.get("like_count") is not None]
        tags = {}
        for m in media:
            for h in re.findall(r"#(\w+)", m.get("caption") or ""):
                tags[h.lower()] = tags.get(h.lower(), 0) + 1
        c.data = {"followers": bd.get("followers_count"), "media_count": bd.get("media_count"),
                  "posts_per_week": round(len(media) / days * 7, 1) if days else None,
                  "reels_share": round(len(reels) / len(media), 2) if media else None,
                  "median_visible_likes": sorted(likes)[len(likes) // 2] if likes else None,
                  "outliers": outliers(media),
                  "top_hashtags": sorted(tags, key=lambda k: -tags[k])[:10], "sample_size": len(media),
                  "source": "Instagram Business Discovery API (public professional accounts only)"}
        c.status, c.last_checked = "ok", utcnow()
        done += 1
    if done:
        set_cap(db, "business_discovery", "authorized", "business_discovery returned data")
    return {"checked": done}


# --------------------------------------------------------------------------- sponsors + reports
def sponsor_scan(db: Session) -> dict:
    """Detect owner-registered brand handles/tags in published captions (never invents relationships)."""
    sponsors = db.query(Sponsor).filter(Sponsor.verified_by_owner.is_(True)).all()
    hits = 0
    for m in db.query(Media).filter(Media.caption.isnot(None)):
        cap = (m.caption or "").lower()
        tags = dict(m.tags or {})
        found = []
        for s in sponsors:
            needles = [x.lower() for x in ([f"@{s.ig_username}"] if s.ig_username else []) + list(s.required_tags or [])]
            if needles and any(n in cap for n in needles):
                found.append(s.id)
        if found:
            tags["sponsors"] = {"value": found, "source": "caption match to owner-registered brand", "verified": True}
            m.tags = tags
            hits += 1
    return {"posts_with_brand_tags": hits}


def sponsor_report(db: Session, sponsor_id: int, fmt: str = "csv") -> Path:
    s = db.get(Sponsor, sponsor_id)
    if not s:
        raise ValueError("sponsor not found")
    rows = []
    for m in db.query(Media).all():
        sp = ((m.tags or {}).get("sponsors") or {}).get("value") or []
        if s.id not in sp:
            continue
        rec = {"permalink": m.permalink, "published": m.timestamp.isoformat() if m.timestamp else "", "type": m.media_product_type}
        for metric in ("views", "reach", "likes", "comments", "shares", "saved"):
            v = perf.latest(db, m.id, metric)
            rec[metric] = "N/A" if v is None else int(v)
        rows.append(rec)
    out_dir = get_config().sub("reports")
    stamp = utcnow().strftime("%Y%m%d-%H%M")
    safe = re.sub(r"[^\w-]+", "_", s.brand)[:40]
    if fmt == "csv":
        p = out_dir / f"sponsor_{safe}_{stamp}.csv"
        buf = io.StringIO()
        fields = ["permalink", "published", "type", "views", "reach", "likes", "comments", "shares", "saved"]
        w = csv.DictWriter(buf, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow(r)
        p.write_text(buf.getvalue(), "utf-8")
        return p
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from reportlab.lib import colors
    p = out_dir / f"sponsor_{safe}_{stamp}.pdf"
    doc = SimpleDocTemplate(str(p), pagesize=A4)
    st = getSampleStyleSheet()
    story = [Paragraph(f"Campaign report - {s.brand}", st["Title"]),
             Paragraph(f"Campaign: {s.campaign or '-'} | Generated {utcnow():%Y-%m-%d %H:%M} UTC", st["Normal"]),
             Paragraph("Source: Instagram Graph API insights (latest snapshot per post). N/A = not provided by Instagram.", st["Italic"]),
             Spacer(1, 12)]
    data = [["Published", "Type", "Views", "Reach", "Likes", "Comments", "Shares", "Saves"]] + \
           [[r["published"][:10], r["type"] or "", r["views"], r["reach"], r["likes"], r["comments"], r["shares"], r["saved"]] for r in rows]
    t = Table(data, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E52545")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                           ("GRID", (0, 0), (-1, -1), 0.25, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 8)]))
    story.append(t if rows else Paragraph("No posts carrying this brand's registered tags were found.", st["Normal"]))
    doc.build(story)
    return p


def monthly_report(db: Session) -> Path:
    out = get_config().sub("reports") / f"monthly_{utcnow():%Y%m}.csv"
    since = utcnow() - timedelta(days=31)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["permalink", "published_utc", "type", "views_latest", "reach_latest", "shares_latest", "saves_latest", "analysis_level"])
    for m in db.query(Media).filter(Media.timestamp >= since).order_by(Media.timestamp):
        vals = [perf.latest(db, m.id, k) for k in ("views", "reach", "shares", "saved")]
        w.writerow([m.permalink, m.timestamp, m.media_product_type] + ["N/A" if v is None else int(v) for v in vals] + [m.analysis_level])
    out.write_text(buf.getvalue(), "utf-8")
    activity.log(db, "sponsorship_intel", "Monthly growth report generated", "ok", result=out.name)
    return out
