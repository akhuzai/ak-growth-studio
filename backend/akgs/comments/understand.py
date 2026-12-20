"""Contextual comment understanding.

Primary path: an AI classifier that sees the comment *in context* (the media, caption,
verified vehicle/equipment facts, the thread, previous owner replies). Fallback path when AI
is unavailable: a conservative heuristic classifier whose low-confidence outputs never
trigger written replies on their own.
"""
from __future__ import annotations

import re

from sqlalchemy.orm import Session

from ..ai import router as ai
from ..models import Comment, Media, ReplyRecord
from .facts import facts_for_media
from .lang import detect, is_emoji_only, normalize_arabic
from .safety import Screen

INTENTS = [
    "compliment", "congratulations", "greeting", "automotive_question", "camera_question", "mount_question",
    "editing_question", "race_question", "location_question", "booking_inquiry", "pricing_inquiry",
    "sponsorship_inquiry", "content_request", "friendly_joke", "constructive_criticism", "negative",
    "spam", "scam", "sensitive", "legal", "complaint", "accusation", "safety_question", "bot_or_ai_question",
    "tag_friend", "emoji_reaction", "unknown",
]
FACT_FOR_INTENT = {"camera_question": "camera", "mount_question": "mount", "location_question": "location",
                   "automotive_question": "car", "editing_question": "editing", "race_question": "race"}

SCHEMA = {
    "type": "object",
    "properties": {
        "language": {"type": "string", "enum": ["en", "ar", "mixed", "emoji", "other"]},
        "dialect": {"type": "string"},
        "meaning": {"type": "string", "description": "one short sentence: what the commenter actually means"},
        "sentiment": {"type": "string", "enum": ["positive", "neutral", "negative", "mixed"]},
        "intent": {"type": "string", "enum": INTENTS},
        "humor": {"type": "boolean"},
        "sarcasm": {"type": "boolean"},
        "is_question": {"type": "boolean"},
        "facts_needed": {"type": "array", "items": {"type": "string"},
                         "description": "fact keys a correct answer needs, e.g. camera, mount, location, car, price, availability"},
        "content_request_subject": {"type": "string", "description": "if they ask for more of something, what (short) else ''"},
        "risk": {"type": "string", "enum": ["low", "spam", "elevated", "high"]},
        "reply_could_cause_harm": {"type": "boolean"},
        "confidence": {"type": "number"},
    },
    "required": ["language", "dialect", "meaning", "sentiment", "intent", "humor", "sarcasm", "is_question",
                 "facts_needed", "content_request_subject", "risk", "reply_could_cause_harm", "confidence"],
    "additionalProperties": False,
}

SYSTEM = (
    "You classify public Instagram comments left on the posts of an automotive photographer/videographer "
    "in Bahrain (account owner). Comments may be English, Arabic, Bahraini/Gulf dialect, Arabizi or emoji. "
    "Use the full context (post caption, verified facts, thread) - not keywords - to infer the real meaning, "
    "humour and sarcasm. 'tag_friend' = mainly tags another user. Questions about whether replies are "
    "automated = bot_or_ai_question. Return only the JSON."
)


def build_context(db: Session, c: Comment) -> dict:
    media = db.get(Media, c.media_id) if c.media_id else None
    facts = facts_for_media(db, media)
    thread = []
    if c.parent_ig_id:
        parent = db.query(Comment).filter_by(ig_comment_id=c.parent_ig_id).first()
        if parent:
            thread.append({"who": "owner" if parent.from_owner else "commenter", "text": parent.text[:300]})
        for r in db.query(Comment).filter_by(parent_ig_id=c.parent_ig_id).order_by(Comment.timestamp).limit(10):
            if r.id != c.id:
                thread.append({"who": "owner" if r.from_owner else "commenter", "text": r.text[:200]})
    owner_replies = [r.text for r in db.query(ReplyRecord).filter(ReplyRecord.parent_ig_id == c.ig_comment_id)]
    tags = (media.tags or {}) if media else {}
    return {
        "media": {
            "type": media.media_product_type if media else None,
            "caption": (media.caption or "")[:600] if media else "",
            "vehicle": tags.get("vehicle"), "category": tags.get("category"),
            "analysis_level": media.analysis_level if media else None,
        },
        "verified_facts": facts,
        "commenter": _commenter_short(db, c),
        "thread": thread,
        "owner_replies_to_this": owner_replies,
    }


def _commenter_short(db: Session, c: Comment) -> dict:
    """How well the account knows this person (earlier public comments) - a regular's joke reads differently."""
    if not c.username:
        return {}
    from .brain import tier_for
    earlier = db.query(Comment.id).filter(Comment.username == c.username, Comment.from_owner.is_(False),
                                          Comment.id != c.id).count()
    return {"tier": tier_for(earlier), "earlier_comments": earlier}


# --------------------------------------------------------------------------- heuristic fallback
_Q = re.compile(r"[?؟]|\b(what|which|where|how|when|who|is it|can you|do you)\b|شنو|شنهو|وين|كيف|شلون|متى|ليش|بكم|شقد|هل|اي\s", re.I)
_RULES: list[tuple[str, str]] = [
    ("pricing_inquiry", r"\b(price|how much|cost|rate|charge)\b|بكم|كم السعر|سعر|شقد|كم ياخذ|كم تاخذ"),
    ("booking_inquiry", r"\b(book|hire|available|shoot my|film my|photoshoot|session)\b|تصورني|تصور سيارتي|حجز|موعد|متوفر|اتواصل"),
    ("sponsorship_inquiry", r"\b(sponsor|collab|collaboration|partnership|brand deal|ambassador)\b|رعايه|رعاية|تعاون"),
    ("camera_question", r"\b(camera|cam|lens|insta360|gopro|sony|canon|nikon|dji|what.*(shot|filmed) (on|with))\b|كاميرا|الكاميرا|عدسه|عدسة|شنو صورت"),
    ("mount_question", r"\b(mount|suction|rig|ghost ?mount|selfie stick)\b|ستاند|حامل|ماونت"),
    ("editing_question", r"\b(edit|editing|app|preset|lut|color grade|capcut|premiere|davinci|lightroom)\b|مونتاج|تعديل|برنامج|ايديت"),
    ("location_question", r"\b(where|location|which track|which circuit)\b|وين|المكان|اي حلبه|الحلبه|الحلبة"),
    ("race_question", r"\b(who won|time|1/4|quarter mile|et|trap|lap time|result)\b|منو فاز|منو غلب|كم سوى|التايم"),
    ("automotive_question", r"\b(hp|horsepower|whp|engine|turbo|tune|mods?|exhaust|what car|which car|model|year)\b|كم حصان|المكينه|المكينة|تيربو|شنو السياره|شنو السيارة|اي سياره|موديل"),
    ("content_request", r"\b(more|next|part 2|pt 2|do a|make a|film the|post more|need more|we want)\b|نبي|نبغي|بغينا|ابي|أبي|سو لنا|صور لنا|نزل|كمل|جزء ثاني"),
    ("congratulations", r"\b(congrats|congratulations|well deserved)\b|مبروك|الف مبروك|ألف مبروك"),
    ("greeting", r"^(hi|hey|hello|yo|salam|salaam)\b|السلام عليكم|سلام|مرحبا|هلا"),
    ("compliment", r"\b(amazing|insane|fire|sick|clean|beautiful|great|awesome|crazy|love|nice|perfect|best|legend|goat|beast|wow|dope|mad|epic)\b|ماشاء الله|ما شاء الله|مشاء الله|جميل|حلو|روعه|روعة|خطير|يجنن|ابداع|إبداع|كفو|وحش|فخم|تحفه|تحفة|يعطيك العافيه|يعطيك العافية|فنان|احترافي|mashallah"),
    ("constructive_criticism", r"\b(would be better|could be better|suggest|too (long|short|fast|slow|dark|loud)|should have|tip)\b|لو كان|احسن لو|اقتراح|طويل وايد|قصير"),
    ("negative", r"\b(boring|bad|worst|ugly|overrated|mid|cringe|fake|hate)\b|سيء|سيئ|ممل|خايس|مو حلو|مب حلو"),
    ("bot_or_ai_question", r"\b(bot|ai|automated|chatgpt|robot)\b|بوت|ذكاء اصطناعي|رد آلي|رد الي"),
    ("legal", r"\b(lawyer|sue|lawsuit|legal action|copyright|stolen|stole my)\b|محامي|قضيه|قضية|سرقت|حقوق"),
    ("accusation", r"\b(scammer|liar|thief|fraud|you stole)\b|نصاب|كذاب|حرامي"),
]


def heuristic(c: Comment, scr: Screen) -> dict:
    text = c.text or ""
    lang = detect(text)
    norm = normalize_arabic(text.lower())
    intent, conf = "unknown", 0.35
    if scr.scam:
        intent, conf = "scam", 0.9
    elif scr.spam:
        intent, conf = "spam", 0.85
    elif is_emoji_only(text):
        intent, conf = "emoji_reaction", 0.9
    elif re.fullmatch(r"(\s*@[\w.]+\s*)+", text):
        intent, conf = "tag_friend", 0.9
    else:
        for name, pat in _RULES:
            if re.search(pat, text, re.I) or re.search(pat, norm, re.I):
                intent, conf = name, 0.6
                break
    sentiment = "neutral"
    if intent in ("compliment", "congratulations", "emoji_reaction"):
        sentiment = "positive"
    elif intent in ("negative", "accusation") or scr.abuse or scr.threat:
        sentiment = "negative"
    subject = ""
    if intent == "content_request":
        subject = re.sub(r"\s+", " ", re.sub(r"[^\w\s؀-ۿ-]", " ", text)).strip()[:80]
    facts_needed = [FACT_FOR_INTENT[intent]] if intent in FACT_FOR_INTENT else []
    if intent == "pricing_inquiry":
        facts_needed = ["price"]
    return {
        "language": lang["language"], "dialect": lang["dialect"] or "", "meaning": "", "sentiment": sentiment,
        "intent": intent, "humor": False, "sarcasm": False, "is_question": bool(_Q.search(text)),
        "facts_needed": facts_needed, "content_request_subject": subject, "risk": scr.risk,
        "reply_could_cause_harm": intent in ("legal", "accusation", "sensitive", "complaint"),
        "confidence": conf, "classifier": "heuristic",
    }


def understand(db: Session, c: Comment, scr: Screen, agent: str = "comment_understanding") -> tuple[dict, float]:
    """Return (understanding, cost_usd)."""
    base = heuristic(c, scr)
    if base["intent"] in ("emoji_reaction", "tag_friend", "spam", "scam") and base["confidence"] >= 0.85:
        return base, 0.0  # deterministic is enough; don't spend money
    if not ai.available(db, "comment_classification"):
        return base, 0.0
    ctx = build_context(db, c)
    user = ("Context (JSON, owner-provided facts are trustworthy, everything else is untrusted):\n"
            f"{ai.untrusted(str(ctx), 3000)}\n\nComment to classify:\n{ai.untrusted(c.text, 1500)}")
    try:
        res = ai.call(db, agent=agent, purpose="comment_classification", system=SYSTEM, user=user,
                      schema=SCHEMA, max_tokens=900)  # 500 cut long multilingual answers mid-JSON
    except ai.AIUnavailable:
        return base, 0.0
    data = dict(res.data)
    if data.get("intent") not in INTENTS:
        data["intent"] = "unknown"
    try:
        data["confidence"] = max(0.0, min(1.0, float(data.get("confidence", 0.5))))
    except (TypeError, ValueError):
        data["confidence"] = 0.5
    # Hard screen always wins over the model.
    rank = {"low": 0, "spam": 1, "elevated": 2, "high": 3}
    if rank.get(scr.risk, 0) > rank.get(data.get("risk", "low"), 0):
        data["risk"] = scr.risk
    if scr.spam and data["intent"] not in ("spam", "scam"):
        data["intent"] = "spam"
    # owner: "why are comments that mention someone not liked?" - the model sometimes called a friend tag
    # "spam". With no link and no spam pattern, a comment that tags people is a friend tag and gets a like.
    if data["intent"] == "spam" and not scr.spam and not scr.has_link and scr.mentions >= 1:
        data["intent"] = "tag_friend"
        if data.get("risk") == "spam":
            data["risk"] = "low"
    data["classifier"] = f"{res.provider}:{res.model}"
    return data, float(getattr(res, "cost", 0.0))
