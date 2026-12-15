"""Audience requests, Caption Studio, Publish Next ranking + estimates."""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import timedelta
from statistics import median

from sqlalchemy.orm import Session

from .. import activity, settings
from ..ai import router as ai
from ..comments.facts import facts_for_asset
from ..comments.lang import normalize_arabic
from ..comments.voice import similarity
from ..ig.account import active_account
from ..media.probe import hamming
from ..models import Comment, GeneratedCaption, Idea, LocalAsset, Media, Prediction, RequestCluster, utcnow
from . import perf

# --------------------------------------------------------------------------- audience requests
TOPICS = {
    "gtr": ["gtr", "gt-r", "r35", "r34", "godzilla", "جي تي ار"], "supra": ["supra", "سوبرا"],
    "porsche": ["porsche", "911", "gt3", "بورش"], "lamborghini": ["lambo", "lamborghini", "huracan", "urus", "لمبرغيني", "لامبورغيني"],
    "ferrari": ["ferrari", "فيراري"], "bmw_m": ["bmw", "m3", "m4", "m5", "بي ام"], "amg": ["amg", "mercedes", "مرسيدس"],
    "exhaust_sound": ["exhaust", "sound", "flames", "pops", "revs", "صوت", "الصوت", "طقطقه", "طقطقة", "عادم", "اقزوز"],
    "drag_racing": ["drag", "1/4", "quarter mile", "تسارع", "سباق تسارع", "دراق"],
    "rolling_race": ["roll race", "rolling race", "dig", "رول"], "drifting": ["drift", "تفحيط", "دريفت"],
    "bts": ["behind the scenes", "bts", "how you film", "how do you film", "setup", "كواليس", "كيف تصور"],
    "camera_setup": ["camera setup", "what camera", "which camera", "mount", "insta360", "الكاميرا", "الماونت", "كاميرا"],
    "night_cinematic": ["night", "cinematic", "ليل", "سينمائي"], "jdm": ["jdm", "جي دي ام"],
    "editing": ["edit", "editing", "tutorial", "مونتاج", "شرح"], "bic_track": ["bic", "track day", "circuit", "حلبه", "حلبة"],
}
REQUEST_RE = re.compile(r"\b(more|next|part\s*2|pt\s*2|do a|make a|film|post|need|want|please|pls|upload|show)\b|"
                        r"نبي|نبغي|بغينا|ابي|أبي|سو|سوي|صور|نزل|كمل|جزء|ياليت|ليت|ودنا|نتمنى|ممكن", re.I)
GENUINE_MIN_PEOPLE = 3


def audience_requests(db: Session) -> dict:
    since = utcnow() - timedelta(days=180)
    clusters: dict[str, dict] = defaultdict(lambda: {"mentions": 0, "people": set(), "examples": [], "first": None, "last": None})
    for c in db.query(Comment).filter(Comment.from_owner.is_(False), Comment.received_at >= since,
                                      Comment.intent.notin_(("spam", "scam"))).limit(20000):
        text = normalize_arabic((c.text or "").lower())
        is_req = c.intent == "content_request" or REQUEST_RE.search(text)
        topics = [k for k, words in TOPICS.items() if any(normalize_arabic(w) in text for w in words)]
        if c.intent in ("camera_question", "mount_question"):
            topics.append("camera_setup")
        if not topics or not (is_req or c.intent in ("camera_question", "mount_question", "editing_question")):
            continue
        for t in set(topics):
            cl = clusters[t]
            cl["mentions"] += 1
            if c.username:
                cl["people"].add(c.username)  # used only for the distinct count; never stored
            if len(cl["examples"]) < 6:
                cl["examples"].append((c.text or "")[:140])
            ts = c.timestamp or c.received_at
            cl["first"] = min(cl["first"] or ts, ts)
            cl["last"] = max(cl["last"] or ts, ts)
    out = []
    for key, cl in clusters.items():
        people = len(cl["people"])
        genuine = people >= GENUINE_MIN_PEOPLE
        row = db.query(RequestCluster).filter_by(key=key).first() or RequestCluster(key=key, label=key.replace("_", " "))
        row.mentions, row.distinct_commenters, row.examples = cl["mentions"], people, cl["examples"]
        row.first_seen, row.last_seen, row.genuine = cl["first"], cl["last"], genuine
        db.add(row)
        out.append({"key": key, "mentions": cl["mentions"], "people": people, "genuine": genuine})
        if genuine:
            dk = f"request:{key}"
            if not db.query(Idea.id).filter_by(dedupe_key=dk).first():
                db.add(Idea(title=f"Audience demand: more {key.replace('_', ' ')} content", source="audience_requests",
                            dedupe_key=dk, description=f"{people} different commenters asked ({cl['mentions']} mentions).",
                            evidence={"examples": cl["examples"][:3], "people": people}))
    out.sort(key=lambda x: -x["people"])
    return {"clusters": out, "rule": f"'genuine demand' = at least {GENUINE_MIN_PEOPLE} different commenters"}


# --------------------------------------------------------------------------- captions
CAPTION_SCHEMA = {"type": "object", "properties": {
    "what_is_in_the_video": {"type": "string"},
    "options": {"type": "array", "items": {"type": "object", "properties": {
    "style": {"type": "string"}, "opening_line": {"type": "string"}, "content_hashtag": {"type": "string"}},
    "required": ["style", "opening_line", "content_hashtag"], "additionalProperties": False}}},
    "required": ["what_is_in_the_video", "options"], "additionalProperties": False}
STYLES = ["one_word", "two_word", "motorsport", "cinematic", "funny", "casual_en", "bahraini_ar", "bilingual"]


def video_frames(asset: LocalAsset, n: int = 6) -> list[bytes]:
    """JPEG frames that show what actually happens: the strongest moments first, then evenly spread."""
    from pathlib import Path

    from ..media import probe as P
    if not asset or asset.kind != "video" or not Path(asset.path).exists():
        return []
    a = asset.analysis or {}
    dur = float((asset.probe or {}).get("duration") or 0)
    times = [float(m.get("t", 0)) for m in (a.get("strongest_moments") or [])][:3]
    times += [dur * f for f in (0.08, 0.3, 0.55, 0.8)] if dur else []
    out, seen = [], set()
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        for t in times:
            k = round(t)
            if k in seen or len(out) >= n:
                continue
            seen.add(k)
            try:
                fp = P.extract_frame(Path(asset.path), t, Path(td) / f"f{k}.jpg", width=768)
                if fp and Path(fp).exists():
                    out.append(Path(fp).read_bytes())
            except Exception:  # noqa: BLE001
                continue
    return out
CLICHES = ["beast mode", "pure perfection", "speechless", "unleash the beast", "built different", "sound on", "turn it up",
           "no words needed", "absolute unit", "what a machine", "the beast", "king of the road", "dream car"]
CATEGORY_TAG = {"jdm": "#jdm", "supercar": "#supercars", "drag_racing": "#dragracing", "drifting": "#drift",
                "rolling_race": "#rollrace", "track_day": "#trackday", "night_cinematic": "#carsatnight",
                "muscle": "#musclecar", "euro_performance": "#carsofinstagram", "luxury": "#luxurycars"}


def _overused(db: Session) -> list[str]:
    caps = [m.caption or "" for m in db.query(Media).order_by(Media.timestamp.desc()).limit(200)]
    lines = [c.split("\n")[0].strip().lower() for c in caps if c]
    counts: dict[str, int] = defaultdict(int)
    for ln in lines:
        for w in re.findall(r"[a-z']{3,}", ln):
            counts[w] += 1
    return [w for w, n in sorted(counts.items(), key=lambda x: -x[1]) if n >= 4][:30]


def assemble(db: Session, opening: str, content_tag: str | None, facts: dict) -> str:
    """Owner's default format. Camera/mount lines only when verified for this asset."""
    lines = [opening.strip()]
    if settings.get(db, "captions.masha_allah_line"):
        lines.append("ما شاء الله")
    cam = facts.get("camera")
    if cam:
        handle = settings.get(db, "captions.camera_handle")
        tag = "#" + re.sub(r"[^a-z0-9]", "", cam.lower())
        lines.append(f"Camera: {handle} {tag}" if "insta360" in cam.lower() else f"Camera: {cam}")
    if facts.get("mount"):
        lines.append(f"mount: {settings.get(db, 'captions.mount_handle') if 'ghost' in facts['mount'].lower() else facts['mount']}")
    fixed = list(settings.get(db, "captions.fixed_hashtags") or [])
    tags = [t for t in fixed if t][:2]
    extra = content_tag if content_tag and content_tag.startswith("#") else None
    if extra and extra.lower() not in [t.lower() for t in tags]:
        tags.append(extra)
    while len(tags) < 3:
        tags.append("#carsofinstagram" if "#carsofinstagram" not in tags else "#automotive")
    lines.append(" ".join(tags[:3]))
    return "\n".join(lines)


def _fallback_openings(asset: LocalAsset, overused: list[str]) -> list[tuple[str, str]]:
    veh = ((asset.tags or {}).get("vehicle") or {}).get("value") if asset else None
    night = ((asset.tags or {}).get("night") or {}).get("value") if asset else None
    engine = ((asset.tags or {}).get("engine_audio") or {}).get("value") if asset else None
    noun = veh.split()[-1] if veh else ("night run" if night else "this one")
    cands = [("one_word", "Unreal" if not night else "Midnight"), ("two_word", f"{noun} hours" if veh else "Late laps"),
             ("motorsport", "Launch control did its job" if engine else "Clean pull"),
             ("cinematic", "Lights down, engine up" if night else "Golden light, low angle"),
             ("casual_en", f"Had to post this {noun}" if veh else "Had to post this one"),
             ("bahraini_ar", "هذي غير" if not night else "الليل له طعم ثاني"),
             ("bilingual", "Pure sound | صوت غير" if engine else "Clean | نظيف"),
             ("funny", "My neighbours love me" if engine else "Camera survived, barely")]
    return [(s, t) for s, t in cands if not any(o in t.lower() for o in overused)]


def generate_captions(db: Session, asset: LocalAsset | None = None, media: Media | None = None,
                      agent: str = "caption_specialist") -> tuple[list[GeneratedCaption], float]:
    facts = facts_for_asset(db, asset.id) if asset else {}
    overused = _overused(db)
    cat = (((asset.tags if asset else media.tags) or {}).get("category") or {}).get("value") if (asset or media) else None
    scene = (((asset.tags if asset else media.tags) or {}).get("scene") or {}).get("value") if (asset or media) else None
    content_tag = CATEGORY_TAG.get(scene or "") or CATEGORY_TAG.get(cat or "") or "#carsofinstagram"
    history = [m.caption.split("\n")[0] for m in db.query(Media).filter(Media.caption.isnot(None))
               .order_by(Media.timestamp.desc()).limit(30) if m.caption]
    options: list[tuple[str, str, str]] = []
    cost = 0.0
    gen = "deterministic"
    if asset is not None and asset.kind == "video" and asset.status != "analyzed":
        return [], 0.0  # owner 2026-12-16: understand the video first, never caption it blind
    if ai.available(db, "caption"):
        images = []
        if asset is not None and settings.get(db, "ai.allow_cloud_media"):
            from ..ai.router import ImageInput
            images = [ImageInput(data=b) for b in video_frames(asset)]
        rec = (asset.recognition or {}) if asset else {}
        ctx = {"recognised_vehicle": {k: rec.get(k) for k in ("status", "vehicle", "confidence")},
               "hook": ((asset.analysis or {}).get("hook") or {}).get("assessment") if asset else None,
               "tags": (asset.tags if asset else media.tags) or {}, "analysis_summary": {
            k: (asset.analysis or {}).get(k) for k in ("motion", "editing_rhythm", "loop_potential", "exposure")} if asset else {},
               "verified_facts": facts}
        try:
            res = ai.call(db, agent=agent, purpose="image_analysis" if images else "caption", schema=CAPTION_SCHEMA,
                          max_tokens=1200, images=images or None,
                          system=("FIRST look at the attached video frames and the analysis and write what_is_in_the_video: "
                                  "the car(s) you can actually see (colour, type, model only if clearly identifiable or "
                                  "verified), what happens (launch, flyby, drift, flames, night, track, pit lane...). "
                                  "THEN every opening line must be about exactly that - nothing generic, nothing from "
                                  "your head. If you cannot see it, do not write it. "
                                  "Write Instagram caption OPENING LINES for an automotive creator in Bahrain. One short "
                                  "original line each, casual, not AI-sounding, no emojis, minimal punctuation, no hashtags in "
                                  "the line, no cliches (" + ", ".join(CLICHES) + "). Never invent car models, race results, "
                                  "specs or events not in the context. Styles: " + ", ".join(STYLES) +
                                  ". Bahraini Arabic for bahraini_ar. content_hashtag = one relevant hashtag."),
                          user=f"Context: {ctx}\nOwner's recent opening lines (avoid repeating): {ai.untrusted(str(history), 2000)}\n"
                               f"Overused words to avoid: {overused}")
            for o in res.data.get("options", []):
                if o.get("opening_line"):
                    options.append((o.get("style", "casual_en"), o["opening_line"], o.get("content_hashtag") or content_tag))
            cost = float(getattr(res, "cost", 0.0))
            gen = f"{res.provider}:{res.model}" + (f" + {len(images)} frames" if images else " (no frames: cloud media off)")
            if asset is not None and res.data.get("what_is_in_the_video"):
                asset.analysis = {**(asset.analysis or {}), "seen_by_ai": res.data["what_is_in_the_video"][:600]}
        except ai.AIUnavailable:
            pass
    if not options and asset is not None and asset.kind == "video":
        return [], cost  # no generic filler captions for a video nobody looked at
    if not options:
        options = [(s, t, content_tag) for s, t in _fallback_openings(asset, overused)]
    out = []
    for style, line, tag in options[:10]:
        flags = []
        low = line.lower()
        if any(c in low for c in CLICHES):
            flags.append("cliche")
        if any(similarity(line, h) > 0.75 for h in history):
            flags.append("similar to a previous caption")
        text = assemble(db, line, tag, facts)
        gc = GeneratedCaption(asset_id=asset.id if asset else None, media_id=media.id if media else None, style=style,
                              text=text, generator=gen, flags=flags)
        db.add(gc)
        out.append(gc)
    db.flush()
    return out, cost


# --------------------------------------------------------------------------- publish next
def publish_next(db: Session) -> dict:
    acct = active_account(db)
    assets = (db.query(LocalAsset).filter(LocalAsset.status == "analyzed", LocalAsset.kind == "video",
                                          LocalAsset.published_media_id.is_(None), LocalAsset.duplicate_of.is_(None)).all())
    if not assets:
        settings.set_(db, "intel.publish_next", {"items": [], "note": "No analysed unpublished videos yet.",
                                                 "generated_at": utcnow().isoformat()})
        return {"ranked": 0}
    dna = settings.get(db, "intel.content_dna", {}) or {}
    good = {f["feature"]: f["ratio"] for f in dna.get("findings", []) if f["metric"] == "views" and f["verdict"] == "positive association"}
    published = [m for m in db.query(Media).filter(Media.is_story.is_(False)).order_by(Media.timestamp.desc()).limit(30)]
    recent_vehicles = [str(((m.tags or {}).get("vehicle") or {}).get("value") or "").lower() for m in published[:6]]
    requests = {r.key for r in db.query(RequestCluster).filter_by(genuine=True)}
    pt = settings.get(db, "intel.posting_times", {}) or {}
    window = (pt.get("windows") or [None])[0]
    cmp, basis = perf.comparable(db, perf.reels(db)[:200])  # baseline from regular posts (trials left out)
    views = [v for v, _ in cmp.values()]
    ranked = []
    for a in assets:
        an, tags, sc = a.analysis or {}, a.tags or {}, a.scores or {}
        q, hook = float(sc.get("quality", 0.5)), float(sc.get("hook", 0.5))
        reasons, score = [], 0.35 * q + 0.25 * hook
        feats = {"night": (tags.get("night") or {}).get("value"), "engine_audio": (tags.get("engine_audio") or {}).get("value"),
                 "loopable": an.get("loop_potential") == "high", "short_under_15s": (an.get("duration") or 99) < 15,
                 "high_motion": (an.get("motion") or {}).get("intensity") in ("dynamic", "intense")}
        for f, ok in feats.items():
            if ok and f in good:
                score += 0.06 * min(2.0, good[f])
                reasons.append(f"matches your Content DNA ({f.replace('_', ' ')}: x{good[f]} median views)")
        veh = str((tags.get("vehicle") or {}).get("value") or "").lower()
        if veh and recent_vehicles.count(veh) >= 2:
            score -= 0.12
            reasons.append("same vehicle posted recently (fatigue penalty)")
        orig = min((hamming(a.phash, m.phash) for m in published if m.phash and a.phash), default=64)
        if orig <= 10:
            score -= 0.2
            reasons.append("looks very similar to an already published post")
        txt = f"{veh} {(tags.get('scene') or {}).get('value') or ''}"
        hits = [r for r in requests if r.replace("_", " ") in txt or r.split("_")[0] in txt]
        if hits:
            score += 0.08
            reasons.append(f"answers audience requests: {', '.join(hits)}")
        fresh_days = ((utcnow() - (a.captured_at or a.discovered_at)).days)
        if fresh_days <= 7:
            score += 0.05
            reasons.append("fresh footage (last 7 days)")
        if q < 0.45:
            reasons.append("quality issues - fix before posting")
        if hook < 0.45:
            reasons.append("weak opening - see editing suggestions")
        cap = db.query(GeneratedCaption).filter_by(asset_id=a.id).order_by(GeneratedCaption.id.desc()).first()
        conf = "low" if len(views) < 10 else "medium" if len(views) < 30 else "high"
        est = None
        if len(views) >= perf.MIN_SAMPLE:
            vs = sorted(views)
            rel = max(0.4, min(1.8, 0.6 + score))
            est = {"metric": "views at ~72h" if basis == "equal_age" else "lifetime views (like your 30+ day-old posts)", "conservative": round(vs[int(0.25 * (len(vs) - 1))] * rel),
                   "typical": round(median(vs) * rel), "optimistic": round(vs[int(0.75 * (len(vs) - 1))] * rel),
                   "basis": f"your last {len(vs)} measured posts, scaled by opportunity score; wide uncertainty"}
        ranked.append({"asset_id": a.id, "filename": a.filename, "thumb": bool(a.thumb_path),
                       "opportunity_score": round(max(0.0, min(1.0, score)), 3), "confidence": conf,
                       "reasons": reasons or ["solid quality, no strong historical signal either way"],
                       "editing": [r["text"] for r in an.get("recommendations", [])[:4]],
                       "cover": (a.covers or [{}])[0].get("t"), "caption_id": cap.id if cap else None,
                       "caption": cap.text if cap else None, "window": window, "estimate": est,
                       "needs_editing": q < 0.45 or hook < 0.45})
    ranked.sort(key=lambda r: -r["opportunity_score"])
    buckets = []
    pos = 0
    for r in ranked:
        if r["needs_editing"]:
            r["bucket"] = "needs_editing"
        elif pos < 3:
            r["bucket"] = ["publish_first", "publish_second", "publish_third"][pos]
            pos += 1
        else:
            r["bucket"] = "save_for_later"
        buckets.append(r)
        if r["estimate"] and r["bucket"].startswith("publish_"):
            exists = db.query(Prediction).filter_by(asset_id=r["asset_id"], metric="views").first()
            if not exists:
                e = r["estimate"]
                db.add(Prediction(asset_id=r["asset_id"], metric="views", horizon_hours=72, conservative=e["conservative"],
                                  typical=e["typical"], optimistic=e["optimistic"], basis={"basis": e["basis"]}))
        if not r["caption"]:
            from ..jobs.core import enqueue
            enqueue(db, "captions_generate", {"asset_id": r["asset_id"]}, priority=2, dedupe_key=f"cap:{r['asset_id']}")
    out = {"items": buckets, "generated_at": utcnow().isoformat(),
           "note": "Opportunity scores are internal rankings, not probabilities of going viral."}
    settings.set_(db, "intel.publish_next", out)
    activity.log(db, "publishing_strategist", "Publish Next ranking updated", "ok", result=f"{len(buckets)} unpublished videos ranked")
    return {"ranked": len(buckets)}
