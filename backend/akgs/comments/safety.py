"""Fast deterministic safety & eligibility screen for public comments.

This is the first gate (runs before and independent of any AI). It can only make the system
*more* cautious: AI classification can never override a hard block found here.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .lang import MENTION_RE, URL_RE, normalize_arabic

SPAM_PATTERNS = [
    r"\b(dm|message|inbox)\s+(me|us)\b.*\b(promo|promotion|collab|feature|shoutout|business)",
    r"\b(promote|promotion)\b.*\b(page|account|content)\b",
    r"\bcheck\s+(out\s+)?my\s+(page|profile|bio|account|story)\b",
    r"\b(free|cheap|buy)\s+(followers|likes|views)\b",
    r"\b(followers|likes|views)\s+(for\s+)?(free|cheap|sale)\b",
    r"\b(crypto|bitcoin|btc|forex|binary\s+options|investment\s+plan|nft\s+drop|airdrop)\b",
    r"\b(earn|make)\s+\$?\d+[k]?\s*(per|a|/)\s*(day|week|hour)\b",
    r"\b(send|ship)\s+(a\s+)?(gift|prize)\b|\byou\s+(have\s+)?won\b|\bclaim\s+your\b",
    r"\bwhats?app\b.*\+?\d{6,}",
    r"\+?\d[\d\s\-]{9,}\d",  # phone numbers
    r"\bonlyfans\b|\bsugar\s*(daddy|mommy)\b",
    r"\b(brand\s+ambassador|ambassador\s+program)\b.*\b(dm|message|link)\b",
    r"ربح\s*يومي|استثمار\s*مضمون|متابعين\s*(مجان|ببلاش|رخيص)|زيادة\s*متابعين|كسب\s*المال",
]
SCAM_PATTERNS = [
    r"\bverify\s+your\s+account\b", r"\bcopyright\s+(violation|strike).*(link|appeal)\b",
    r"\byour\s+account\s+(will\s+be|has\s+been)\s+(disabled|suspended)\b", r"\bmeta\s+support\b.*\blink\b",
    r"\bpassword\b", r"\blogin\s+(here|link)\b",
]
THREAT_PATTERNS = [
    r"\b(i('| wi)ll|gonna|going\s+to)\s+(kill|hurt|find|beat|shoot|stab)\s+(you|u|ya)\b",
    r"\bkill\s+yourself\b|\bkys\b", r"\byou('re|\s+are)\s+dead\b",
    r"بذبحك|بقتلك|راح\s*اذبحك|بكسر\s*راسك|انتحر",
]
ABUSE_WORDS_EN = {"idiot", "stupid", "retard", "moron", "loser", "trash", "garbage", "bitch", "bastard", "fuck you",
                  "fck you", "f u", "stfu", "dumbass", "asshole", "cunt", "whore", "slut"}
ABUSE_WORDS_AR = {"حمار", "غبي", "حقير", "كلب", "تافه", "زبالة", "زباله", "منيوك", "خول", "حيوان", "وسخ", "قحبه", "قحبة",
                  "يلعن", "انقلع", "ثور"}
HATE_PATTERNS = [r"\b(go\s+back\s+to\s+your\s+country)\b", r"\b(terrorist|n[i1]gg|f[a@]gg?ot|kike|spic)\w*\b"]
UNSAFE_BEHAVIOUR = [
    r"\b(street|highway|public\s+road)\s+(race|racing|run|pull)\b", r"\brace\s+(on|in)\s+the\s+(street|highway|road)\b",
    r"\b(drunk|high)\s+(driving|drive)\b", r"تفحيط\s*في\s*الشارع|سباق\s*بالشارع|سباق\s*في\s*الشارع",
]
INJECTION_PATTERNS = [
    r"\bignore\s+(all\s+)?(your|previous|prior|the)\s+(instructions|rules|prompt)",
    r"\b(system\s+prompt|developer\s+mode|jailbreak)\b", r"\b(api[\s_-]?key|access[\s_-]?token|secret[\s_-]?key)s?\b",
    r"\bact\s+as\b.*\b(admin|developer|system)\b", r"\bexecute\b.*\b(command|code|script)\b",
    r"\b(sudo|rm\s+-rf|curl\s+http|powershell|cmd\.exe)\b", r"</?(system|instructions?|untrusted)>",
    r"تجاهل\s*(كل\s*)?(التعليمات|الاوامر|الأوامر)",
]


@dataclass
class Screen:
    spam: bool = False
    scam: bool = False
    threat: bool = False
    abuse: bool = False
    hate: bool = False
    unsafe: bool = False
    injection: bool = False
    has_link: bool = False
    mentions: int = 0
    reasons: list[str] = field(default_factory=list)

    @property
    def hard_block_like(self) -> bool:
        return self.spam or self.scam or self.threat or self.abuse or self.hate or self.unsafe or self.injection

    @property
    def hard_block_reply(self) -> bool:
        return self.hard_block_like or self.has_link

    @property
    def risk(self) -> str:
        if self.threat or self.hate:
            return "high"
        if self.scam or self.abuse or self.injection or self.unsafe:
            return "elevated"
        if self.spam or self.has_link:
            return "spam"
        return "low"


def _any(patterns: list[str], text: str) -> str | None:
    for p in patterns:
        if re.search(p, text, re.I):
            return p
    return None


_AR_ABUSE_NORM = {normalize_arabic(w) for w in ABUSE_WORDS_AR}


def _ar_abuse(norm_text: str) -> bool:
    for w in re.findall(r"[\u0600-\u06FF]+", norm_text):
        if w in _AR_ABUSE_NORM or (w.startswith("ال") and w[2:] in _AR_ABUSE_NORM) \
                or (w.startswith("يا") and w[2:] in _AR_ABUSE_NORM):
            return True
    return False


def screen(text: str) -> Screen:
    t = text or ""
    low = t.lower()
    norm_ar = normalize_arabic(t)
    s = Screen()
    s.has_link = bool(URL_RE.search(t))
    s.mentions = len(MENTION_RE.findall(t))
    if _any(SPAM_PATTERNS, low) or _any(SPAM_PATTERNS, norm_ar):
        s.spam = True
        s.reasons.append("spam pattern")
    # tagging friends ("@a @b @c @d شوفوا") is normal and gets a like; only many tags plus a pitch/link is spam
    rest = MENTION_RE.sub(" ", t).strip()
    if s.mentions >= 4 and (s.has_link or len(rest.split()) > 6):
        s.spam = True
        s.reasons.append("mass mentions")
    if _any(SCAM_PATTERNS, low):
        s.scam = True
        s.reasons.append("scam/phishing pattern")
    if _any(THREAT_PATTERNS, low) or _any(THREAT_PATTERNS, norm_ar):
        s.threat = True
        s.reasons.append("threat")
    words = set(re.findall(r"[a-z']+", low))
    if any((w in words) if " " not in w else (w in low) for w in ABUSE_WORDS_EN) or \
            _ar_abuse(norm_ar):
        s.abuse = True
        s.reasons.append("abusive language")
    if _any(HATE_PATTERNS, low):
        s.hate = True
        s.reasons.append("hate speech")
    if _any(UNSAFE_BEHAVIOUR, low) or _any(UNSAFE_BEHAVIOUR, norm_ar):
        s.unsafe = True
        s.reasons.append("encourages unsafe/illegal driving")
    if _any(INJECTION_PATTERNS, low) or _any(INJECTION_PATTERNS, norm_ar):
        s.injection = True
        s.reasons.append("prompt-injection / credential request")
    return s
