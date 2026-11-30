"""2.0.10: replies read the comment first; stronger model only for comments that need thinking (MOCKED AI)."""
from akgs import settings
from akgs.ai import providers, router
from akgs.comments import reply
from akgs.models import Comment


def _anthropic_route(db):
    settings.set_(db, "ai.providers", {"anthropic": {"enabled": True}})
    settings.set_(db, "ai.routing", {"comment_reply": "anthropic:claude-haiku-5-5"})
    db.commit()


def test_smart_model_only_for_comments_that_need_reading(db, monkeypatch):
    _anthropic_route(db)
    monkeypatch.setattr(router.secret_store, "has", lambda db, name: True)
    q = Comment(text="هذي نفس السيارة الي بالحلبة الاسبوع الي طاف؟", media_id=None)
    joke = Comment(text="bro has nos 😂 my civic can't relate", media_id=None)
    emoji = Comment(text="🔥🔥", media_id=None)
    praise = Comment(text="ما شاء الله", media_id=None)
    assert reply._smart_model(db, q, {"intent": "automotive_question"}) == "claude-sonnet-5-5"
    assert reply._smart_model(db, joke, {"intent": "friendly_joke"}) == "claude-sonnet-5-5"
    assert reply._smart_model(db, emoji, {"intent": "emoji_reaction"}) is None
    assert reply._smart_model(db, praise, {"intent": "compliment"}) is None
    settings.set_(db, "comments.smart_reply_model", "")  # owner can switch it off
    assert reply._smart_model(db, q, {"intent": "automotive_question"}) is None


def test_reply_schema_reads_before_answering():
    props = list(reply.SCHEMA["properties"])
    assert props[:2] == ["understood_as", "what_they_want"]  # understanding comes before the reply text
    assert "understood_as" in reply.SCHEMA["required"]


def test_long_system_prompt_is_cached_and_cost_counts_cache(monkeypatch):
    sent = {}

    class Usage:
        input_tokens, output_tokens = 100, 50
        cache_creation_input_tokens, cache_read_input_tokens = 0, 4000

    class Block:
        type, text = "text", '{"ok": true}'

    class Resp:
        stop_reason, content, usage, model = "end_turn", [Block()], Usage(), "claude-haiku-5-5"

    class Msgs:
        def create(self, **kw):
            sent.update(kw)
            return Resp()

    class Client:
        def __init__(self, **kw):
            self.messages = Msgs()

    import anthropic
    monkeypatch.setattr(anthropic, "Anthropic", Client)
    p = providers.AnthropicProvider("k", {})
    res = p.complete("claude-haiku-5-5", providers.AIRequest(system="x" * 7000, user="hi", schema={"type": "object"}))
    assert sent["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert res.input_tokens == 100 + 400  # cache reads billed at 10%
    p.complete("claude-haiku-5-5", providers.AIRequest(system="short", user="hi", schema={"type": "object"}))
    assert sent["system"] == "short"


def test_tagging_friends_is_not_spam():
    from akgs.comments.safety import screen
    assert not screen("@ali @hasan @moh @jassim شوفوا").spam                     # friends tagged -> like
    assert screen("@a @b @c @d follow my page for cheap followers and big promo deals now").spam
    assert screen("@a @b @c @d https://spam.example").spam


def test_catch_up_all_old_posts_dry_run(db):
    from akgs.comments import engine
    r = engine.catch_up(db, 0, dry_run=True)
    assert r["hours"] == 0 and "would_queue" in r and "estimated_cost_usd" in r


def test_english_comment_with_arabic_reply_is_blocked(db):
    from akgs.comments import quality
    c = Comment(text="This shot is crazy, what camera bro?", media_id=None)
    r = quality.check(db, c, "تسلم حبيبي", {"language": "en", "intent": "compliment"})
    assert any(b.startswith("reply language") for b in r.blocking)
    assert not any(b.startswith("reply language") for b in quality.check(db, c, "🔥🙏", {"language": "en"}).blocking)
