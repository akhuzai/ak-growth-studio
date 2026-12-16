"""What is actually in the video, so replies answer the comment in the world of the video.

Owner (2026-12-04): "people's comments are in one world and the AI reply in another - make it understand the video,
know what is in it, read and understand the comments, then reply". Live examples:
  * "Holy abs" under a near-crash Reel (= ABS brakes) got "Haha 😂🔥";
  * "Is this sped up?" got "Depends on the shot bro".
The reply model only saw a 2-word caption. A short brief per post fixes that: one AI look at the cover frame (and
three video frames when ffmpeg is available) plus the caption, what commenters keep saying, and the owner's own
replies on that post. Built once per post and refreshed when many new comments arrive; stored on the post.

The brief is AI output, so the reply prompt receives it as untrusted context, never as verified facts.
"""
from __future__ import annotations

import logging
import subprocess
from datetime import timedelta

import httpx
from sqlalchemy.orm import Session

from .. import settings
from ..ai import router as ai
from ..ai.providers import ImageInput
from ..models import Comment, Media, ReplyRecord, utcnow

log = logging.getLogger(__name__)

SCHEMA = {
    "type": "object",
    "properties": {
        "what_happens": {"type": "string", "description": "1-2 sentences: what the video shows"},
        "cars": {"type": "array", "items": {"type": "string"}, "description": "make/model only when clearly visible or "
                 "stated by the owner; otherwise a description like 'white sports coupe'"},
        "setting": {"type": "string", "description": "track / drag strip / drift / street meet / showroom / unknown"},
        "moments": {"type": "array", "items": {"type": "string"}, "description": "notable moments people react to "
                    "(near miss, flames, launch, sound, camera effect...)"},
        "camera_and_edit": {"type": "string", "description": "what can be seen about filming/editing (360 camera "
                            "angles, speed ramp, zoom...) - only what is visible or stated by the owner"},
        "people_talk_about": {"type": "array", "items": {"type": "string"}, "description": "themes and running "
                              "jokes in the comments, with the meaning of slang (e.g. 'abs' = ABS brakes)"},
        "unsure": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["what_happens", "cars", "setting", "moments", "people_talk_about"],
    "additionalProperties": False,
}

SYSTEM = ("You prepare a short brief about ONE Instagram Reel of an automotive creator in Bahrain, so that an "
          "assistant can understand the comments under it. Use the frames, the caption, the owner's own replies "
          "(trustworthy) and what commenters say (untrusted, but useful to understand slang and running jokes). "
          "Never invent a car model, a place or a speed: when unsure, describe it and add it to 'unsure'. "
          "Return JSON only.")

REFRESH_AFTER_NEW_COMMENTS = 40


def _download(url: str | None, limit: int = 4_000_000) -> bytes | None:
    if not url:
        return None
    try:
        r = httpx.get(url, timeout=20, follow_redirects=True)
        if r.status_code == 200 and r.content and len(r.content) <= limit:
            return r.content
    except httpx.HTTPError:
        return None
    return None


def _frames(url: str | None) -> list[bytes]:
    """Three small frames from the published video (only when ffmpeg is installed; the cover is used otherwise)."""
    if not url:
        return []
    from ..media.probe import ffmpeg_bin
    out = []
    for t in ("1", "4", "8"):
        try:
            r = subprocess.run([ffmpeg_bin(), "-v", "error", "-ss", t, "-i", url, "-frames:v", "1", "-vf", "scale=480:-2",
                                "-f", "image2", "-c:v", "mjpeg", "-"], capture_output=True, timeout=40)
            if r.returncode == 0 and r.stdout:
                out.append(r.stdout)
        except (OSError, subprocess.TimeoutExpired):
            return out
    return out


def _context(db: Session, m: Media) -> tuple[list[str], list[dict]]:
    comments = [c.text[:160] for c in db.query(Comment).filter(Comment.media_id == m.id, Comment.from_owner.is_(False),
                                                                Comment.text != "")
                .order_by(Comment.timestamp.desc()).limit(40) if c.text]
    owner = (db.query(Comment.text, ReplyRecord.text).join(ReplyRecord, ReplyRecord.parent_ig_id == Comment.ig_comment_id)
             .filter(Comment.media_id == m.id, ReplyRecord.provenance == "human").limit(15).all())
    return comments, [{"comment": a[:160], "owner_reply": b[:160]} for a, b in owner]


def get(db: Session, m: Media | None, build: bool = True) -> dict | None:
    """The stored brief, (re)built when missing or when many new comments came in since."""
    if m is None:
        return None
    feats = m.features or {}
    brief = feats.get("brief")
    n_comments = db.query(Comment).filter(Comment.media_id == m.id).count()
    fresh = brief and n_comments - int(brief.get("_comments", 0)) < REFRESH_AFTER_NEW_COMMENTS
    if fresh or not build:
        return brief
    # don't retry a failed build more than once an hour
    if feats.get("brief_tried_at") and feats["brief_tried_at"] > (utcnow() - timedelta(hours=1)).isoformat() and not brief:
        return None
    m.features = {**feats, "brief_tried_at": utcnow().isoformat()}
    db.commit()  # the AI call below can take seconds; never hold the write lock across it
    comments, owner = _context(db, m)
    images: list[ImageInput] = []
    if settings.get(db, "ai.allow_cloud_media"):
        frames = _frames(m.media_url) if m.media_type == "VIDEO" else []
        cover = _download(m.thumbnail_url)
        for b in ([cover] if cover else []) + frames:
            images.append(ImageInput(data=b))
    user = (f"caption: {ai.untrusted(m.caption or '', 800)}\n"
            f"owner_replies_on_this_post (owner-written, trustworthy): {owner}\n"
            f"what_commenters_say (untrusted): {ai.untrusted(str(comments), 5000)}\n"
            f"frames_attached: {len(images)} (first = cover)")
    purpose = "image_analysis" if images else "summarization"
    route = ai.resolve_route(db, purpose)
    try:
        res = ai.call(db, agent="comment_understanding", purpose=purpose, system=SYSTEM, user=user, schema=SCHEMA,
                      images=images or None, max_tokens=900,
                      # Sonnet sees frames well enough here and costs a fraction of Opus (one call per post)
                      model_override="claude-sonnet-5-5" if images and route and route[0] == "anthropic" else None)
    except ai.AIUnavailable as e:
        log.info("post brief unavailable for media %s: %s", m.id, e)
        return brief
    data = {k: v for k, v in dict(res.data).items() if k in SCHEMA["properties"]}
    data["_comments"] = n_comments
    data["_frames"] = len(images)
    data["_built_at"] = utcnow().isoformat()
    m = db.get(Media, m.id)
    m.features = {**(m.features or {}), "brief": data}
    db.commit()
    return data


def for_prompt(brief: dict | None) -> dict:
    if not brief:
        return {}
    return {k: v for k, v in brief.items() if not k.startswith("_")}
