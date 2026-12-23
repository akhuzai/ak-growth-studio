"""Research on real data: why his Reels win or lose, what similar accounts and YouTube do right now, and what follows from it.

Statements are associations in his own library, never claims about an algorithm. Public data comes from the official APIs only
(Instagram Business Discovery, YouTube Data API) and from RSS feeds."""
from __future__ import annotations

import math
import random
import re
from collections import Counter
from datetime import timedelta
from statistics import median

from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import activity, settings
from ..models import CalendarItem, Competitor, EventItem, Idea, Media, RequestCluster, Sponsor, TrendItem, utcnow
from ..studio import daily, recut, score
from . import memory
from .models import Proposal, ensure

BAHRAIN = timedelta(hours=3)
K_WHY = "office.why"
FEEDS = [{"name": "Motor1", "url": "https://www.motor1.com/rss/news/all/"},
         {"name": "Speedhunters", "url": "https://www.speedhunters.com/feed/"},
         {"name": "Dragzine", "url": "https://www.dragzine.com/feed/"},
         {"name": "Bahrain circuit news", "url": "https://news.google.com/rss/search?q=%22Bahrain+International+Circuit%22&hl=en&gl=BH&ceid=BH:en"}]
REGIONS = ("BH", "SA", "AE", "US")
CARS = re.compile(r"\b(car|cars|turbo|race|racing|drag|drift|track|exhaust|porsche|ferrari|lamborghini|nissan|gtr|gt3|supra|toyota|bmw|audi|"
                  r"mclaren|mustang|corvette|engine|supercar|jdm)\w*|سيار|حلبة|دراغ|درفت", re.I)


# --------------------------------------------------------------------------- why do Reels win
SOUND = {"kind", "early", "short", "mid", "long"}                 # traits that only an analysed Reel can have


def _views(db: Session) -> dict[int, float]:
    return {i: v for i, v in score.Context(db, db.query(Media).filter(Media.media_type == "VIDEO", Media.is_story.is_(False)).all()).views.items() if v}


def lifts(db: Session) -> list[tuple[Media, float]]:
    """log2(views / median of the 40 Reels posted around the same time): fair between his small and his big years."""
    from ..crosspost import core as xp
    views = _views(db)
    now = utcnow()
    rows = sorted((m for m in db.query(Media).filter(Media.media_type == "VIDEO", Media.is_story.is_(False)) if xp.is_reel(m) and views.get(m.id)
                   and m.timestamp and m.timestamp < now - timedelta(days=14)), key=lambda m: m.timestamp)
    out = []
    for i, m in enumerate(rows):
        near = [views[o.id] for o in rows[max(0, i - 20):i + 21] if o.id != m.id]
        if len(near) >= 15:
            out.append((m, math.log2(max(1.0, views[m.id]) / max(1.0, median(near)))))
    return out


def traits(db: Session, m: Media) -> dict[str, str]:
    """Plain facts about a Reel: {trait key: how to say it}."""
    f, cap = m.features or {}, m.caption or ""
    e = f.get("moments") or {}
    line = recut._first_line(cap)
    t = {}
    b = daily.brand_of((score.car_of(db, m) or {}).get("label"))
    if b:
        t[f"brand:{b}"] = f"فيها {b.title()}"
    mo = [x for x in e.get("moments", []) if x.get("kind") != "calm"]
    if mo:
        k = max(mo, key=lambda x: x.get("strength", 0))["kind"]
        t[f"kind:{k}"] = {"launch": "أقوى لحظة فيها انطلاقة", "flyby": "أقوى لحظة فيها مرور سريع", "rev": "أقوى لحظة فيها صوت مكينة",
                         "possible_flames": "أقوى لحظة فيها لمعة قوية ورا السيارة", "visual": "أقوى لحظة شكلها مختلف عن باقي الفيديو"}.get(k, "فيها ذروة صوت واضحة")
        if min(x["peak"] for x in mo) <= 3:
            t["early"] = "تبدأ بلحظة قوية قبل الثانية 3"
    if e.get("duration"):
        t["short" if e["duration"] < 15 else "long" if e["duration"] > 45 else "mid"] = \
            "أقصر من 15 ثانية" if e["duration"] < 15 else "أطول من 45 ثانية" if e["duration"] > 45 else "بين 15 و45 ثانية"
    if recut.FLAME_WORDS.search(cap):
        t["flames"] = "الكابشن يذكر النار أو الفلام"
    if re.search(r"\bwait|till the end|watch\b", cap, re.I):
        t["wait"] = "الكابشن يطلب ينتظرون (wait for it)"
    if line:
        t["caption_short" if len(line) <= 25 else "caption_long"] = "أول سطر قصير (25 حرف أو أقل)" if len(line) <= 25 else "أول سطر طويل"
    if len([c for c in f.get("collaborators") or [] if c.get("status") == "accepted"]) >= 3:
        t["collab3"] = "فيها 3 كولاب أو أكثر"
    if m.timestamp:
        h = (m.timestamp + BAHRAIN).hour
        t["evening" if h >= 17 else "day"] = "نازلة بعد 5 العصر" if h >= 17 else "نازلة قبل 5 العصر"
    if (m.audio_type or "").upper() == "MUSIC":
        t["music"] = "عليها أغنية"
    return t


def why(db: Session) -> dict:
    """Which traits go with more / fewer views than his other Reels of the same months. Only clear ones become memory."""
    rows = lifts(db)
    has: dict[str, list[int]] = {}
    text: dict[str, str] = {}
    for i, (m, _l) in enumerate(rows):
        for k, s in traits(db, m).items():
            has.setdefault(k, []).append(i)
            text[k] = s
    # his strongest Reels were analysed first: a trait taken from the analysis is only compared with other analysed Reels
    seen = [bool(((m.features or {}).get("moments") or {}).get("duration")) for m, _l in rows]
    y, rnd, found = [x for _m, x in rows], random.Random(5), []
    for k, idx in has.items():
        a = [y[i] for i in idx]
        inside = set(idx)
        b = [y[i] for i in range(len(y)) if i not in inside and (seen[i] or k.split(":")[0] not in SOUND)]
        if len(a) < 10 or len(b) < 10:
            continue
        diff = median(a) - median(b)
        boot = sorted(median(rnd.choices(a, k=len(a))) - median(rnd.choices(b, k=len(b))) for _ in range(400))
        lo, hi = boot[4], boot[-5]                               # about 97.5 %: many traits are looked at together
        found.append({"trait": k, "text": text[k], "ratio": round(2 ** diff, 2), "low": round(2 ** lo, 2), "high": round(2 ** hi, 2),
                      "n": len(a), "of": len(rows), "clear": lo > 0 or hi < 0})
    found.sort(key=lambda x: (not x["clear"], -abs(math.log2(x["ratio"] or 1))))
    clear = [x for x in found if x["clear"]]
    keep = set()
    for x in clear[:8]:
        keep.add(f"why:{x['trait']}")
        memory.remember(db, "content", f"ريلزك اللي {x['text']} تجيب {x['ratio']} مرة مشاهدات غيرها (من {x['n']} ريل). ارتباط، مو سبب مؤكد.",
                        source="measured", key=f"why:{x['trait']}", evidence=x)
    from .models import Memory
    for old in db.query(Memory).filter(Memory.key.like("why:%"), Memory.active.is_(True)):
        if old.key not in keep:
            old.active = False                                   # no longer clear with today's numbers
    rec = {"at": utcnow().isoformat(timespec="seconds"), "reels": len(rows), "clear": len(clear), "found": found[:25],
           "method": "median views against the 40 Reels around it in time; bootstrap 97.5 % interval"}
    settings.set_(db, K_WHY, rec)
    return {"reels": len(rows), "learned": len(clear)}


# --------------------------------------------------------------------------- similar accounts
def find_competitors(db: Session, client, acct_id: str, checks: int = 20, keep: int = 15) -> dict:
    """Candidates are accounts he already works with or credits; each is looked at before it is followed."""
    have = {c.username for c in db.query(Competitor)}
    room = keep - len(have)
    seen = dict(settings.get(db, "office.accounts_seen") or {})
    n = Counter()
    for m in db.query(Media).filter(Media.is_story.is_(False)):
        for u in {c["username"].lower() for c in (m.features or {}).get("collaborators") or []} | {h.lower().rstrip(".") for h in daily.HANDLE.findall(m.caption or "")}:
            n[u] += 1
    skip = have | set(seen) | {"insta360", "theghostmount"} | {p.lower() for p in settings.get(db, daily.K_PARTNERS) or []}
    added, checked = 0, 0
    for u, _c in n.most_common():
        if checked >= checks or added >= room:
            break
        if u in skip:
            continue
        checked += 1
        try:
            d = (client.business_discovery(acct_id, u) or {}).get("business_discovery") or {}
        except Exception as e:  # noqa: BLE001 - private / personal accounts cannot be read; that is an answer too
            if getattr(e, "kind", "") in ("throttled", "token", "permission", "network", "transient"):
                break
            seen[u] = "unreadable"
            continue
        posts = (d.get("media") or {}).get("data") or []
        video = [p for p in posts if p.get("media_type") == "VIDEO"]
        cars = [p for p in posts if CARS.search(p.get("caption") or "")]
        ok = (d.get("followers_count") or 0) >= 3000 and len(video) >= 8 and len(cars) >= len(posts) * 0.3
        seen[u] = "followed" if ok else "not similar"
        if ok:
            db.add(Competitor(username=u, added_by="market_scout"))
            added += 1
    settings.set_(db, "office.accounts_seen", seen)
    db.flush()
    return {"checked": checked, "added": added, "following": len(have) + added}


def outliers(posts: list[dict], days: int = 45) -> list[dict]:
    """Posts of one account that did at least 3 times its own usual likes."""
    likes = [p["like_count"] for p in posts if p.get("like_count")]
    if len(likes) < 8:
        return []
    mid = median(likes)
    since = (utcnow() - timedelta(days=days)).isoformat()
    return sorted(({"caption": (p.get("caption") or "")[:160], "likes": p["like_count"], "times": round(p["like_count"] / max(1, mid), 1),
                    "url": p.get("permalink"), "at": p.get("timestamp")} for p in posts
                   if (p.get("like_count") or 0) >= max(200, 3 * mid) and (p.get("timestamp") or "") >= since), key=lambda x: -x["times"])[:3]


def youtube_trends(db: Session, transport=None) -> dict:
    """The most popular car videos per country right now, from the official chart (1 quota unit each)."""
    from ..crosspost import youtube
    if not youtube.connected(db):
        return {"skipped": "YouTube is not connected"}
    added, errors = 0, []
    for r in REGIONS:
        try:
            j = youtube._get(db, "videos", {"part": "snippet,statistics,contentDetails", "chart": "mostPopular", "videoCategoryId": "2",
                                            "regionCode": r, "maxResults": "20"}, transport)
        except Exception as e:  # noqa: BLE001 - some countries have no car chart
            errors.append(f"{r}: {str(e)[:80]}")
            continue
        for v in j.get("items") or []:
            s, title = v.get("snippet") or {}, ((v.get("snippet") or {}).get("title") or "")[:480]
            row = db.query(TrendItem).filter_by(source=f"youtube_{r}", title=title).first()
            data = {"views": int((v.get("statistics") or {}).get("viewCount") or 0), "channel": s.get("channelTitle"),
                    "duration": (v.get("contentDetails") or {}).get("duration"), "id": v.get("id")}
            if row:
                row.data, row.observed_at = data, utcnow()
            elif title:
                db.add(TrendItem(source=f"youtube_{r}", kind="video", title=title, url=f"https://youtube.com/watch?v={v.get('id')}", data=data))
                added += 1
    db.flush()
    return {"added": added, "errors": errors}


def market(db: Session, client, acct_id: str) -> dict:
    """market_scout: give the trend and competitor employees something real to work on, then summarise it."""
    if not settings.get(db, "trends.sources"):
        settings.set_(db, "trends.sources", FEEDS)
        activity.log(db, "market_scout", "Trend sources added", "ok", result=", ".join(f["name"] for f in FEEDS), evidence={"gap": "the trend employee had no source"})
    out = {"accounts": find_competitors(db, client, acct_id) if client else {"skipped": "no Instagram connection"}}
    db.commit()
    out["youtube"] = youtube_trends(db)
    db.commit()
    out["added"] = (out["accounts"].get("added") or 0) + (out["youtube"].get("added") or 0)
    return out


def market_view(db: Session) -> dict:
    top = sorted(({"account": c.username, "followers": (c.data or {}).get("followers"), **o} for c in db.query(Competitor)
                  for o in (c.data or {}).get("outliers") or []), key=lambda x: -x["times"])[:10]
    since = utcnow() - timedelta(days=7)
    vids = sorted(db.query(TrendItem).filter(TrendItem.kind == "video", TrendItem.observed_at >= since), key=lambda t: -(t.data or {}).get("views", 0))
    seen, yt = set(), []
    for t in vids:
        if t.title not in seen:
            seen.add(t.title)
            yt.append({"title": t.title, "country": t.source[-2:], "views": (t.data or {}).get("views"), "channel": (t.data or {}).get("channel"), "url": t.url})
    return {"accounts": [{"username": c.username, "followers": (c.data or {}).get("followers"), "posts_per_week": (c.data or {}).get("posts_per_week"),
                          "status": c.status} for c in db.query(Competitor)],
            "hot_posts": top, "youtube": yt[:12],
            "news": [{"title": t.title, "source": t.source, "url": t.url} for t in
                     db.query(TrendItem).filter(TrendItem.kind == "article").order_by(TrendItem.observed_at.desc()).limit(10)]}


# --------------------------------------------------------------------------- proposals from evidence
def propose(db: Session, kind: str, agent: str, title: str, body: str, *, key: str, payload: dict | None = None, evidence: dict | None = None) -> Proposal | None:
    ensure(db)
    if db.query(Proposal.id).filter_by(dedupe_key=key[:200]).first():
        return None
    p = Proposal(kind=kind, agent=agent, title=title[:300], body=body, dedupe_key=key[:200], payload=payload or {}, evidence=evidence or {})
    db.add(p)
    db.flush()
    return p


REQUEST_AR = {"camera_setup": ("شلون تصور؟ الكاميرا والماونت", "صوّر نفسك وإنت تركب الـ Ghost Mount والكاميرا على سيارة، وبعدها لقطة النتيجة.", "How I film this 🎥"),
              "exhaust_sound": ("صوت العادم قريب", "سيارة واقفة، صوت سحب نظيف من ورا بدون كلام، وبعدها نفس السيارة ماشية.", "Volume up 🔊")}


def content_ideas(db: Session, room: int = 3) -> int:
    """New things to film, each from a number: what people ask for, what works for him and he has not posted, what works for others."""
    cands = []
    month = utcnow().strftime("%Y%m")
    for r in db.query(RequestCluster).filter_by(genuine=True).order_by(RequestCluster.distinct_commenters.desc()).limit(4):
        t, shots, line = REQUEST_AR.get(r.key, (f"الجمهور يطلب: {r.label}", f"فيديو يجاوب على طلبهم: {r.label}.", ""))
        cands.append((r.distinct_commenters * 2, f"idea:request:{r.key}:{month}", t, f"{r.distinct_commenters} شخص مختلف طلبوها في الكومنتات.\n{shots}" + (f"\nأول سطر: {line}" if line else ""),
                      {"people": r.distinct_commenters, "examples": (r.examples or [])[:3]}))
    found = [x for x in (settings.get(db, K_WHY) or {}).get("found", []) if x["clear"] and x["ratio"] >= 1.3 and x["trait"].startswith("brand:")]
    recent = {daily.brand_of((score.car_of(db, m) or {}).get("label")) for m in db.query(Media).filter(Media.is_story.is_(False), Media.timestamp > utcnow() - timedelta(days=21))}
    for x in found:
        b = x["trait"].split(":")[1]
        if b not in recent:
            cands.append((x["ratio"] * 60, f"idea:brand:{b}:{month}", f"صوّر {b.title()}، لها 3 أسابيع ما نزلت",
                          f"ريلز {b.title()} عندك تجيب {x['ratio']} مرة مشاهدات غيرها (من {x['n']} ريل)، وآخر 3 أسابيع ما نزل منها شي.", x))
    for o in market_view(db)["hot_posts"][:3]:
        cands.append((o["times"] * 12, f"idea:market:{o['url']}", f"فكرة ناجحة عند @{o['account']}",
                      f"هالبوست جاب {o['times']} مرة لايكات حسابهم العادية ({o['likes']:,} لايك). شوفه، وإذا يناسبك صوّر الفكرة بسيارة وزاوية من عندك.\n\"{o['caption'][:110]}\"", o))
    for ev in db.query(EventItem).filter(EventItem.start >= utcnow(), EventItem.start <= utcnow() + timedelta(days=14)).limit(3):
        cands.append((90, f"idea:event:{ev.uid}"[:200], f"فعالية جاية: {ev.title}"[:200], f"التاريخ: {ev.start:%Y-%m-%d}. لقطات مقترحة جاهزة في التقويم.", {"url": ev.url}))
    n = 0
    for _s, key, title, body, ev in sorted(cands, key=lambda c: -c[0]):
        if n >= room:
            break
        n += bool(propose(db, "idea", "content_planner", title, body, key=key, evidence=ev))
    return n


def clean_ideas(db: Session) -> int:
    """The old idea list held hundreds of machine lines without a real subject. They are set aside, not deleted."""
    q = db.query(Idea).filter(Idea.status == "new", Idea.source.in_(("series", "second_wave", "viral")))
    n = q.count()
    q.update({"status": "dismissed"}, synchronize_session=False)
    return n


GEAR = {"insta360": "Insta360", "theghostmount": "Ghost Mount", "dragy_motorsports": "Dragy", "movmaxglobal": "MOVMAX", "smallrig.global": "SmallRig",
        "laptimer_com": "LapTimer", "ridercamera_bh": "Rider Camera Bahrain", "blaupunkt.brand": "Blaupunkt"}


def partner_offers(db: Session, room: int = 2) -> int:
    """Product brands he already shows for free: a ready message with his real numbers. The app never sends it."""
    from ..ig.account import active_account
    views, acct = _views(db), active_account(db)
    since = utcnow() - timedelta(days=90)
    use: dict[str, list[Media]] = {}
    for m in db.query(Media).filter(Media.is_story.is_(False), Media.media_type == "VIDEO"):
        names = {h.lower().rstrip(".") for h in daily.HANDLE.findall(m.caption or "")} | {c["username"].lower() for c in (m.features or {}).get("collaborators") or []}
        for u in names & set(GEAR):
            use.setdefault(u, []).append(m)
    last90 = int(sum(views.get(m.id, 0) for m in db.query(Media).filter(Media.is_story.is_(False), Media.timestamp > since)))
    taken = {(s.ig_username or "").lower() for s in db.query(Sponsor)}
    n = 0
    for u, ms in sorted(use.items(), key=lambda x: -sum(views.get(m.id, 0) for m in x[1])):
        total = int(sum(views.get(m.id, 0) for m in ms))
        if n >= room or u in taken or len(ms) < 3 or total < 50_000:
            continue
        name, best = GEAR[u], max(ms, key=lambda m: views.get(m.id, 0))
        msg = (f"Hi {name} team,\n\nI'm Ali (@akhuzai), a car filmmaker from Bahrain. {len(ms)} of my Reels credit {name}, and together they have "
               f"{total:,} views on Instagram. In the last 90 days my posts reached {last90:,} views"
               + (f", with {acct.followers_count:,} followers" if acct and acct.followers_count else "") +
               f".\n\nThe strongest one ({int(views.get(best.id, 0)):,} views): {best.permalink}\n\n"
               "I'd like to turn this into a paid partnership: dedicated track videos with your product on real cars at Bahrain International Circuit. "
               "Who is the right person to talk to about this?\n\nAli\n@akhuzai")
        n += bool(propose(db, "collab", "partnerships", f"رعاية من {name}", msg, key=f"collab:{u}:{utcnow():%Y}",
                          payload={"username": u, "brand": name}, evidence={"reels": len(ms), "views": total, "views_90d": last90, "best": best.permalink}))
    return n


def upcoming(db: Session) -> int:
    return db.query(func.count(CalendarItem.id)).filter(CalendarItem.date >= utcnow()).scalar() or 0
