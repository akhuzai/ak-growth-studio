"""Brand voice: retrieval-based personalisation from the owner's verified human replies.

No model training. The style profile is computed from VoiceExample rows whose source is
human/owner (never unreviewed AI output), and the most similar examples are retrieved into
the reply prompt.
"""
from __future__ import annotations

import math
import re
from collections import Counter

from sqlalchemy.orm import Session

from ..models import VoiceExample, VoicePhrase
from .lang import detect, emoji_count, normalize_arabic

HUMAN_SOURCES = ("human_reply", "owner_correction", "owner_approved", "owner_seed",
                 # owner knowledge base (Brand Voice > Knowledge base), see comments/knowledge.py
                 "owner_kb", "owner_kb_conditional", "owner_kb_rule", "owner_kb_like")
# examples whose reply can be reused as-is by the no-AI fallback (not conditional, not an instruction, not like-only)
POSTABLE_SOURCES = ("human_reply", "owner_correction", "owner_approved", "owner_seed", "owner_kb")

# Seed examples given by the owner in the project brief (style references, not canned replies).
OWNER_SEED = [
    ("Amazing shot bro", "Appreciate it bro", "en", "compliment"),
    ("ما شاء الله تصوير جميل", "تسلم حبيبي من ذوقك", "ar", "compliment"),
    ("بكم تصوير السيارة؟", "حياك حبيبي تواصل وياي على الخاص", "ar", "booking_inquiry"),
]

GENERIC_BANNED = [
    "thank you for your valuable feedback", "we appreciate your support", "thanks for reaching out",
    "we value your", "feel free to reach out", "let us know if you have any", "as an ai", "i'm an ai",
    "great question", "hope this helps", "stay tuned for more", "don't forget to like", "smash that",
    "follow for more", "check the link in bio", "شكرا على ملاحظاتك القيمة", "نقدر دعمك", "لا تتردد",
    "i sent you a dm", "check your dms", "i've messaged you", "dm sent", "ارسلت لك", "طرشت لك",
]


def _ngrams(text: str, n: int = 3) -> Counter:
    t = f" {normalize_arabic((text or '').lower())} "
    t = re.sub(r"\s+", " ", t)
    return Counter(t[i:i + n] for i in range(max(0, len(t) - n + 1)))


def similarity(a: str, b: str) -> float:
    va, vb = _ngrams(a), _ngrams(b)
    if not va or not vb:
        return 0.0
    dot = sum(va[k] * vb.get(k, 0) for k in va)
    return dot / (math.sqrt(sum(v * v for v in va.values())) * math.sqrt(sum(v * v for v in vb.values())))


def ensure_seed(db: Session) -> None:
    if db.query(VoiceExample).filter_by(source="owner_seed").count():
        return
    for c, r, lang, intent in OWNER_SEED:
        db.add(VoiceExample(comment_text=c, reply_text=r, language=lang, intent=intent, source="owner_seed"))
    db.flush()


def examples(db: Session) -> list[VoiceExample]:
    return (db.query(VoiceExample).filter(VoiceExample.active.is_(True), VoiceExample.source.in_(HUMAN_SOURCES))
            .order_by(VoiceExample.id.desc()).limit(3000).all())


def retrieve(db: Session, comment_text: str, intent: str | None = None, language: str | None = None, k: int = 6):
    scored = []
    for ex in examples(db):
        s = similarity(comment_text, ex.comment_text)
        if intent and ex.intent == intent:
            s += 0.25
        if language and ex.language == language:
            s += 0.15
        if ex.source in ("owner_correction", "human_reply"):
            s += 0.1  # the owner's real replies and corrections outrank the prepared knowledge base
        scored.append((s, ex))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [ex for _, ex in scored[:k]]


def phrases(db: Session, kind: str) -> list[str]:
    return [p.phrase for p in db.query(VoicePhrase).filter_by(kind=kind).all()]


def banned_phrases(db: Session) -> list[str]:
    return GENERIC_BANNED + phrases(db, "disliked") + phrases(db, "banned")


def profile(db: Session) -> dict:
    exs = [e for e in examples(db) if e.source in POSTABLE_SOURCES and e.reply_text and e.source != "owner_seed"] \
        or [e for e in examples(db) if e.reply_text]
    if not exs:
        return {"samples": 0}
    lens = [len(e.reply_text) for e in exs]
    words = [len(e.reply_text.split()) for e in exs]
    langs = Counter(detect(e.reply_text)["language"] for e in exs)
    emoji_rate = sum(1 for e in exs if emoji_count(e.reply_text) > 0) / len(exs)
    punct_rate = sum(1 for e in exs if re.search(r"[!?.,؟،]", e.reply_text)) / len(exs)
    openers = Counter(" ".join(e.reply_text.split()[:2]).lower() for e in exs)
    return {
        "samples": len(exs),
        "human_samples": sum(1 for e in exs if e.source == "human_reply"),
        "median_chars": sorted(lens)[len(lens) // 2],
        "median_words": sorted(words)[len(words) // 2],
        "max_words_p90": sorted(words)[int(len(words) * 0.9)] if len(words) > 1 else words[0],
        "languages": dict(langs),
        "emoji_rate": round(emoji_rate, 3),
        "punctuation_rate": round(punct_rate, 3),
        "common_openers": [o for o, _ in openers.most_common(8)],
        "preferred_phrases": phrases(db, "preferred"),
        "disliked_phrases": phrases(db, "disliked"),
    }


def learn_human_reply(db: Session, comment_text: str, reply_text: str, intent: str | None = None) -> VoiceExample | None:
    """Store a verified human-authored public reply as a style example (deduplicated)."""
    if not reply_text or not comment_text:
        return None
    exists = db.query(VoiceExample).filter_by(comment_text=comment_text, reply_text=reply_text).first()
    if exists:
        return exists
    ex = VoiceExample(comment_text=comment_text[:1000], reply_text=reply_text[:500],
                      language=detect(reply_text)["language"], intent=intent, source="human_reply")
    db.add(ex)
    db.flush()
    return ex


def record_correction(db: Session, comment_text: str, bad_reply: str | None, better_reply: str | None,
                      note: str | None = None, intent: str | None = None) -> None:
    if better_reply:
        db.add(VoiceExample(comment_text=comment_text[:1000], reply_text=better_reply[:500],
                            language=detect(better_reply)["language"], intent=intent, source="owner_correction"))
    if bad_reply and note and note.strip().lower().startswith("never say"):
        db.add(VoicePhrase(phrase=note.strip()[10:].strip()[:300], kind="disliked", note="owner instruction"))
    db.flush()
