"""What really came out of the work. Every post is judged at the same age against his other posts, the causes are written down, the good ones and
the bad ones change the strategy, and the employee who made it carries the result. Counting jobs is not a result."""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime, timedelta
from statistics import median

from sqlalchemy.orm import Session

from .. import activity, settings
from ..intel import doctor, perf
from ..models import Media, PublishItem, utcnow
from ..studio import recut
from . import memory
from .models import Decision, Employee, Memory, Outcome, Proposal

K_STRATEGY = "office.strategy"
AGES = (72, 48, 24)


# --------------------------------------------------------------------------- outcomes
def _ig(db: Session) -> list[dict]:
    """His Reels of the last 30 days, each against the 30 before it at the same age."""
    now = utcnow()
    rows = [m for m in perf.reels(db) if m.timestamp]
    rows.sort(key=lambda m: m.timestamp)
    base, out = None, []
    made = {i for (i,) in db.query(PublishItem.published_ig_media_id).filter(PublishItem.status == "published")}      # edits the app made and posted
    for i, m in enumerate(rows):
        if m.timestamp < now - timedelta(days=30) or m.timestamp > now - timedelta(hours=24):
            continue
        for age in AGES:
            v = perf.value_at_age(db, m.id, "views", age)
            near = [x for o in rows[max(0, i - 40):i] if (x := perf.value_at_age(db, o.id, "views", age)) is not None][-30:]
            if v is None or len(near) < 8:
                continue
            base = base or doctor.baselines(db, rows)
            d = doctor.diagnose(db, m, base)
            ratio = v / max(1.0, median(near))
            out.append({"ref": f"instagram:{m.id}", "title": (m.caption or "").split("\n")[0][:120] or "Reel", "ratio": ratio, "age": age, "views": v, "n": len(near),
                        "by": "editor" if m.ig_media_id in made else "owner", "at": m.timestamp, "media_id": m.id, "url": m.permalink,
                        "causes": [str(c.get("ar") if isinstance(c, dict) else c)[:160] for c in ((d.get("good") if ratio >= 1.3 else d.get("reasons")) or [])[:3]]})
            break
    return out


def _yt(db: Session) -> list[dict]:
    """The app's own YouTube edits against the channel's other Shorts of the last 90 days, per day online."""
    from ..crosspost import inventory
    vids = {v.get("id"): v for v in inventory.load().get("videos") or []}
    sides = [s for s in recut.all_recuts() if s.get("video_id") and s.get("status") == "published"]
    ours, now = {s["video_id"] for s in sides}, utcnow()

    def when(v):
        return inventory.parse_ts(v.get("published_at"))
    usual = [v["views"] for v in vids.values() if v.get("views") is not None and v.get("id") not in ours and when(v) and timedelta(days=3) < now - when(v) < timedelta(days=90)
             and (v.get("duration_s") or 0) <= 180]
    out = []
    for s in sides:
        v = vids.get(s["video_id"])
        if not v or v.get("views") is None or not when(v) or now - when(v) < timedelta(hours=72) or len(usual) < 8:
            continue
        out.append({"ref": f"youtube:{s['video_id']}", "title": s.get("title") or "", "ratio": v["views"] / max(1.0, median(usual)), "age": int((now - when(v)).total_seconds() / 3600),
                    "views": v["views"], "n": len(usual), "by": "editor", "at": when(v), "url": s.get("url"), "causes": [], "series": s.get("series")})
    return out


def judge(db: Session) -> dict:
    """New outcomes, and what the team should know about them. An outcome is judged again when an older age becomes available."""
    new = 0
    for o in _ig(db) + _yt(db):
        row = db.query(Outcome).filter_by(ref=o["ref"]).first()
        if row is not None and row.age_h >= min(o["age"], 72):
            continue
        row = row or Outcome(ref=o["ref"])
        row.title, row.made_by, row.ratio, row.age_h, row.views, row.sample = o["title"], o["by"], round(o["ratio"], 2), o["age"], o["views"], o["n"]
        row.causes, row.url, row.posted_at, row.at = o["causes"], o.get("url"), o["at"], utcnow()
        db.add(row)
        new += 1
        if o["ratio"] >= 1.8 or o["ratio"] <= 0.4:
            why = "، ".join(o["causes"][:2])
            tell(db, "success_analyst", "all", f"\"{o['title'][:60]}\" جاب {o['ratio']:.1f} مرة مشاهداته المعتادة بعد {o['age']} ساعة" + (f". السبب المحتمل: {why}" if why else ""), key=f"outcome:{o['ref']}")
    db.flush()
    return {"judged": new}


# --------------------------------------------------------------------------- employees tell each other
def tell(db: Session, who: str, to: str, text: str, *, key: str | None = None) -> Memory | None:
    return memory.remember(db, "team", text, source="review", key=f"team:{key}" if key else None, evidence={"from": who, "to": to})


def heard(db: Session, me: str, n: int = 12) -> list[str]:
    """What colleagues found lately (not my own words)."""
    rows = db.query(Memory).filter(Memory.topic == "team", Memory.active.is_(True), Memory.updated_at > utcnow() - timedelta(days=30)).order_by(Memory.updated_at.desc()).limit(60)
    return [f"{(m.evidence or {}).get('from')}: {m.statement}" for m in rows if (m.evidence or {}).get("from") != me and (m.evidence or {}).get("to") in ("all", me, None)][:n]


# --------------------------------------------------------------------------- the strategy: which footage goes first
def build_strategy(db: Session) -> dict:
    """Weights for choosing footage, from the clear traits of his whole library, moved by the newest outcomes. It changes what is prepared, never
    what is published. Each version says what changed and why."""
    from . import research
    old = settings.get(db, K_STRATEGY) or {}
    w = {x["trait"]: max(0.7, min(1.5, math.sqrt(x["ratio"]))) for x in (settings.get(db, research.K_WHY) or {}).get("found", []) if x.get("clear")}
    recent: dict[str, list[float]] = defaultdict(list)
    for o in db.query(Outcome).filter(Outcome.ref.like("instagram:%"), Outcome.at > utcnow() - timedelta(days=45)):
        m = db.get(Media, int(o.ref.split(":")[1]))
        for t in research.traits(db, m) if m else ():
            recent[t].append(math.log2(max(0.05, o.ratio)))
    why = {}
    for t, xs in recent.items():
        if len(xs) >= 4:                                               # new evidence counts, but slowly: 4 posts move a weight, they do not make it
            move = 2 ** (sum(xs) / (len(xs) + 8) * 0.5)
            w[t] = max(0.6, min(1.6, w.get(t, 1.0) * move))
            why[t] = f"آخر {len(xs)} ريلز: {2 ** (sum(xs) / len(xs)):.1f} مرة المعتاد"
    w = {k: round(v, 2) for k, v in w.items() if abs(v - 1) >= 0.05}
    before = old.get("weights") or {}
    names = {x["trait"]: x["text"] for x in (settings.get(db, research.K_WHY) or {}).get("found", [])}
    diff = [{"trait": k, "text": names.get(k, k), "from": before.get(k, 1.0), "to": w.get(k, 1.0), "why": why.get(k) or "من تحليل المكتبة"} for k in sorted({*w, *before})
            if abs(w.get(k, 1.0) - before.get(k, 1.0)) >= 0.08]
    if not diff:
        return {"changed": 0, "version": old.get("version", 0)}
    v = int(old.get("version", 0)) + 1
    now = utcnow().isoformat(timespec="seconds")
    hist = ([{"version": v, "at": now, "changes": diff[:12]}] + (old.get("history") or []))[:30]
    settings.set_(db, K_STRATEGY, {"version": v, "at": now, "weights": w, "history": hist})
    activity.log(db, "growth_director", f"Strategy v{v}", "ok", result=f"{len(diff)} weight(s) changed", evidence={"changes": diff[:12]})
    tell(db, "growth_director", "all", "الاستراتيجية تغيرت: " + "، ".join(f"{d['text']} {'أكثر' if d['to'] > d['from'] else 'أقل'}" for d in diff[:3]), key="strategy")
    return {"changed": len(diff), "version": v}


def strategy_weight(db: Session, m: Media, w: dict | None = None) -> float:
    w = w if w is not None else (settings.get(db, K_STRATEGY) or {}).get("weights") or {}
    if not w:
        return 1.0
    from . import research
    x = 1.0
    for t in research.traits(db, m):
        x *= w.get(t, 1.0)
    return max(0.4, min(2.5, x))


# --------------------------------------------------------------------------- the worth of an employee
def impact(db: Session, days: int = 30) -> dict[str, dict]:
    """{employee: {quality 0-100 or None, why}}: his approvals, how the work did in public. Unknown stays unknown."""
    since = utcnow() - timedelta(days=days)
    good, bad = defaultdict(int), defaultdict(int)
    for p in db.query(Proposal).filter(Proposal.decided_at >= since):
        (good if p.status == "done" else bad if p.status == "rejected" else defaultdict(int))[p.agent] += 1
    for d in db.query(Decision).filter(Decision.kind == "video", Decision.at >= since):
        if d.verdict == "rejected" and d.note in ("caption",):
            bad["caption_specialist"] += 1
            continue
        (bad if d.verdict == "rejected" else good)["editor"] += 1
    res = defaultdict(list)
    for o in db.query(Outcome).filter(Outcome.at >= since, Outcome.made_by != "owner"):
        res[o.made_by].append(o.ratio)
    out = {}
    for k in {*good, *bad, *res}:
        n, parts, say = good[k] + bad[k], [], []
        if n:
            parts.append(good[k] / n)
            say.append(f"وافقت على {good[k]} من {n}")
        if res[k]:
            r = median(res[k])
            parts.append(min(1.0, r / 2))
            say.append(f"شغله جاب {r:.1f} مرة المعتاد ({len(res[k])})")
        out[k] = {"quality": round(100 * sum(parts) / len(parts)), "n": n + len(res[k]), "why": "، ".join(say)}
    return out


# a hired employee has one goal that code can measure
METRICS = {"approved": "اقتراحات توافق عليها", "edits_ready": "مونتاجات تجتاز الفحص", "lessons": "معلومات مثبتة تعلمها الفريق", "youtube_ratio": "مشاهدات مونتاجات يوتيوب مقارنة بالمعتاد"}


def measure(db: Session, e: Employee, days: int = 30) -> float:
    metric, since = (e.goal or {}).get("metric"), max(e.created_at or datetime(2020, 1, 1), utcnow() - timedelta(days=days))
    if metric == "approved":
        return db.query(Proposal).filter(Proposal.agent == e.title, Proposal.status == "done", Proposal.decided_at >= since).count()
    if metric == "edits_ready":
        return sum(1 for s in recut.all_recuts() if s.get("asked_by") == e.title and s.get("status") in ("ready", "published"))
    if metric == "lessons":
        return sum(1 for m in db.query(Memory).filter(Memory.created_at >= since, Memory.active.is_(True)) if (m.evidence or {}).get("from") == e.title)
    if metric == "youtube_ratio":
        rs = [o.ratio for o in db.query(Outcome).filter(Outcome.ref.like("youtube:%"), Outcome.at >= since)]
        return round(median(rs), 2) if rs else 0.0
    return 0.0
