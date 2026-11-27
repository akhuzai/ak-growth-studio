"""Language / dialect / emoji analysis (English, Arabic, Gulf/Bahraini dialect)."""
from __future__ import annotations

import re
import unicodedata

ARABIC_RE = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")
LATIN_RE = re.compile(r"[A-Za-z]")
URL_RE = re.compile(r"(https?://|www\.)\S+|\b\S+\.(com|net|org|io|me|link|ly|xyz|shop|store)\b", re.I)
MENTION_RE = re.compile(r"@[\w.]+")
HASHTAG_RE = re.compile(r"#[\w؀-ۿ]+")

# Common Gulf / Bahraini dialect markers (not exhaustive; used as a hint only).
GULF_MARKERS = {
    "شنو", "شنهو", "وين", "شلون", "ليش", "جذي", "كذي", "وايد", "زين", "حيل", "عاد", "يبه", "يبا", "ابي", "أبي",
    "ابغي", "أبغي", "بغيت", "نبي", "نبغي", "هالشي", "هذاك", "هاذي", "حبيبي", "ياخي", "يا خوي", "خوي", "ريال",
    "اشوف", "ابشر", "أبشر", "تسلم", "يعطيك", "العافيه", "العافية", "مب", "مو", "چذي", "وياي", "وياك", "شكثر",
    "متى", "بكم", "شقد", "عساك", "فديت", "يالغالي", "الغالي", "كفو", "كفوو", "يا بعد", "بعد قلبي",
}
ARABIZI_MARKERS = {"habibi", "7abibi", "wallah", "walla", "yalla", "mashallah", "masha2allah", "inshallah",
                   "shino", "shno", "wain", "wen", "3ad", "zain", "wayed", "kfoo", "kafoo", "abee", "ebi", "abi"}


def is_emoji_char(ch: str) -> bool:
    cp = ord(ch)
    return (0x1F000 <= cp <= 0x1FAFF or 0x2600 <= cp <= 0x27BF or 0x2B00 <= cp <= 0x2BFF
            or cp in (0x200D, 0xFE0F, 0x2764, 0x203C, 0x2049) or unicodedata.category(ch) == "So")


def emoji_count(text: str) -> int:
    return sum(1 for ch in text if is_emoji_char(ch) and ch not in "‍️")


def strip_emoji(text: str) -> str:
    return "".join(ch for ch in text if not is_emoji_char(ch))


def is_emoji_only(text: str) -> bool:
    core = MENTION_RE.sub("", text)
    core = re.sub(r"[\s\W_]+", "", strip_emoji(core), flags=re.UNICODE)
    return emoji_count(text) > 0 and core == ""


def normalize_arabic(text: str) -> str:
    t = re.sub(r"[ً-ْـ]", "", text)  # tashkeel + tatweel
    t = re.sub("[إأآا]", "ا", t)
    t = t.replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    return t


def detect(text: str) -> dict:
    """Return {'language': 'ar'|'en'|'mixed'|'emoji'|'unknown', 'dialect': ..., 'arabizi': bool}."""
    t = text or ""
    if is_emoji_only(t):
        return {"language": "emoji", "dialect": None, "arabizi": False}
    clean = MENTION_RE.sub("", URL_RE.sub("", t))
    ar = len(ARABIC_RE.findall(clean))
    la = len(LATIN_RE.findall(clean))
    words = {w.lower() for w in re.findall(r"[\w']+", clean)}
    arabizi = bool(words & ARABIZI_MARKERS)
    if ar == 0 and la == 0:
        return {"language": "unknown", "dialect": None, "arabizi": False}
    if ar and la and min(ar, la) / max(ar, la) > 0.25:
        lang = "mixed"
    elif ar >= la:
        lang = "ar"
    else:
        lang = "en"
    dialect = None
    if lang in ("ar", "mixed"):
        norm = normalize_arabic(clean)
        hits = sum(1 for m in GULF_MARKERS if normalize_arabic(m) in norm)
        dialect = "gulf" if hits else "msa_or_unknown"
    elif arabizi:
        dialect = "arabizi"
    return {"language": lang, "dialect": dialect, "arabizi": arabizi}


def tokens(text: str) -> list[str]:
    return [w for w in re.findall(r"[\w؀-ۿ']+", normalize_arabic((text or "").lower())) if w]
