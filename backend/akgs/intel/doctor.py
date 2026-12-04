"""Video Doctor: for every Reel, why it got the views it got, and what to do next.

Owner: "look at all my videos and tell me exactly why a video didn't get views; if it got many views tell me how
to push it further - and act on it".

Rules (CLAUDE.md): only real Instagram numbers, N/A stays N/A, nothing invented. Instagram does not expose its
ranking, so every reason is an evidence-backed reading of the funnel (stop -> watch -> share/save -> follow)
against the owner's OWN other Reels, never a claim about the algorithm.
"""
from __future__ import annotations

import re
from datetime import timedelta

from sqlalchemy.orm import Session

from .. import activity
from ..models import Idea, Media, utcnow
from . import perf

# funnel rates are fair across post ages (a 3-day-old and a 3-month-old post can be compared per view)
RATES = {
    "skip": ("reels_skip_rate", None),          # % of first views that left in the first 3 s (lower is better)
    "watch": ("ig_reels_avg_watch_time", None),  # ms
    "share": ("shares", "views"),
    "save": ("saved", "views"),
    "like": ("likes", "views"),
    "comment": ("comments", "views"),
    "follow": ("follows", "views"),
}


def _rate(db: Session, m: Media, key: str) -> float | None:
    num, den = RATES[key]
    a = perf.latest(db, m.id, num)
    if a is None:
        return None
    if den is None:
        return a
    b = perf.latest(db, m.id, den)
    return a / b if b else None


def baselines(db: Session, posts: list[Media]) -> dict:
    out = {k: perf.robust([r for r in (_rate(db, m, k) for m in posts) if r is not None]) for k in RATES}
    vals, basis = perf.comparable(db, posts, "views")
    out["views"] = perf.robust([v for v, _ in vals.values()])
    out["_views_by_id"], out["_basis"] = vals, basis
    return out


def _rel(x: float | None, st: dict) -> float | None:
    if x is None or not st.get("n") or st["n"] < perf.MIN_SAMPLE or not st.get("median"):
        return None
    return x / st["median"]


def _fmt_rate(key: str, x: float | None) -> str:
    if x is None:
        return "N/A"
    if key == "skip":
        return f"{x:.0f}%" if x > 1 else f"{x * 100:.0f}%"
    if key == "watch":
        return f"{x / 1000:.1f}s"
    return f"{x * 1000:.1f} per 1k views"


def diagnose(db: Session, m: Media, base: dict) -> dict:
    """Verdict + reasons (each with the numbers behind it) + actions for one Reel."""
    age_h = (utcnow() - m.timestamp).total_seconds() / 3600 if m.timestamp else None
    views = perf.latest(db, m.id, "views")
    entry = base["_views_by_id"].get(m.id)
    vrel = _rel(entry[0], base["views"]) if entry else None
    rates = {k: _rate(db, m, k) for k in RATES}
    rel = {k: _rel(rates[k], base[k]) for k in RATES}
    reasons: list[dict] = []
    good: list[dict] = []

    def add(lst, code, ar, en, k):
        lst.append({"code": code, "ar": ar, "en": en, "value": _fmt_rate(k, rates[k]),
                    "usual": _fmt_rate(k, base[k].get("median")) if base[k].get("n") else "N/A"})

    # 1) the stop: skip rate in the first 3 seconds
    if rel["skip"] is not None and rel["skip"] >= 1.15:
        add(reasons, "weak_hook", "أول ٣ ثواني ما وقّفت الناس: نسبة اللي سكّبوا أعلى من عادتك",
            "The first 3 s didn't stop people: more skipped than usual", "skip")
    elif rel["skip"] is not None and rel["skip"] <= 0.85:
        add(good, "strong_hook", "البداية قوية: أقل من عادتك سكّبوا", "Strong opening: fewer skipped than usual", "skip")
    # 2) the watch: average watch time
    if rel["watch"] is not None and rel["watch"] <= 0.8:
        add(reasons, "low_watch", "اللي شافوه ما كمّلوه: متوسط المشاهدة أقل من عادتك (طويل أو بطيء في النص)",
            "Viewers left early: average watch time below your usual (too long or slow in the middle)", "watch")
    elif rel["watch"] is not None and rel["watch"] >= 1.2:
        add(good, "high_watch", "الناس كمّلوه: متوسط المشاهدة أعلى من عادتك", "People watched longer than usual", "watch")
    # 3) the spread: shares and saves are what push a Reel to non-followers
    if rel["share"] is not None and rel["share"] <= 0.7:
        add(reasons, "low_shares", "قليل ينرسل: المشاركات لكل ١٠٠٠ مشاهدة أقل من عادتك، فإنستقرام ما وزّعه أكثر",
            "Rarely sent on: shares per 1k views below your usual, so it spread less", "share")
    elif rel["share"] is not None and rel["share"] >= 1.3:
        add(good, "high_shares", "ينرسل واجد: المشاركات أعلى من عادتك", "Shared more than usual", "share")
    if rel["save"] is not None and rel["save"] >= 1.3:
        add(good, "high_saves", "ينحفظ واجد", "Saved more than usual", "save")
    if rel["comment"] is not None and rel["comment"] >= 1.5:
        add(good, "talkative", "يفتح سوالف: الكومنتات أعلى من عادتك", "Sparks comments", "comment")
    if rel["follow"] is not None and rel["follow"] >= 1.5:
        add(good, "brings_follows", "يجيب متابعين أكثر من عادتك", "Brings more follows than usual", "follow")

    # what the app's own video analysis saw (only when the file was analysed)
    vid = (m.features or {}).get("video") or {}
    dur = vid.get("duration")
    if dur and "low_watch" in {r["code"] for r in reasons} and dur > 20:
        reasons.append({"code": "long", "ar": f"طوله {dur:.0f} ثانية — أطول من اللازم لريل سيارات", "en": f"{dur:.0f}s long",
                        "value": f"{dur:.0f}s", "usual": "N/A"})
    motion = ((vid.get("hook") or {}).get("relative_motion_0_3s"))
    if motion is not None and motion < 0.7 and "weak_hook" in {r["code"] for r in reasons}:
        reasons.append({"code": "static_open", "ar": "أول ٣ ثواني فيها حركة قليلة (لقطة ثابتة)", "en": "little motion in the first 3 s",
                        "value": f"{motion:.2f}", "usual": "1.0"})

    row_basis = base["_basis"]
    if vrel is None and views is not None and age_h is not None and age_h >= 72 and base["views"].get("median"):
        # no equal-age numbers for this post: a Reel gets most of its views in the first days, so after 3 days its
        # views so far are compared with your settled (30-day-old) posts - said so on the card
        vrel = views / base["views"]["median"]
        row_basis = "so_far_vs_settled"
    if age_h is not None and age_h < 6:
        verdict = "too_early"
    elif vrel is None:
        verdict = "no_baseline" if views is not None else "no_data"
    elif vrel >= 1.8:
        verdict = "winner"
    elif vrel <= 0.55:
        verdict = "under"
    else:
        verdict = "normal"

    actions: list[dict] = []
    codes = {r["code"] for r in reasons}
    if verdict == "under":
        if "weak_hook" in codes:
            actions.append({"code": "recut_opening", "ar": "قصّ البداية: حط أقوى لقطة (الصوت/السرعة) في أول ثانية، وجرّبه كـ Trial Reel",
                            "en": "Recut the opening: put the strongest moment in the first second and test it as a Trial Reel"})
        if "low_watch" in codes:
            actions.append({"code": "shorten", "ar": "قصّره: شيل اللقطات البطيئة، خله أقصر من ١٥ ثانية أو سوّه لوب",
                            "en": "Shorten it: cut slow shots, keep it under ~15 s or make it loop"})
        if "low_shares" in codes:
            actions.append({"code": "shareable", "ar": "خله يستاهل الإرسال: سؤال أو تحدّي في الكابشن، أو معلومة (السيارة/المكان) يرسلها الواحد لربعه",
                            "en": "Give people a reason to send it: a question/challenge in the caption or a fact worth sending to a friend"})
        if not actions:
            actions.append({"code": "retest", "ar": "الأرقام مو واضحة السبب: جرّبه مرة ثانية كـ Trial Reel ببداية وكابشن جديد",
                            "en": "No single weak point: retest as a Trial Reel with a new opening and caption"})
    elif verdict == "winner":
        actions.append({"code": "part2", "ar": "سوّ جزء ثاني بنفس السيارة/الفكرة خلال ٢-٣ أيام وهو لا زال ماشي",
                        "en": "Post a part 2 with the same car/idea within 2-3 days while it is still moving"})
        actions.append({"code": "story", "ar": "نزّله في الستوري مع سؤال أو تصويت عشان يرجع يتحرك",
                        "en": "Share it to your Story with a question/poll to give it another push"})
        if "strong_hook" in {g["code"] for g in good}:
            actions.append({"code": "reuse_hook", "ar": "نفس نوع البداية استخدمه في الفيديوهات الجاية",
                            "en": "Reuse this kind of opening in the next videos"})
    elif verdict == "normal" and reasons:
        actions.append({"code": "fix_weakest", "ar": "عادي، بس أضعف نقطة فيه: " + reasons[0]["ar"],
                        "en": "Average; weakest point: " + reasons[0]["en"]})

    return {"id": m.id, "permalink": m.permalink, "caption": (m.caption or "")[:140], "timestamp": m.timestamp,
            "thumb": f"/api/files/media/{m.id}" if m.thumb_path else m.thumbnail_url,
            "age_h": round(age_h, 1) if age_h is not None else None, "views": views,
            "views_vs_usual": round(vrel, 2) if vrel is not None else None, "basis": row_basis,
            "trial": perf.looks_like_trial(m),
            "verdict": verdict, "reasons": reasons, "good": good, "actions": actions,
            "rates": {k: _fmt_rate(k, v) for k, v in rates.items()},
            "usual": {k: _fmt_rate(k, base[k].get("median")) if base[k].get("n") else "N/A" for k in RATES},
            "sample": base["views"].get("n", 0)}


def review_all(db: Session, limit: int = 200) -> dict:
    """Regular Reels are compared with regular Reels and Trial Reels with Trial Reels (trials go to non-followers
    first, so mixing them would distort both). The owner posts many trials, so they are reviewed too."""
    every = [m for m in perf.reels(db, include_trials=True) if m.media_product_type == "REELS"][:limit]
    regular = [m for m in every if not perf.looks_like_trial(m)]
    trials = [m for m in every if perf.looks_like_trial(m)]
    rows = []
    for group in (regular, trials):
        if group:
            base = baselines(db, group)
            rows += [diagnose(db, m, base) for m in group]
    rows.sort(key=lambda r: r["timestamp"] or utcnow(), reverse=True)
    base = baselines(db, regular or trials)
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    # what the winners share vs the rest - the owner's own pattern, in plain numbers
    pattern = {}
    for code in ("strong_hook", "high_watch", "high_shares"):
        w = [r for r in rows if r["verdict"] == "winner"]
        if w:
            pattern[code] = round(sum(1 for r in w if code in {g["code"] for g in r["good"]}) / len(w), 2)
    return {"items": rows, "counts": counts, "basis": base["_basis"], "sample": base["views"].get("n", 0),
            "winner_pattern": pattern, "series": series(db, rows)}


PART_RE = re.compile(r"(?:\b(?:part|pt)\.?\s*(\d+)\b|الجزء\s*(\d+|الأول|الاول|الثاني|الثالث|الرابع)|\bp(\d)\b)", re.I)
AR_NUM = {"الأول": 1, "الاول": 1, "الثاني": 2, "الثالث": 3, "الرابع": 4}


def _part(caption: str | None) -> tuple[str, int] | None:
    c = caption or ""
    mt = PART_RE.search(c)
    if not mt:
        return None
    raw = next(g for g in mt.groups() if g)
    n = AR_NUM.get(raw) or (int(raw) if raw.isdigit() else None)
    if not n:
        return None
    stem = re.sub(r"#\S+|@\S+|[^\w\s]", " ", PART_RE.sub(" ", c).lower())
    return " ".join(stem.split()[:5]), n


def series(db: Session, items: list[dict]) -> list[dict]:
    """Part 1 vs part 2...: did the follow-up do better or worse? Grouped by the caption's first words with the
    'part N' marker removed (a reading of captions, shown with the posts so the owner can check it)."""
    groups: dict[str, list[tuple[int, dict]]] = {}
    for r in items:
        p = _part(r.get("caption"))
        if p and p[0]:
            groups.setdefault(p[0], []).append((p[1], r))
    out = []
    for stem, parts in groups.items():
        if len({n for n, _ in parts}) < 2:
            continue
        parts.sort(key=lambda x: x[0])
        out.append({"name": stem, "parts": [{"part": n, "id": r["id"], "views": r["views"],
                                             "views_vs_usual": r["views_vs_usual"], "permalink": r["permalink"]}
                                            for n, r in parts]})
    return out


def act(db: Session) -> dict:
    """The part the app does by itself (and only what it may do): for a fresh winner, a 'part 2' idea goes to
    the Ideas list and the owner gets a notification while the post is still moving; a fresh under-performer gets a
    notification with the reason. Posting, editing or reposting stays with the owner (publishing mode)."""
    res = review_all(db, limit=60)
    made = 0
    # this week's best and weakest Reel, kept for the Daily Command Center
    week = [r for r in res["items"] if r["age_h"] is not None and 24 <= r["age_h"] <= 7 * 24 and r["views_vs_usual"] is not None]
    if week:
        from .. import settings
        best = max(week, key=lambda r: r["views_vs_usual"])
        worst = min(week, key=lambda r: r["views_vs_usual"])
        pick = lambda r: {"id": r["id"], "caption": r["caption"][:80], "permalink": r["permalink"], "x": r["views_vs_usual"],
                          "why": (r["good"] or r["reasons"] or [{"ar": ""}])[0]["ar"] if r is best else (r["reasons"] or [{"ar": ""}])[0]["ar"],
                          "do": (r["actions"] or [{"ar": ""}])[0]["ar"]}
        settings.set_(db, "intel.doctor_week", {"best": pick(best), "worst": pick(worst) if worst is not best else None,
                                                "at": utcnow().isoformat()})
    for r in res["items"]:
        if r["age_h"] is None or r["age_h"] > 96:
            continue
        if r["verdict"] == "winner":
            key = f"doctor:part2:{r['id']}"
            if not db.query(Idea).filter_by(dedupe_key=key).first():
                db.add(Idea(title=f"Part 2 of a winning Reel ({r['views_vs_usual']}x your usual views)",
                            description="; ".join(a["en"] for a in r["actions"]), source="viral",
                            evidence={"media_id": r["id"], "views_vs_usual": r["views_vs_usual"],
                                      "good": [g["code"] for g in r["good"]]}, dedupe_key=key, related_media_id=r["id"]))
                made += 1
            activity.notify(db, "video_doctor", f"🔥 فيديو ماشي: {r['views_vs_usual']}x مشاهداتك العادية",
                            " · ".join(a["ar"] for a in r["actions"]), level="action",
                            ref={"media_id": r["id"], "page": "/doctor"}, dedupe_key=f"doctor:win:{r['id']}", dedupe_hours=24 * 30)
        elif r["verdict"] == "under" and r["reasons"]:
            activity.notify(db, "video_doctor", f"فيديو أقل من عادته ({r['views_vs_usual']}x)",
                            r["reasons"][0]["ar"] + " — " + (r["actions"][0]["ar"] if r["actions"] else ""), level="info",
                            ref={"media_id": r["id"], "page": "/doctor"}, dedupe_key=f"doctor:under:{r['id']}", dedupe_hours=24 * 30)
    return {"reviewed": len(res["items"]), "ideas_added": made, "counts": res["counts"]}


def explain_with_ai(db: Session, media_id: int, agent: str = "growth_director") -> dict:
    """Plain-Arabic explanation of one Reel from the real numbers above (on request only - it costs AI credit)."""
    from ..ai import router as ai
    posts = [m for m in perf.reels(db) if m.media_product_type == "REELS"][:200]
    base = baselines(db, posts)
    m = db.get(Media, media_id)
    if not m:
        return {"error": "not found"}
    d = diagnose(db, m, base)
    system = ("You are a short-form video coach for an automotive Instagram creator in Bahrain. You get REAL numbers "
              "for one Reel and the creator's own usual numbers. Explain in simple Bahraini Arabic, in 4-6 short "
              "bullet lines: why it got these views, and exactly what to do next for this video and the next one. "
              "Only use the numbers given; say N/A when a number is missing; never claim to know Instagram's algorithm. "
              "Return JSON {\"lines\": [..]}")
    user = (f"caption: {ai.untrusted(d['caption'], 300)}\nage_hours: {d['age_h']}\nviews: {d['views']}\n"
            f"views_vs_usual: {d['views_vs_usual']} (basis: {d['basis']})\nthis_reel: {d['rates']}\nusual: {d['usual']}\n"
            f"rule_findings: {[r['en'] for r in d['reasons']]} strengths: {[g['en'] for g in d['good']]}")
    res = ai.call(db, agent=agent, purpose="strategy", system=system, user=user,
                  schema={"type": "object", "properties": {"lines": {"type": "array", "items": {"type": "string"}}},
                          "required": ["lines"]}, max_tokens=700)
    return {**d, "ai_lines": [str(x)[:300] for x in (res.data.get("lines") or [])][:8]}
