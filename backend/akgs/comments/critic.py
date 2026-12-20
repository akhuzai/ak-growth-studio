"""Self-check: a written reply is read once more, as a careful editor would, before it is posted.

The deterministic QC (quality.py) already blocks invented values, banned phrases, wrong language and repeats.
This second look asks what QC cannot: does the reply answer what the person meant, is it generic, does it sound
like the owner, could it start trouble, and did this same person already get this exact reply.
Verdicts: post | rewrite (one more draft with the fix) | like_only. Emoji-only and deterministic replies skip it.
A cheap model is used (route: comment_classification); when AI is off the reply is posted on QC alone.
"""
from __future__ import annotations

import re

from sqlalchemy.orm import Session

from .. import settings
from ..ai import router as ai
from ..models import Comment, Media
from .facts import facts_for_media

SCHEMA = {
    "type": "object",
    "properties": {
        "answers_the_comment": {"type": "boolean", "description": "the reply responds to what the person actually meant"},
        "invents_facts": {"type": "boolean", "description": "states a number, model, place, price, date, result or experience "
                                                             "that is not in verified_facts"},
        "generic": {"type": "boolean", "description": "could be pasted under any comment"},
        "wrong_language": {"type": "boolean"},
        "sounds_like_owner": {"type": "boolean", "description": "short, casual, friendly, like the owner's examples"},
        "risky": {"type": "boolean", "description": "could offend, promise something, argue, or reveal private info"},
        "verdict": {"type": "string", "enum": ["post", "rewrite", "like_only"]},
        "fix": {"type": "string", "description": "if rewrite: one short instruction what to change, else ''"},
    },
    "required": ["answers_the_comment", "invents_facts", "generic", "wrong_language", "sounds_like_owner", "risky",
                 "verdict", "fix"],
    "additionalProperties": False,
}
SYSTEM = (
    "You are the last check before an automatic public reply is posted under an Instagram comment on an automotive "
    "videographer's post in Bahrain. Read the comment, what it was understood to mean, the post caption and the "
    "verified facts, then judge the drafted reply. verdict=post when it fits; rewrite when it misses the meaning, is "
    "generic, is in the wrong language, does not sound like the owner, or states something not in verified_facts "
    "(say in fix what to change, in one short sentence); like_only when any reply would be a bad idea (hostile thread, "
    "risky topic). Short casual replies and emojis are fine - do not ask for longer replies. Return only the JSON."
)
_NORM = re.compile(r"[\s\W_]+", re.U)


def _norm(t: str | None) -> str:
    return _NORM.sub("", (t or "").lower())


def review(db: Session, c: Comment, u: dict, reply_text: str, *, understood_as: str | None = None,
           already_got: list[str] | None = None, agent: str = "comment_understanding") -> tuple[dict, float]:
    # free and deterministic, so it runs even when the AI self-check is switched off
    if already_got and _norm(reply_text) in {_norm(x) for x in already_got if x}:
        return {"verdict": "rewrite", "fix": "this person already got exactly this reply before - write something different",
                "deterministic": True}, 0.0
    if not settings.get(db, "comments.self_check", True):
        return {"verdict": "post", "skipped": "self-check is off"}, 0.0
    if not ai.available(db, "comment_classification"):
        return {"verdict": "post", "skipped": "AI unavailable"}, 0.0
    media = db.get(Media, c.media_id) if c.media_id else None
    user = (f"post_caption: {(media.caption or '')[:400] if media else ''}\n"
            f"verified_facts (trustworthy): {facts_for_media(db, media)}\n"
            f"understood_as: {understood_as or u.get('meaning') or ''}\n"
            f"comment_language: {u.get('language')}\n"
            f"the_comment: {ai.untrusted(c.text, 800)}\n"
            f"drafted_reply: {ai.untrusted(reply_text, 400)}")
    try:
        res = ai.call(db, agent=agent, purpose="comment_classification", system=SYSTEM, user=user, schema=SCHEMA,
                      max_tokens=300, cache=False)
    except ai.AIUnavailable as e:
        return {"verdict": "post", "skipped": f"AI unavailable: {e}"}, 0.0
    data = dict(res.data or {})
    verdict = data.get("verdict") if data.get("verdict") in ("post", "rewrite", "like_only") else "post"
    if data.get("risky") is True:
        verdict = "like_only"
    elif data.get("invents_facts") is True and verdict == "post":
        verdict, data["fix"] = "rewrite", "remove anything that is not in verified_facts"
    data["verdict"] = verdict
    data["fix"] = str(data.get("fix") or "")[:200]
    return data, float(getattr(res, "cost", 0.0))
