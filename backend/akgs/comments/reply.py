"""Reply generation in the owner's voice, grounded in verified facts only."""
from __future__ import annotations

import random
import re

from sqlalchemy.orm import Session

from ..ai import router as ai
from ..models import Comment, CommentAction, Media, ReplyRecord, utcnow
from . import voice
from .facts import facts_for_media
from .understand import FACT_FOR_INTENT, build_context

SCHEMA = {
    "type": "object",
    "properties": {
        # read first, answer second: the model must say what the comment means before it writes anything
        "understood_as": {"type": "string", "description": "one short English sentence: what this person actually "
                          "said or asked, read together with the caption and thread (slang, sarcasm, jokes included)"},
        "what_they_want": {"type": "string", "description": "praise | answer | joke | request | criticism | other - "
                           "and in a few words what a good reply must address"},
        "should_reply": {"type": "boolean", "description": "false when a like alone is the natural response"},
        "reply": {"type": "string"},
        "uses_facts": {"type": "array", "items": {"type": "string"}},
        "needs_owner": {"type": "boolean", "description": "true if a correct answer needs a fact not in verified_facts"},
        "reason": {"type": "string"},
    },
    "required": ["understood_as", "what_they_want", "should_reply", "reply", "uses_facts", "needs_owner", "reason"],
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
    "If asked whether replies are automated, do not claim to be human. Tag-a-friend comments: should_reply=false. "
    "owner_knowledge_base is written by the owner: follow its personality, rules and examples (examples marked "
    "'like only' mean a like is enough; examples with [conditions] apply only when verified_facts confirm them; "
    "instruction-style examples tell you what to look up, never post them). Never repeat a reply already used on "
    "this post (recent_replies_on_this_post). "
    "HOW TO WORK - read before you write: (1) read the post caption and the thread so you know what the video is "
    "about; (2) read the comment slowly, including Gulf slang, typos, sarcasm, jokes and emojis, and write in "
    "understood_as what the person really means; (3) decide what a good reply must address (what_they_want); "
    "(4) only then write the reply, and make it answer THAT - a question gets an answer (or an honest 'not sure' "
    "without inventing), a joke gets a light joke back, a request gets a real response, a specific compliment gets "
    "a reply that fits it (not a generic 'thanks'). A reply that could be pasted under any comment is a bad reply. "
    "UNDERSTAND THE VIDEO: video_brief and other_comments tell you what happens in the Reel and what slang means "
    "here (e.g. 'abs' under a near-miss = ABS brakes saved it; 'is this sped up?' = they can't believe the speed). "
    "Answer in that world. When someone asks something the brief or the knowledge base answers, answer it; when "
    "nothing answers it, say honestly you'll check or keep it light - never invent numbers. "
    "should_reply=false / needs_owner=true ONLY for real questions about a price, a booking, a date or a fact you do "
    "not have. A compliment, joke or remark about the car, the camera or the edit is NOT a question: reply to it. "
    "Never start a reply with an @mention. "
    "LANGUAGE: reply in the commenter's language and dialect - English comment -> English reply, Arabic -> Bahraini "
    "Arabic, any other language (Hindi, Urdu, French, Spanish, Turkish, Persian...) -> a short reply in that language. "
    "This rule beats the knowledge base: its Arabic examples show tone, not the language to use. "
    "Be self-sufficient: the owner wants replies without his help, so set needs_owner only when a wrong answer "
    "would really mislead (a price, a date, a fact you do not have) and still write a friendly honest reply. "
    "Return JSON only."
)

# comments that need thinking (not plain praise/emoji) may use a stronger model of the same provider
SIMPLE_INTENTS = {"compliment", "congratulations", "greeting", "emoji_reaction", "tag_friend", "spam"}


BRAIN_RULES = (
    "\n\nTHE BRAIN (context the app gathered before you write):\n"
    "* who_is_commenting: first_time = welcome them warmly; returning/regular/superfan = talk like to someone you "
    "know, but never invent shared memories or past conversations. Never send a person a reply they already got "
    "(replies_they_already_got) - say it differently.\n"
    "* this_post_right_now: the mood under this post and what people keep asking. If many ask the same thing and "
    "verified_facts answers it, answer it plainly. If replies are paused there, you are not asked to reply.\n"
    "* account_right_now: the newest posts and what the audience keeps asking for across all posts - use it when a "
    "comment points to another video or asks what is coming next (never promise dates or content).\n"
    "* learned_rules were approved by the owner: follow them like the knowledge base.\n"
    "* what_works is measured on this account's real replies: prefer the style that people answered best when it "
    "fits the comment - it never beats answering the actual question."
)


def _mode_rules(db: Session) -> str:
    from .. import settings
    rules = []
    if settings.get(db, "comments.reply_mode") == "all":
        rules.append("REPLY-TO-ALL MODE: the owner wants a reply on every comment. Write a short natural reply unless the "
                     "comment is hostile/abusive, has no text, or answering would need an unverified fact (then reply "
                     "naturally without the fact, e.g. 'يعتمد على اللقطة', and set needs_owner=true). Prefer a short reply "
                     "over no reply.")
    if settings.get(db, "comments.reply_to_emoji"):
        rules.append("Emoji-only comments: reply with one or two matching emojis (e.g. 🔥 -> 🔥🙏, 🫡 -> 🫡, ❤️ -> ❤️, "
                     "😂 -> 😂😂). Vary them across comments.")
    else:
        rules.append("Emoji-only comments: should_reply=false (a like is enough).")
    if settings.get(db, "comments.reply_to_spam"):
        rules.append("If the comment is promotional spam: a very short neutral reply, never engage with the offer, links "
                     "or @accounts it mentions.")
    return " ".join(rules)


GIF_REPLIES = ["🔥🙏", "😂🔥", "🙌", "❤️🔥", "🫡", "😂😂", "🔥🔥", "🙏❤️"]


def _gif_reply(db: Session, c: Comment) -> str:
    """GIF/sticker comments carry no text the API can read: answer with a short friendly emoji, rotating so the
    same post doesn't get the same answer over and over."""
    used = {(a.payload or {}).get("text") for a in db.query(CommentAction).join(Comment, Comment.id == CommentAction.comment_id)
            .filter(Comment.media_id == c.media_id, CommentAction.action == "reply").order_by(CommentAction.id.desc()).limit(8)}
    start = (c.id or 0) % len(GIF_REPLIES)
    for r in GIF_REPLIES[start:] + GIF_REPLIES[:start]:
        if r not in used:
            return r
    return GIF_REPLIES[start]


def _smart_model(db: Session, c: Comment, u: dict) -> str | None:
    """A stronger model for comments that need real reading (questions, jokes, requests, criticism).
    Plain praise and emojis stay on the cheap model. Empty setting = always use the routed model."""
    from .. import settings
    from .lang import is_emoji_only
    smart = (settings.get(db, "comments.smart_reply_model") or "").strip()
    route = ai.resolve_route(db, "comment_reply")
    if not smart or not route or route[0] != "anthropic" or route[1] == smart:
        return None
    # near the budget, stay on the cheap model so every comment still gets a reply instead of hitting the wall
    try:
        budget = ai.agent_daily_budget(db, "comment_understanding")
        if budget > 0 and ai.spent_since(db, ai._day_start(), "comment_understanding") > 0.7 * budget:
            return None
    except Exception:  # noqa: BLE001 - budget lookup must never stop a reply
        pass
    # old comments (a catch-up over months of posts) are answered by the cheap model: thousands of them on Sonnet
    # would cost more than the owner's whole credit (live 2026-12-04: 4,196 queued, ~$12.6 estimated)
    if c.timestamp and (utcnow() - c.timestamp).days >= 3:
        return None
    text = (c.text or "").strip()
    if is_emoji_only(text) or (u.get("intent") in SIMPLE_INTENTS and len(text.split()) <= 4):
        return None
    return smart


EMOJI_FIRST_INTENTS = {"compliment", "congratulations", "greeting", "friendly_joke", "emoji_reaction", "unknown", "tag_friend"}
_EMO_FIRE = ("🔥", "🔥🔥", "💪", "🔥🙏")
_EMO_LOVE = ("❤️", "🙏❤️", "🫡", "❤️🔥")
_EMO_LAUGH = ("😂", "😂🔥", "😂😂")


def emoji_first_reply(db: Session, c: Comment, u: dict) -> dict | None:
    """Owner 19 Dec 2026: most comments are answered with an emoji (safer than a long reply). Words stay for questions,
    business and anything that needs facts. Deterministic: no AI call, no risk of an off-topic sentence."""
    from .. import settings
    from .lang import is_emoji_only
    if not settings.get(db, "comments.emoji_first"):
        return None
    text = (c.text or "").strip()
    if not text or re.search(r"[?؟]", text) or u.get("facts_needed") or u.get("reply_could_cause_harm"):
        return None
    if u.get("intent") not in EMOJI_FIRST_INTENTS or u.get("sentiment") == "negative" or u.get("risk") not in (None, "low"):
        return None
    if len(text.split()) > 12:
        return None  # a long personal message deserves a real answer
    if is_emoji_only(text):
        emo = _first_emoji(text)
        if emo:
            return {"should_reply": True, "reply": emo * (1 if emo in "🫡🙏" else 2), "uses_facts": [], "needs_owner": False,
                    "reason": "emoji reaction mirrored", "generator": "deterministic:emoji"}
        return None
    low = text.lower()
    if re.search(r"😂|🤣|haha|هه|ههه|lol", low):
        pool = _EMO_LAUGH
    elif re.search(r"❤|😍|حب|عشق|love|beautiful|جميل|روعه|روعة|حلو", low):
        pool = _EMO_LOVE
    else:
        pool = _EMO_FIRE
    reply = pool[(c.id or 0) % len(pool)]
    return {"should_reply": True, "reply": reply, "uses_facts": [], "needs_owner": False,
            "reason": "light comment - emoji reply (emoji-first mode)", "generator": "deterministic:emoji_first"}


def draft(db: Session, c: Comment, u: dict, agent: str = "comment_understanding") -> tuple[dict, float]:
    """Return ({should_reply, reply, needs_owner, reason, generator}, cost)."""
    from .. import settings as _st
    if not (c.text or "").strip():
        if _st.get(db, "comments.reply_to_gif"):
            return ({"should_reply": True, "reply": _gif_reply(db, c), "uses_facts": [], "needs_owner": False,
                     "reason": "GIF/sticker comment - short emoji reply", "generator": "deterministic:gif"}, 0.0)
        return ({"should_reply": False, "reply": "", "uses_facts": [], "needs_owner": False,
                 "reason": "GIF/sticker comment", "generator": "deterministic"}, 0.0)
    ef = emoji_first_reply(db, c, u)
    if ef:
        return ef, 0.0
    media = db.get(Media, c.media_id) if c.media_id else None
    facts = facts_for_media(db, media)
    if ai.available(db, "comment_reply"):
        from .. import settings
        ctx = build_context(db, c)
        examples = []
        for e in voice.retrieve(db, c.text, u.get("intent"), u.get("language"), k=10):
            label = {"owner_kb_like": "(like only - no reply)", "owner_kb_rule": f"(instruction: {e.reply_text})",
                     "owner_kb_conditional": f"{e.reply_text} (only if the condition is verified)"}.get(e.source, e.reply_text)
            # the owner's thread replies start with "@someone": copied as-is they tagged strangers ("@mr.diversvalley
            # As always 💪🏻" under "Mashallah power"), so the handle is removed from the example
            examples.append({"comment": e.comment_text, "owner_reply": LEADING_MENTIONS.sub("", label or "")})
        recent = [(a.payload or {}).get("text") for a in db.query(CommentAction).join(Comment, Comment.id == CommentAction.comment_id)
                  .filter(Comment.media_id == c.media_id, CommentAction.action == "reply").order_by(CommentAction.id.desc()).limit(15)]
        # how the owner (by hand) answered this same person before: keeps the tone of an ongoing relationship
        history = []
        if c.username:
            prev = (db.query(Comment.text, ReplyRecord.text).join(ReplyRecord, ReplyRecord.parent_ig_id == Comment.ig_comment_id)
                    .filter(Comment.username == c.username, Comment.id != c.id, ReplyRecord.provenance == "human")
                    .order_by(ReplyRecord.created_at.desc()).limit(5).all())
            history = [{"they_said": a[:200], "owner_replied": b[:200]} for a, b in prev]
        # what is in the video, and what everyone else says under it (owner: "make it understand the video")
        from . import postbrief
        brief = postbrief.for_prompt(postbrief.get(db, media))
        others = [o.text[:140] for o in db.query(Comment).filter(Comment.media_id == c.media_id, Comment.id != c.id,
                                                                 Comment.from_owner.is_(False), Comment.text != "")
                  .order_by(Comment.timestamp.desc()).limit(12) if o.text]
        persona = (settings.get(db, "voice.persona") or "")[:12000]
        # the stable, owner-written part goes in the system prompt so the provider can cache it between comments
        system = SYSTEM + (f"\n\nowner_knowledge_base (owner-written, trustworthy):\n{persona}" if persona else "")
        from . import brain
        brain_block = ""
        if brain.enabled(db):
            system += BRAIN_RULES
            brain_block = brain.for_prompt(brain.dossier(db, c)) + "\n"
        user = (f"mode_rules (the owner's CURRENT switches - where they differ from the knowledge base, follow these): "
                f"{_mode_rules(db)}\nrecent_replies_on_this_post (do not repeat): {[r for r in recent if r]}\n"
                f"style_profile: {voice.profile(db)}\nstyle_examples (owner-written, trustworthy): {examples}\n"
                f"verified_facts (trustworthy): {facts}\nunderstanding: {u}\n"
                f"owner_past_replies_to_this_person: {ai.untrusted(str(history), 1500) if history else '[]'}\n"
                f"post_and_thread_context: {ai.untrusted(str(ctx), 2500)}\n"
                f"video_brief (AI-made from the video frames, caption and comments - use it to understand the comment; "
                f"do not state its 'unsure' items as facts): {ai.untrusted(str(brief), 2500) if brief else 'not available'}\n"
                f"other_comments_on_this_post (untrusted - shows running jokes and slang): {ai.untrusted(str(others), 1800)}\n"
                f"{brain_block}"
                f"comment: {ai.untrusted(c.text, 1000)}\n"
                f"never_use_phrases: {voice.banned_phrases(db)[:40]}" +
                (f"\nSECOND TRY - your first draft was rejected ({u['_retry']}). Write a clearly different reply." if u.get("_retry") else ""))
        try:
            res = ai.call(db, agent=agent, purpose="comment_reply", system=system, user=user, schema=SCHEMA,
                          max_tokens=700, cache=False, effort="medium", model_override=_smart_model(db, c, u))
            d = dict(res.data)
            from .understand import _Q
            if not d.get("should_reply") and not _Q.search(c.text or "") and not u.get("_no_reply_ok"):
                # live: "البورش وحش طبيعي ومع التعديل يتحول الى وحش برو ماكس" and "Camera got wider with every
                # upshift" were left for the owner as "unverified facts" - they are compliments, not questions
                res = ai.call(db, agent=agent, purpose="comment_reply", system=system,
                              user=user + "\nNOTE: this comment is not a question. It needs no fact - reply to what they "
                                          "said (a compliment, joke or remark), with should_reply=true.",
                              schema=SCHEMA, max_tokens=700, cache=False, effort="medium", model_override=_smart_model(db, c, u))
                d = dict(res.data)
            d["reply"] = (d.get("reply") or "").strip()
            d["generator"] = f"{res.provider}:{res.model}"
            return d, float(getattr(res, "cost", 0.0))
        except ai.AIUnavailable:
            pass
    return fallback(db, c, u, facts), 0.0


def fallback(db: Session, c: Comment, u: dict, facts: dict[str, str]) -> dict:
    """No AI: reuse the owner's *own* phrasing for simple intents, or answer from a verified fact."""
    from .. import settings
    from .lang import is_emoji_only
    intent = u.get("intent")
    lang = u.get("language")
    text = (c.text or "").strip()
    if text and is_emoji_only(text) and settings.get(db, "comments.reply_to_emoji"):
        emo = _first_emoji(text)
        if emo:
            return {"should_reply": True, "reply": emo * (1 if emo in "🫡🙏" else 2), "uses_facts": [], "needs_owner": False,
                    "reason": "emoji reaction mirrored", "generator": "deterministic:emoji"}
    # Owner rule (18 Dec 2026): with no AI the app never writes words in public. An old saved reply or a fact picked by
    # the keyword classifier can be off-topic ("why your account is private..." under a compliment). Only a mirrored
    # emoji is safe; everything else stays a like and is answered by the AI when it is back (the job retries by itself).
    needs = bool(u.get("facts_needed")) and not all(f in facts for f in u.get("facts_needed", []))
    return {"should_reply": False, "reply": "", "uses_facts": [], "needs_owner": needs,
            "reason": "no safe deterministic reply available", "generator": "deterministic"}


SAFE_FALLBACK_SOURCES = ("owner_seed", "owner_kb", "owner_approved")


def _generic_reply(text: str) -> bool:
    """A reply that can safely be pasted under any compliment: short, no question, no ellipsis, no address to 'you'."""
    t = (text or "").strip()
    if not t or len(t.split()) > 6 or re.search(r"[?؟…]|\.{2,}", t):
        return False
    return not re.search(r"\b(why|how|what|where|when|who|your|you're|account|profile)\b|ليش|شنو|وين|متى", t, re.I)


def _first_emoji(text: str) -> str:
    from .lang import is_emoji_char
    for ch in text:
        if is_emoji_char(ch) and ch not in "\ufe0f\u200d":
            return ch
    return ""


def _pick_unused(db: Session, examples: list):
    recent = {(a.payload or {}).get("text", "").strip().lower() for a in
              db.query(CommentAction).filter(CommentAction.action == "reply").order_by(CommentAction.id.desc()).limit(40)}
    fresh = [e for e in examples if e.reply_text.strip().lower() not in recent]
    pool = fresh or examples
    # prefer the top-ranked few, but vary
    return random.choice(pool[:3])


LEADING_MENTIONS = re.compile(r"^(\s*@[\w.]+[,:]?\s*)+")


def strip_noise(text: str) -> str:
    t = re.sub(r"\s+", " ", text or "").strip()
    t = t.strip('"').strip("'")
    # no auto-reply starts by tagging someone; in a thread the executor itself addresses the commenter
    return LEADING_MENTIONS.sub("", t).strip()
