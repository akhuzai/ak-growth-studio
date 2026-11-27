"""Reply generation in the owner's voice, grounded in verified facts only."""
from __future__ import annotations

import random
import re

from sqlalchemy.orm import Session

from ..ai import router as ai
from ..models import Comment, CommentAction, Media
from . import voice
from .facts import facts_for_media
from .understand import FACT_FOR_INTENT, build_context

SCHEMA = {
    "type": "object",
    "properties": {
        "should_reply": {"type": "boolean", "description": "false when a like alone is the natural response"},
        "reply": {"type": "string"},
        "uses_facts": {"type": "array", "items": {"type": "string"}},
        "needs_owner": {"type": "boolean", "description": "true if a correct answer needs a fact not in verified_facts"},
        "reason": {"type": "string"},
    },
    "required": ["should_reply", "reply", "uses_facts", "needs_owner", "reason"],
    "additionalProperties": False,
}

SYSTEM = (
    "You draft short public replies to Instagram comments for an automotive photographer/videographer in Bahrain. "
    "Write exactly like the owner's real replies shown in style_examples: short, casual, friendly, natural "
    "Bahraini Arabic for Arabic comments and short casual English for English ones, minimal punctuation, "
    "no emojis unless the owner's examples use them, no hashtags, no links, no @mentions, no marketing tone, "
    "no customer-support phrases, no follow-up questions unless needed. Vary wording - never copy an example verbatim "
    "unless it is a tiny phrase like 'Appreciate it bro'. Facts: you may ONLY state facts present in verified_facts "
    "(camera, mount, location, car, prices...). If the answer needs a missing fact set needs_owner=true and either "
    "write an honest natural non-committal reply without the fact or no reply. Never invent car models, horsepower, "
    "mods, prices, availability, sponsorships, race results, locations or personal experiences. For pricing/booking "
    "you may warmly invite them to contact via DM (e.g. 'حياك تواصل وياي على الخاص') but never claim a DM was sent. "
    "If asked whether replies are automated, do not claim to be human. For emoji-only or tag-a-friend comments "
    "should_reply=false. Return JSON only."
)


def draft(db: Session, c: Comment, u: dict, agent: str = "comment_understanding") -> tuple[dict, float]:
    """Return ({should_reply, reply, needs_owner, reason, generator}, cost)."""
    media = db.get(Media, c.media_id) if c.media_id else None
    facts = facts_for_media(db, media)
    if ai.available(db, "comment_reply"):
        ctx = build_context(db, c)
        examples = [{"comment": e.comment_text, "owner_reply": e.reply_text}
                    for e in voice.retrieve(db, c.text, u.get("intent"), u.get("language"))]
        user = (f"style_profile: {voice.profile(db)}\nstyle_examples (owner-written, trustworthy): {examples}\n"
                f"verified_facts (trustworthy): {facts}\nunderstanding: {u}\n"
                f"post_and_thread_context: {ai.untrusted(str(ctx), 2500)}\n"
                f"comment: {ai.untrusted(c.text, 1000)}\n"
                f"never_use_phrases: {voice.banned_phrases(db)[:40]}")
        try:
            res = ai.call(db, agent=agent, purpose="comment_reply", system=SYSTEM, user=user, schema=SCHEMA,
                          max_tokens=400, cache=False)
            d = dict(res.data)
            d["reply"] = (d.get("reply") or "").strip()
            d["generator"] = f"{res.provider}:{res.model}"
            return d, float(getattr(res, "cost", 0.0))
        except ai.AIUnavailable:
            pass
    return fallback(db, c, u, facts), 0.0


def fallback(db: Session, c: Comment, u: dict, facts: dict[str, str]) -> dict:
    """No AI: reuse the owner's *own* phrasing for simple intents, or answer from a verified fact."""
    intent = u.get("intent")
    lang = u.get("language")
    if intent in FACT_FOR_INTENT and FACT_FOR_INTENT[intent] in facts and intent != "automotive_question":
        return {"should_reply": True, "reply": facts[FACT_FOR_INTENT[intent]], "uses_facts": [FACT_FOR_INTENT[intent]],
                "needs_owner": False, "reason": "answered from verified fact", "generator": "deterministic:fact"}
    if intent in ("pricing_inquiry", "booking_inquiry"):
        ex = [e for e in voice.retrieve(db, c.text, intent, lang, k=10) if e.intent in ("booking_inquiry", "pricing_inquiry")]
        if ex:
            return {"should_reply": True, "reply": _pick_unused(db, ex).reply_text, "uses_facts": [],
                    "needs_owner": False, "reason": "owner's own booking reply", "generator": "deterministic:voice"}
    if intent in ("compliment", "congratulations", "greeting") and u.get("confidence", 0) >= 0.6:
        ex = [e for e in voice.retrieve(db, c.text, intent, lang, k=12)
              if e.intent in ("compliment", "congratulations", "greeting") and e.language == (lang if lang in ("en", "ar") else e.language)]
        if ex:
            return {"should_reply": True, "reply": _pick_unused(db, ex).reply_text, "uses_facts": [],
                    "needs_owner": False, "reason": "owner's own phrasing for a similar comment",
                    "generator": "deterministic:voice"}
    needs = bool(u.get("facts_needed")) and not all(f in facts for f in u.get("facts_needed", []))
    return {"should_reply": False, "reply": "", "uses_facts": [], "needs_owner": needs,
            "reason": "no safe deterministic reply available", "generator": "deterministic"}


def _pick_unused(db: Session, examples: list):
    recent = {(a.payload or {}).get("text", "").strip().lower() for a in
              db.query(CommentAction).filter(CommentAction.action == "reply").order_by(CommentAction.id.desc()).limit(40)}
    fresh = [e for e in examples if e.reply_text.strip().lower() not in recent]
    pool = fresh or examples
    # prefer the top-ranked few, but vary
    return random.choice(pool[:3])


def strip_noise(text: str) -> str:
    t = re.sub(r"\s+", " ", text or "").strip()
    return t.strip('"').strip("'")
