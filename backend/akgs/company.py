"""The studio ("company"): AI employees that turn a raw video into a ready-to-approve Reel.

Owner 2026-12-15: "I just give it the videos. It analyses and understands them, finds the strongest cut, the best
caption, the tags and the collaborators, and uploads the video only with my approval. Most important: the video
keeps 100% of the original quality."

Pipeline per video (one Production row; each run of `advance` moves it forward and is safe to repeat):
  analyzing  - Video Director analyses motion/audio/hook/strongest moments (existing analysis)
  editing    - Editor renders the candidate cuts at source quality (media.creative.quality_args) and picks one;
               the untouched original is always an option and wins when the opening is already strong
  writing    - Caption Writer: captions in the owner's format (intel.content.generate_captions)
  collabs    - Partnerships: collaborators / people tags ONLY from verified facts and the owner's own past
               captions ("Owner: @x" on the same car), never guessed
  scheduling - Publishing Strategist: best measured posting window, if there is evidence
  ready      - one approval card. Nothing is uploaded until the owner approves (PublishItem approved_by_owner).
"""
from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from . import activity, settings
from .models import EditPreview, LocalAsset, Media, Production, PublishItem, utcnow

EMPLOYEES = [
    {"key": "producer", "title": "Producer", "title_ar": "المدير", "does": "Runs each video through the studio and brings you one card to approve."},
    {"key": "video_director", "title": "Video Director", "title_ar": "محلل الفيديو", "does": "Watches the whole video: motion, sound, cuts, light, the strongest moments."},
    {"key": "editor", "title": "Editor", "title_ar": "المونتير", "does": "Makes the candidate cuts at full source quality and picks the strongest."},
    {"key": "caption_specialist", "title": "Caption Writer", "title_ar": "كاتب الكابشن", "does": "Writes captions in your format and voice, with a few chosen hashtags."},
    {"key": "partnerships", "title": "Partnerships", "title_ar": "مسؤول التعاون", "does": "Suggests Collab partners and people tags from facts you confirmed."},
    {"key": "publishing_strategist", "title": "Publishing Strategist", "title_ar": "مسؤول النشر", "does": "Picks the posting time from your measured results; uploads only after you approve."},
]
PROGRESS: dict[int, dict] = {}  # production id -> {pct, step} while an employee is working on it
STAGE_PCT = {"queued": 0, "analyzing": 5, "editing": 45, "writing": 80, "collabs": 88, "scheduling": 95,
             "ready": 100, "approved": 100, "published": 100}


def progress(p: Production) -> dict:
    """Overall % for the whole studio job (analysis 0-45, cuts 45-80, writing ... ready 100)."""
    live = PROGRESS.get(p.id)
    if live and p.stage in ("editing",):
        return live
    if p.stage == "approved" and p.publish_item_id:
        from .ig.publish import PROGRESS as UP
        up = UP.get(p.publish_item_id)
        if up:
            return up
    if p.stage == "analyzing":
        from .media.service import PROGRESS as AP
        ap = AP.get(p.asset_id)
        if ap:
            return {"pct": 5 + int(ap["pct"] * 0.4), "step": ap["step"]}
        return {"pct": 5, "step": "waiting in line for analysis · ينتظر دوره"}
    return {"pct": STAGE_PCT.get(p.stage, 0), "step": p.stage}


STAGES = ["queued", "analyzing", "editing", "writing", "collabs", "scheduling", "ready", "approved", "published"]
HANDLE = re.compile(r"@([A-Za-z0-9._]{2,30})")


def _step(p: Production, employee: str, step: str, status: str = "done", note: str | None = None) -> None:
    p.steps = [*(p.steps or []), {"at": utcnow().isoformat(timespec="seconds"), "employee": employee, "step": step,
                                  "status": status, "note": note}]
    p.updated_at = utcnow()


def create(db: Session, asset: LocalAsset, *, by: str = "owner") -> Production:
    """Start (or return the running) production for a video."""
    p = (db.query(Production).filter(Production.asset_id == asset.id,
                                     Production.stage.notin_(("rejected", "failed", "published"))).first())
    if p:
        return p
    p = Production(asset_id=asset.id, stage="queued")
    db.add(p)
    db.flush()
    _step(p, "producer", f"New video received: {asset.filename}", note="started by you" if by == "owner" else "new file in your folder")
    from .jobs.core import enqueue
    enqueue(db, "company_produce", {"production_id": p.id}, priority=4, dedupe_key=f"produce:{p.id}")
    return p


# --------------------------------------------------------------------------- editor
def pick_cut(asset: LocalAsset, previews: list[EditPreview]) -> tuple[int | None, list[dict]]:
    """Choose the strongest version. The original file is always an option and is preferred when the opening
    is already strong (no re-encode at all = exactly the original quality)."""
    a = asset.analysis or {}
    hook = a.get("hook") or {}
    dur = float((asset.probe or {}).get("duration") or a.get("duration") or 0)
    weak_open = bool(hook.get("black_start")) or (hook.get("relative_motion_0_3s") or 1) < 0.6 \
        or (hook.get("strongest_moment_s") or 0) >= 3
    best_s = float(hook.get("strongest_moment_s") or 0)
    options = [{"preview_id": None, "label": "Original (untouched)", "duration": round(dur, 1), "cover_s": round(best_s, 1),
                "why": "the file exactly as you filmed/edited it - not re-encoded",
                "score": 1.0 if not weak_open else 0.6}]
    order = {"stronger_opening": 0.9, "short_cut": 0.75, "engine_sound": 0.72, "highlight_compilation": 0.7,
             "loop_version": 0.65, "slow_motion": 0.5, "vertical_9x16": 0.55}
    for ep in previews:
        if ep.status != "done" or not ep.output_path or not Path(ep.output_path).exists():
            continue
        segs = ep.segments or []
        d = round(sum(b - a_ for a_, b in segs), 1) if segs else None
        score = order.get(ep.variant, 0.5)
        if weak_open and ep.variant == "stronger_opening":
            score = 1.1
        if dur > 90 and ep.variant in ("short_cut", "highlight_compilation"):
            score += 0.3  # long uploads: a tight cut usually holds viewers better
        # cover: the strongest moment, measured inside this cut's timeline
        cover, t = 0.0, 0.0
        for a_, b in segs:
            if a_ <= best_s <= b:
                cover = t + (best_s - a_)
                break
            t += b - a_
        options.append({"preview_id": ep.id, "label": ep.variant.replace("_", " ").capitalize(), "duration": d,
                        "cover_s": round(cover, 1),
                        "why": ep.rationale or "", "score": round(score, 2)})
    options.sort(key=lambda o: -o["score"])
    return options[0]["preview_id"], options


# --------------------------------------------------------------------------- caption format
TAG = re.compile(r"#[\w\u0600-\u06FF]+")


def with_footer(db: Session, text: str) -> str:
    """Owner's fixed caption ending (company.caption_footer) + a few hashtags that fit this video.
    The AI's own credit lines are dropped so the camera/mount block appears exactly once, as he wrote it."""
    footer = (settings.get(db, "company.caption_footer") or "").strip()
    if not footer:
        return text
    fixed = {t.lower() for t in TAG.findall(footer)}
    extra: list[str] = []
    body_lines = []
    for line in (text or "").splitlines():
        low = line.strip().lower()
        if low.startswith(("camera", "mount", "cam:", "📷")) or "@insta360" in low or "@theghostmount" in low:
            continue
        tags = TAG.findall(line)
        for t in tags:
            if t.lower() not in fixed and t.lower() not in {e.lower() for e in extra}:
                extra.append(t)
        rest = TAG.sub("", line).strip()
        if rest or not tags:
            body_lines.append(TAG.sub("", line).rstrip() if tags else line.rstrip())
    body = "\n".join(l for l in body_lines if l.strip() not in (".", "·", "-")).strip()
    body = re.sub(r"\n{3,}", "\n\n", body)
    n = int(settings.get(db, "company.extra_hashtags") or 0)
    lines = footer.splitlines()
    if extra[:n]:
        lines[-1] = (lines[-1] + " " + " ".join(extra[:n])).strip()
    return (body + "\n\n" + "\n".join(lines)).strip()[:2200]


# --------------------------------------------------------------------------- partnerships
def suggest_collabs(db: Session, asset: LocalAsset) -> tuple[list[dict], list[dict]]:
    """Collaborators and people tags from verified facts and the owner's own past captions only."""
    from .comments.facts import facts_for_asset
    facts = facts_for_asset(db, asset.id)
    collabs: list[dict] = []
    seen: set[str] = set()

    def add(lst, user, why):
        u = user.lstrip("@").lower()
        if u and u not in seen and len(lst) < 3:
            seen.add(u)
            lst.append({"username": u, "why": why})

    for key in ("owner_of_car", "driver"):
        for h in HANDLE.findall(facts.get(key, "")):
            add(collabs, h, f"{key.replace('_', ' ')} (fact you confirmed)")
    veh = (asset.tags or {}).get("vehicle") or {}
    # only a car you confirmed, or a confident recognition, is used to look up earlier credits
    car = facts.get("car") or (veh.get("value") if veh.get("verified") or (asset.recognition or {}).get("status") == "likely" else None)
    if car:
        for m in db.query(Media).filter(Media.caption.isnot(None)).order_by(Media.timestamp.desc()).limit(400):
            cap = m.caption or ""
            if str(car).lower() in cap.lower():
                for h in re.findall(r"(?:owner|driver)\s*[:\-]?\s*@([A-Za-z0-9._]{2,30})", cap, re.I):
                    add(collabs, h, f"you credited them on an earlier post of this {car}")
    tags: list[dict] = []
    cam_handle = (settings.get(db, "captions.camera_handle") or "").strip()
    mount_handle = (settings.get(db, "captions.mount_handle") or "").strip()
    if cam_handle.startswith("@"):
        add(tags, cam_handle, "you credit your camera on every post")
    if mount_handle.startswith("@"):
        add(tags, mount_handle, "you credit your mount on every post")
    return collabs, tags


# --------------------------------------------------------------------------- strategist
def suggest_time(db: Session) -> tuple[object | None, str]:
    pt = settings.get(db, "intel.posting_times", {}) or {}
    wins = pt.get("windows") or []
    if not wins:
        return None, "No measured posting window yet - post when you like."
    w = wins[0]
    now_bh = utcnow() + timedelta(hours=3)
    for add in range(0, 8):
        day = now_bh + timedelta(days=add)
        if day.weekday() != w["dow"]:
            continue
        t = day.replace(hour=int(w["start_hour"]), minute=0, second=0, microsecond=0)
        if t > now_bh + timedelta(minutes=30):
            names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
            return t - timedelta(hours=3), (f"{names[w['dow']]} {w['start_hour']:02d}:00-{w['end_hour']:02d}:00 Bahrain: "
                                            f"your best measured window ({w['relative_median']}x your median, n={w['n']})")
    return None, "Best window is not in the next week."


# --------------------------------------------------------------------------- the pipeline
def advance(db: Session, p: Production) -> dict:
    """Move one production forward as far as it can go now. Returns {'wait': seconds} when it must wait."""
    from .intel import content
    from .media import creative
    from .media import service as media
    a = db.get(LocalAsset, p.asset_id)
    if not a or not Path(a.path).exists():
        p.stage, p.error = "failed", "the video file is no longer there"
        _step(p, "producer", "Video file missing", "failed", a.path if a else None)
        return {"failed": p.error}
    if a.kind != "video":
        p.stage, p.error = "failed", "only videos go through the studio"
        return {"failed": p.error}
    if p.stage in ("queued", "analyzing"):
        if a.status != "analyzed" or not a.analysis:
            if p.stage != "analyzing":
                p.stage = "analyzing"
                _step(p, "video_director", "Watching the video", "running")
            from .jobs.core import enqueue
            enqueue(db, "analyze_asset", {"asset_id": a.id}, priority=5, dedupe_key=f"analyze:{a.id}")
            return {"wait": 60}
        hook = (a.analysis or {}).get("hook") or {}
        _step(p, "video_director", "Video analysed",
              note="; ".join(hook.get("assessment") or [])[:300] or None)
        p.stage = "editing"
    if p.stage == "editing":
        plans = creative.plan_variants(a.analysis or {}, a.probe or {})
        out_dir = media._paths(a.id)["previews"]
        made = 0
        todo = plans[:4]
        for k, pl in enumerate(todo):
            PROGRESS[p.id] = {"pct": 45 + int(35 * k / max(1, len(todo))),
                              "step": f"cutting version {k + 1} of {len(todo)} (lossless) · يقص النسخة {k + 1} من {len(todo)}"}
            ep = db.query(EditPreview).filter_by(asset_id=a.id, variant=pl["variant"]).first()
            if ep and ep.status == "done":
                continue
            if not ep:
                ep = EditPreview(asset_id=a.id, variant=pl["variant"], segments=pl["segments"], rationale=pl["rationale"])
                db.add(ep)
                db.flush()
            try:
                res = creative.render_variant(Path(a.path), pl, out_dir, a.probe or {})
                ep.output_path, ep.otio_path, ep.ffmpeg_cmd, ep.status = res["output"], res["otio"], res["ffmpeg_cmd"], "done"
                ep.rationale = f"{pl['rationale']} · quality: {res.get('quality', '')}"
                made += 1
            except Exception as e:  # noqa: BLE001
                ep.status, ep.error = "failed", str(e)[:500]
        PROGRESS.pop(p.id, None)
        previews = db.query(EditPreview).filter_by(asset_id=a.id).all()
        p.best_preview_id, p.options = pick_cut(a, previews)
        best = p.options[0]
        _step(p, "editor", f"Picked: {best['label']}", note=f"{best['why']} ({len(p.options)} versions compared, "
                                                            f"{made} rendered at full source quality)")
        p.stage = "writing"
    if p.stage == "writing":
        try:
            caps, _cost = content.generate_captions(db, asset=a)
        except Exception as e:  # noqa: BLE001
            caps = []
            _step(p, "caption_specialist", "Caption writing failed", "failed", str(e)[:200])
        good = [c for c in caps if not c.flags] or caps
        p.captions = [{"style": c.style, "text": with_footer(db, c.text)} for c in good[:4]]
        seen = (a.analysis or {}).get("seen_by_ai")
        if not p.captions:
            _step(p, "caption_specialist", "No caption yet - the AI could not look at the video", "failed",
                  "turn on AI (and 'allow sending frames to cloud AI' in Settings > AI) then press Make new options")
        else:
            _step(p, "caption_specialist", f"{len(p.captions)} caption option(s) written from what is in the video",
                  note=(f"saw: {seen}" if seen else p.captions[0]["text"].split("\n")[0][:120]))
        p.stage = "collabs"
    if p.stage == "collabs":
        p.collaborators, p.user_tags = suggest_collabs(db, a)
        _step(p, "partnerships", f"{len(p.collaborators)} Collab suggestion(s), {len(p.user_tags)} people tag(s)",
              note="only from facts you confirmed and your own past captions" if (p.collaborators or p.user_tags)
              else "nothing confirmed to suggest - add the car owner as a fact to get a Collab suggestion")
        p.stage = "scheduling"
    if p.stage == "scheduling":
        p.suggested_time, p.time_note = suggest_time(db)
        _step(p, "publishing_strategist", "Posting time", note=p.time_note)
        p.stage = "ready"
        p.summary = (f"{a.filename}: {p.options[0]['label'] if p.options else 'original'}, "
                     f"{len(p.captions)} captions, {len(p.collaborators)} collab ideas")
        _step(p, "producer", "Ready for your approval", "waiting")
        activity.notify(db, "studio_ready", "A video is ready for your approval · فيديو جاهز لموافقتك", a.filename,
                        ref={"production": p.id}, dedupe_key=f"studio_ready:{p.id}")
    return {"stage": p.stage}


def approve(db: Session, p: Production, *, preview_id: int | None, caption: str, collaborators: list[str],
            user_tags: list[str], scheduled_for, trial: bool = False, cover_s: float | None = None) -> PublishItem:
    """The owner's approval: the only way a studio video gets uploaded."""
    if p.stage != "ready":
        raise ValueError(f"this video is '{p.stage}', not ready for approval")
    if preview_id is not None:
        ep = db.get(EditPreview, preview_id)
        if not ep or ep.asset_id != p.asset_id or ep.status != "done":
            raise ValueError("that cut is not available")
    caption = (caption or "").strip()
    if not caption:
        raise ValueError("a caption is needed")
    if len(caption) > 2200:
        raise ValueError("Instagram captions are limited to 2,200 characters")
    clean = lambda xs: [x.strip().lstrip("@") for x in xs if x and x.strip()]  # noqa: E731
    collaborators = clean(collaborators)[:3]
    item = PublishItem(asset_id=p.asset_id, caption=caption, mode="approved_queue", approved_by_owner=True,
                       scheduled_for=scheduled_for, trial=trial, preview_id=preview_id,
                       collaborators=collaborators, user_tags=clean(user_tags)[:20],
                       thumb_offset_ms=int(max(0.0, cover_s) * 1000) if cover_s is not None else None)
    db.add(item)
    db.flush()
    p.publish_item_id, p.stage = item.id, "approved"
    _step(p, "producer", "Approved by you", note=("scheduled" if scheduled_for else "uploading now"))
    from .jobs.core import enqueue
    enqueue(db, "publish_execute", {}, priority=6, dedupe_key="publish_execute",
            run_after=scheduled_for or utcnow(), trigger="owner")
    return item


def sync_published(db: Session) -> None:
    """Mark productions whose upload finished (or failed) so the board shows the truth."""
    for p in db.query(Production).filter(Production.stage == "approved").all():
        item = db.get(PublishItem, p.publish_item_id) if p.publish_item_id else None
        if not item:
            continue
        if item.status == "published":
            p.stage = "published"
            _step(p, "publishing_strategist", "Published on Instagram", note=item.published_ig_media_id)
        elif item.status == "failed":
            p.stage, p.error = "ready", item.error
            _step(p, "publishing_strategist", "Upload failed - back to you", "failed", item.error)
        elif item.status == "pending" and (item.error or "").startswith("Switch '") and (
                item.scheduled_for is None or item.scheduled_for <= utcnow()):
            # blocked by an owner switch (for example Trial Reels are off): it would sit on "uploading" forever
            why = ("Trial Reels are switched off - untick Trial Reel and approve again · "
                   "الريلز التجريبي مقفل، شيل علامة Trial Reel ووافق من جديد"
                   if "trial_reels" in item.error else item.error)
            item.status, item.error = "failed", why
            p.stage, p.error = "ready", why
            _step(p, "publishing_strategist", "Not uploaded - back to you", "failed", why)
