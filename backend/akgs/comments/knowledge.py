"""Owner knowledge base for public replies: personality, rules and many comment -> reply examples.

The owner uploads a TXT/Markdown or JSON file (Brand Voice > Knowledge base) or pastes text. It is stored in the
database and used before every AI reply:
  * the rules / personality text is kept as the setting ``voice.persona`` and sent with every reply prompt;
  * each "comment -> reply" line becomes a ``VoiceExample`` (retrieved by similarity for each new comment);
  * "like only" / "no reply" examples teach when a like alone is enough;
  * lines with a condition ("[if it really is ...]") or an instruction instead of a reply ("give the real model")
    are shown to the AI as guidance, never posted word for word by the no-AI fallback;
  * a section about forbidden phrases adds banned phrases.

All of this is the owner's own text, so it is trusted (unlike comment text, which stays untrusted).
"""
from __future__ import annotations

import json
import re

from sqlalchemy.orm import Session

from .. import settings
from ..models import VoiceExample, VoicePhrase
from .lang import detect, is_emoji_only

KB_SOURCES = ("owner_kb", "owner_kb_conditional", "owner_kb_rule", "owner_kb_like")
PERSONA_LIMIT = 12000

ARROWS = re.compile(r"\s*(?:→|⟶|=>|->|⇒)\s*")
LIKE_ONLY = re.compile(r"^(لايك فقط|لايك بس|like only|like)$", re.I)
NO_REPLY = re.compile(r"^(لا رد|no reply|no action|بدون رد)(\s|$)", re.I)
INSTRUCTION = re.compile(
    r"^(اذكر|حدد|تحقق|شارك|أجب|اجب|لا تخمن|لا تشارك|لا تكشف|لا تعط|صنف|وضح|اشرح|اعرض|اجمع|استخدم|لا ترد|"
    r"answer|check|share the|give the|state the|mention the|don't guess|do not guess)", re.I)
CONDITION = re.compile(r"\[[^\]]*\]")

# section title keywords -> comment intent used by the classifier
SECTION_INTENTS = [
    (r"مدح|praise|compliment", "compliment"),
    (r"إيموج|ايموج|emoji", "emoji_reaction"),
    (r"كاميرا|camera", "camera_question"),
    (r"إعدادات|اعدادات|settings", "camera_question"),
    (r"ماونت|mount", "mount_question"),
    (r"مونتاج|ألوان|edit", "editing_question"),
    (r"سباق|دراغ|رولنق|race|drag", "race_question"),
    (r"سيارات|السيارات|بورش|porsche|gtr|يابان|jdm|car", "automotive_question"),
    (r"مزح|طقطق|joke", "friendly_joke"),
    (r"سلب|انتقاد|negative|critic", "constructive_criticism"),
    (r"سلامة|حوادث|safety", "safety_question"),
    (r"تعاون|تصوير|collab|booking|شوت", "booking_inquiry"),
    (r"طلبات الصور|فيديوهات|repost|footage", "content_request"),
    (r"البحرين|حلبة|location|country", "location_question"),
    (r"أصدقاء|اصدقاء|متابعين الدائم|friends", "greeting"),
    (r"المحتوى القادم|content request|طلبات المحتوى", "content_request"),
]
BANNED_SECTION = re.compile(r"ممنوع|banned|forbidden|avoid", re.I)


def _intent_for(title: str) -> str | None:
    for pat, intent in SECTION_INTENTS:
        if re.search(pat, title, re.I):
            return intent
    return None


def classify_reply(reply: str) -> tuple[str, str]:
    """-> (kind, cleaned reply). kind: reply | like_only | no_reply | conditional | rule"""
    r = reply.strip().strip('"').strip()
    if LIKE_ONLY.match(r) or r.startswith("لايك فقط"):
        return "like_only", ""
    if NO_REPLY.match(r):
        return "no_reply", ""
    if r.startswith("لايك أو ") or r.startswith("لايك او "):
        r = r.split(" ", 2)[-1].strip()  # "like or <reply>" -> the reply is optional
    if INSTRUCTION.match(r):
        return "rule", r
    if CONDITION.search(r):
        return "conditional", r
    return "reply", r


def parse_text(text: str) -> dict:
    """Parse the owner's Markdown/TXT: '- comment → reply' lines (also ->, =>, |) and everything else as rules."""
    examples, banned, persona_lines = [], [], []
    section, intent, in_banned = "", None, False
    for raw in text.splitlines():
        line = raw.rstrip()
        s = line.strip()
        if s.startswith("#"):
            section = s.lstrip("#").strip()
            intent = _intent_for(section)
            in_banned = bool(BANNED_SECTION.search(section))
            persona_lines.append(line)
            continue
        body = s[1:].strip() if s[:1] in "-*•" else s
        parts = ARROWS.split(body, maxsplit=1)
        if len(parts) == 1 and "|" in body and body.count("|") == 1:
            parts = [p.strip() for p in body.split("|", 1)]
        if len(parts) == 2 and parts[0] and parts[1] and len(parts[0]) <= 300:
            kind, reply = classify_reply(parts[1])
            examples.append({"comment": parts[0].strip(), "reply": reply, "kind": kind, "intent": intent,
                             "raw": parts[1].strip(), "section": section})
            continue
        if in_banned and s[:1] in "-*•" and body:
            banned.append(body.strip().rstrip("!.").strip())
            continue
        persona_lines.append(line)
    persona = re.sub(r"\n{3,}", "\n\n", "\n".join(persona_lines)).strip()
    return {"persona": persona, "examples": examples, "banned": banned}


def parse_json(text: str) -> dict:
    data = json.loads(text)
    if isinstance(data, list):
        data = {"examples": data}
    out = {"persona": str(data.get("persona") or data.get("rules") or "").strip(), "examples": [], "banned": []}
    for b in data.get("banned_phrases") or data.get("banned") or []:
        if isinstance(b, str) and b.strip():
            out["banned"].append(b.strip())
    for e in data.get("examples") or []:
        if not isinstance(e, dict):
            continue
        comment = str(e.get("comment") or e.get("comment_text") or "").strip()
        reply = str(e.get("reply") or e.get("reply_text") or "").strip()
        action = str(e.get("action") or "").lower()
        if not comment:
            continue
        if action in ("like_only", "like"):
            kind, reply = "like_only", ""
        elif action in ("no_action", "no_reply"):
            kind, reply = "no_reply", ""
        else:
            kind, reply = classify_reply(reply) if reply else ("like_only", "")
        out["examples"].append({"comment": comment, "reply": reply, "kind": kind, "intent": e.get("intent"),
                                "raw": str(e.get("reply") or ""), "section": e.get("category") or ""})
    return out


SOURCE_FOR_KIND = {"reply": "owner_kb", "conditional": "owner_kb_conditional", "rule": "owner_kb_rule",
                   "like_only": "owner_kb_like", "no_reply": "owner_kb_like"}


def import_knowledge(db: Session, text: str, filename: str = "", replace: bool = True) -> dict:
    text = (text or "").replace("\r\n", "\n").strip()
    if not text:
        raise ValueError("The file is empty")
    if filename.lower().endswith(".json") or text[:1] in "[{":
        try:
            parsed = parse_json(text)
        except (ValueError, AttributeError) as e:
            raise ValueError(f"Not valid JSON: {e}") from e
    else:
        parsed = parse_text(text)
    if replace:
        db.query(VoiceExample).filter(VoiceExample.source.in_(KB_SOURCES)).update({"active": False},
                                                                                  synchronize_session=False)
    counts = {"reply": 0, "like_only": 0, "no_reply": 0, "conditional": 0, "rule": 0}
    seen = set()
    for e in parsed["examples"]:
        key = (e["comment"].lower(), e["reply"].lower(), e["kind"])
        if key in seen:
            continue
        seen.add(key)
        reply = e["reply"] if e["kind"] in ("reply", "conditional", "rule") else ""
        if e["kind"] == "no_reply":
            reply = ""
        lang = detect(e["comment"])["language"]
        intent = e.get("intent") or ("emoji_reaction" if is_emoji_only(e["comment"]) else None)
        db.add(VoiceExample(comment_text=e["comment"][:1000], reply_text=(reply or e["raw"] if e["kind"] in ("conditional", "rule") else reply)[:500],
                            language=lang, intent=intent, source=SOURCE_FOR_KIND[e["kind"]]))
        counts[e["kind"]] += 1
    banned_added = 0
    for b in parsed["banned"]:
        if b and not db.query(VoicePhrase).filter_by(phrase=b[:300], kind="banned").first():
            db.add(VoicePhrase(phrase=b[:300], kind="banned", note="owner knowledge base"))
            banned_added += 1
    persona = parsed["persona"]
    if persona:
        settings.set_(db, "voice.persona", persona[:PERSONA_LIMIT])
    db.flush()
    return {"examples": sum(counts.values()), **counts, "banned_phrases": banned_added,
            "persona_chars": len(persona[:PERSONA_LIMIT]), "persona_truncated": len(persona) > PERSONA_LIMIT}


def summary(db: Session) -> dict:
    rows = db.query(VoiceExample).filter(VoiceExample.active.is_(True), VoiceExample.source.in_(KB_SOURCES)).all()
    by = {}
    for r in rows:
        by[r.source] = by.get(r.source, 0) + 1
    return {"persona": settings.get(db, "voice.persona") or "", "examples": len(rows), "by_source": by,
            "sample": [{"comment": r.comment_text, "reply": r.reply_text, "kind": r.source, "intent": r.intent}
                       for r in rows[:300]]}
