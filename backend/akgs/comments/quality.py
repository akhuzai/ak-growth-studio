"""Pre-publication quality & policy gate for AI-written public replies.

Deterministic checks - an AI reply that fails any blocking check is never posted.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy.orm import Session

from ..models import Comment, CommentAction, Media, utcnow
from .facts import facts_for_media
from .lang import MENTION_RE, URL_RE, detect, emoji_count, normalize_arabic, strip_emoji
from .voice import banned_phrases, similarity

# Things a reply might assert that must be grounded in verified facts or the caption.
CLAIM_PATTERNS = {
    "camera": r"\b(insta ?360|x[2-9]\b|one ?rs|ace pro|gopro|hero ?\d+|sony|a7\w*|fx\d|canon|r5|r6|nikon|z\d|dji|osmo|pocket ?\d|iphone ?\d+|red komodo|blackmagic|bmpcc)\b",
    "mount": r"\b(ghost ?mount|suction|smallrig|rig)\b",
    "location": r"\b(bic|bahrain international circuit|sakhir|circuit|track|dragstrip|drag strip|dubai autodrome|yas marina|kuwait motor town|lusail|losail)\b|حلبه|حلبة|البحرين الدولية|الصخير",
    "spec": r"\b\d{2,4}\s?(hp|whp|bhp|nm|ps|kw)\b|\b\d+(\.\d+)?\s?(sec|s)\b.*\b(1/4|quarter|0-100|0-60)\b|\b\d{3,4}\s?cc\b|حصان",
    "price": r"(\$|bhd|bd|usd|dinar|دينار|ريال|درهم|aed|sar)\s?\d|\d+\s?(\$|bhd|bd|usd|دينار|aed|sar)",
    "result": r"\b(won(?!['’]?t\b|['’])|winner|lost(?! (?:me|you|for words|count|in)\b)|beat(?!s? me\b)|first place|1st place|record|pb)\b|فاز|فوز|ربح السباق",
}
SECRET_RE = re.compile(r"(sk-[A-Za-z0-9]{8,}|EAA[A-Za-z0-9]{20,}|IGQ[A-Za-z0-9]{20,}|api[_ -]?key|token|password|كلمة السر)", re.I)
HUMAN_CLAIM_RE = re.compile(r"\b(i('m| am) (a )?(real )?(human|person)|not a bot|typed this myself|personally wrote)\b|مو بوت|انا انسان", re.I)
DM_ACTION_RE = re.compile(r"\b(sent you a dm|check (your )?dms?|i('ve| have) messaged you|dm sent)\b|ارسلت لك|طرشت لك|راسلتك", re.I)
EMOJI_MAX = 2
MAX_CHARS = 220


@dataclass
class QCResult:
    ok: bool
    blocking: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def grounded_values(db: Session, media: Media | None) -> str:
    vals = list(facts_for_media(db, media).values())
    if media:
        vals.append(media.caption or "")
    return normalize_arabic(" ".join(vals).lower())


def check(db: Session, comment: Comment, reply: str, understanding: dict) -> QCResult:
    r = QCResult(ok=True)
    text = (reply or "").strip()
    low = normalize_arabic(text.lower())
    if not text:
        r.blocking.append("empty reply")
    if len(text) > MAX_CHARS:
        r.blocking.append(f"too long ({len(text)} chars)")
    seen = re.sub("[\U0001F1E6-\U0001F1FF]{2}", "\U0001F3C1", text)              # a flag is one emoji, not two
    seen = re.sub("\u200d[\u2600-\u27BF\U0001F300-\U0001FAFF]\ufe0f?", "", seen)  # and so is a joined one
    if emoji_count(seen) > (EMOJI_MAX + 1 if not strip_emoji(text).strip() else EMOJI_MAX):  # 3 ok for emoji-only
        r.blocking.append("too many emojis")
    if re.search(r"[!?؟]{2,}|\.{4,}", text):
        r.blocking.append("excessive punctuation")
    if URL_RE.search(text):
        r.blocking.append("contains a link")
    if MENTION_RE.search(text):
        r.blocking.append("mentions another account")
    if re.search(r"\+?\d[\d\s\-]{7,}\d|[\w.+-]+@[\w-]+\.\w+", text):
        r.blocking.append("contains contact details")
    if SECRET_RE.search(text):
        r.blocking.append("mentions credentials/secrets")
    if HUMAN_CLAIM_RE.search(text):
        r.blocking.append("falsely claims to be human-written")
    if DM_ACTION_RE.search(text):
        r.blocking.append("claims a DM action (DMs are never touched)")
    for b in banned_phrases(db):
        if b and normalize_arabic(b.lower()) in low:
            r.blocking.append(f"banned/disliked phrase: {b}")
    # language match
    c_lang = understanding.get("language") or detect(comment.text)["language"]
    r_lang = detect(text)["language"]
    if c_lang in ("en", "ar") and r_lang in ("en", "ar") and c_lang != r_lang:
        # Equipment/location names in English are fine in an Arabic thread (e.g. "Insta360 X5").
        if not re.fullmatch(r"[\w\s\-./]+", text) or understanding.get("intent") not in (
                "camera_question", "mount_question", "location_question", "automotive_question"):
            # owner: "an English comment gets an Arabic reply". When the comment text itself clearly agrees,
            # this blocks the reply (and the engine asks for one more draft in the right language).
            if detect(comment.text)["language"] == c_lang and strip_emoji(text).strip():
                r.blocking.append(f"reply language {r_lang} differs from comment {c_lang}")
            else:
                r.warnings.append(f"reply language {r_lang} differs from comment {c_lang}")
    # unsupported claims
    media = db.get(Media, comment.media_id) if comment.media_id else None
    grounded = grounded_values(db, media)
    for kind, pat in CLAIM_PATTERNS.items():
        for m in re.finditer(pat, low, re.I):
            token = normalize_arabic(m.group(0).lower()).strip()
            # his captions credit gear as a handle: "@theghostmount" is the Ghost Mount, "@insta360" the Insta 360
            if token and token not in grounded and (kind not in ("camera", "mount")
                                                    or len(token) < 5 or re.sub(r"\s+", "", token) not in grounded):
                r.blocking.append(f"unverified {kind} claim: '{m.group(0)}'")
                break
    # repetition against recent AI replies
    since = utcnow() - timedelta(days=3)
    recent = [a.payload.get("text", "") for a in db.query(CommentAction).filter(
        CommentAction.action == "reply", CommentAction.created_at >= since,
        CommentAction.status.in_(("queued", "done"))).order_by(CommentAction.id.desc()).limit(60)]
    same = sum(1 for t in recent if t and (t.strip().lower() == text.lower() or similarity(t, text) > 0.92))
    emoji_only_reply = bool(text) and not strip_emoji(text).strip()
    if same >= 2 and not emoji_only_reply:  # 🔥🔥 / 🫡 answers are naturally the same - not "robotic" repetition
        r.blocking.append("repetitive - same reply used recently")
    elif same == 1:
        r.warnings.append("similar to a recent reply")
    # already replied?
    if comment.reply_status == "posted":
        r.blocking.append("a reply was already posted")
    r.ok = not r.blocking
    return r
