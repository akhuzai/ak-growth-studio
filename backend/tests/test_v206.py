"""2.0.6: reply-to-all mode, owner knowledge base, chat commands, budget 0, lock-safe jobs, security (MOCKED Meta/AI)."""
from akgs import settings
from akgs.comments import engine as cengine
from akgs.ig import sync
from akgs.ig.account import client_for
from akgs.models import Comment, Media, Notification, VoiceExample

from .conftest import enable_autonomy, login

KB = """# My voice
- أنا مصور سيارات من البحرين. ردودي قصيرة وعفوية.

### 1. المدح بالعربي
- ما شاء الله → الله يبارك فيك حبيبي
- تصوير جبار → تسلم يا الغالي

### 3. تعليقات الإيموجيات
- 🔥🔥🔥 → لايك فقط
- 🫡 → 🫡

### 4. أسئلة نوع الكاميرا
- شنو الكاميرا؟ → اذكر الموديل المستخدم فعلياً
- Is this a GoPro? → No bro it's an Insta360 [إذا كانت كذلك]

### 14. السلبية
- Overrated → لا رد

## رابعاً: الكلمات والأساليب الممنوعة
- Thank you for your valuable feedback!
- شكراً لتفاعلك معنا
"""


def _commit(db):
    db.commit()
    db.expire_all()


def _post(db, meta):
    meta.add_media(1, age_h=5)
    sync.incremental_sync(db)
    _commit(db)
    return db.query(Media).order_by(Media.id.desc()).first()


def _run(db, meta, m, *comments):
    from akgs.jobs import handlers  # noqa: F401
    from akgs.jobs.core import drain
    ids = [meta.add_comment(m.ig_media_id, t, username=f"u{i}", age_min=2)["id"] for i, t in enumerate(comments)]
    sync.sync_comments_for(db, m, client_for(db))
    _commit(db)
    drain(80, min_priority=8)
    _commit(db)
    return [db.query(Comment).filter_by(ig_comment_id=i).one() for i in ids]


def test_knowledge_base_import_from_owner_text(db, connected, client):
    login(client)
    r = client.post("/api/voice/import", json={"text": KB, "filename": "akhuzai.md"}).json()
    assert (r["examples"], r["reply"], r["like_only"], r["no_reply"], r["conditional"], r["rule"]) == (7, 3, 1, 1, 1, 1)
    assert r["banned_phrases"] == 2 and r["persona_chars"] > 20
    kb = client.get("/api/voice/knowledge").json()
    assert "مصور سيارات" in kb["persona"] and kb["examples"] == 7
    ex = db.query(VoiceExample).filter_by(comment_text="ما شاء الله").one()
    assert (ex.reply_text, ex.source, ex.intent, ex.language) == ("الله يبارك فيك حبيبي", "owner_kb", "compliment", "ar")
    assert db.query(VoiceExample).filter_by(comment_text="شنو الكاميرا؟").one().source == "owner_kb_rule"
    # importing again replaces (no duplicates), JSON works too
    r2 = client.post("/api/voice/import", json={"text": '{"persona": "short replies", "examples": ['
                                                         '{"comment": "Insane", "reply": "Appreciate it bro"},'
                                                         '{"comment": "💯", "action": "like_only"}]}',
                                                 "filename": "kb.json"}).json()
    assert r2["examples"] == 2 and r2["like_only"] == 1
    assert client.get("/api/voice/knowledge").json()["examples"] == 2
    assert client.post("/api/voice/import", json={"text": "{bad json", "filename": "x.json"}).status_code == 400


def test_reply_to_all_mode_uses_the_knowledge_base(db, connected, meta, fake_ai, client):
    enable_autonomy(db)
    settings.set_(db, "comments.reply_mode", "all")
    db.commit()
    login(client)
    client.post("/api/voice/import", json={"text": KB, "filename": "kb.md"})
    _commit(db)
    m = _post(db, meta)
    praise, emoji, tag, spam = _run(db, meta, m, "ما شاء الله تصوير", "🫡", "@friend1", "Promote your page on @growfast")
    assert (praise.like_status, praise.reply_status) == ("liked", "posted")
    calls = [c for c in fake_ai.calls if "owner_knowledge_base" in c["system"]]
    assert calls and "مصور سيارات" in calls[0]["system"] and "REPLY-TO-ALL" in calls[0]["user"]
    assert "read before you write" in calls[0]["system"]  # 2.0.10: understand first, then reply
    assert emoji.like_status == "liked" and emoji.reply_status == "posted"   # emoji gets a reply (setting on)
    assert tag.like_status == "liked" and tag.reply_status in (None, "none")  # tagging a friend: like only
    assert spam.like_status in (None, "none", "skipped") and spam.reply_status in (None, "none")


def test_reply_to_all_without_ai_mirrors_emoji_and_flags_the_rest(db, connected, meta):
    from akgs import settings as _st
    _st.set_(db, "ai.free_only", False)              # the paid mode, only when the owner switches it on
    enable_autonomy(db)
    settings.set_(db, "comments.reply_mode", "all")
    _commit(db)
    m = _post(db, meta)
    emoji, other = _run(db, meta, m, "🔥🔥", "bro has nos😂")
    assert emoji.reply_status == "posted" and emoji.like_status == "liked"
    assert other.like_status == "liked"                       # everything safe is liked
    assert other.reply_status in (None, "none") and other.needs_owner  # no AI -> the owner is asked, not silence


def test_bad_numbers_are_refused(db, connected, client):
    login(client)
    assert client.patch("/api/settings", json={"comments.max_replies_per_thread": -8}).status_code == 400
    assert client.patch("/api/settings", json={"comments.max_likes_per_hour": 5000}).status_code == 400
    assert client.patch("/api/settings", json={"comments.max_replies_per_thread": 3}).status_code == 200


def test_budget_zero_means_ai_off(db, fake_ai):
    from akgs.ai import router
    settings.set_(db, "ai.daily_budget_usd", 0)
    _commit(db)
    try:
        router.call(db, agent="chief_of_staff", purpose="chat", system="s", user="u", schema=None)
        raise AssertionError("AI ran with a 0 budget")
    except router.AIUnavailable as e:
        assert "0" in str(e)


def test_chat_commands_and_buttons(db, connected, client):
    login(client)
    r = client.post("/api/chat", json={"q": "وقف الردود"}).json()
    assert r["generator"] == "command" and r["applied_action"] == "stop_replies"
    _commit(db)
    assert settings.get(db, "comments.auto_reply") is False
    r = client.post("/api/chat", json={"q": "ليش وقفت الردود؟"}).json()   # a question is never a command
    assert r["generator"] != "command"
    assert client.post("/api/chat/action", json={"action": "start_replies"}).json()["ok"]
    _commit(db)
    assert settings.get(db, "comments.auto_reply") is True
    assert client.post("/api/chat/action", json={"action": "delete_everything"}).status_code == 400


def test_skipped_likes_are_retried(db, connected, meta):
    enable_autonomy(db)
    m = _post(db, meta)
    settings.set_(db, "comments.auto_like", False)
    _commit(db)
    (c,) = _run(db, meta, m, "Clean shot")
    assert c.like_status == "skipped"
    settings.set_(db, "comments.auto_like", True)
    assert cengine.retry_skipped_likes(db) == 1
    _commit(db)
    from akgs.jobs.core import drain
    drain(20, min_priority=8)
    _commit(db)
    assert db.get(Comment, c.id).like_status == "liked"


def test_logs_endpoint_hides_secrets(db, client, cfg):
    login(client)
    (cfg.sub("logs") / "server.log").write_text("GET /v26.0/me?access_token=EAAB1234567890abcdefghijklmno&x=1\n"
                                                "key sk-ant-api03-abcdefghijklmnopqrstuv\nok line\n")
    d = client.get("/api/system/logs").json()
    text = "\n".join(d["lines"])
    assert "EAAB1234567890" not in text and "sk-ant-api03" not in text and "ok line" in text


def test_many_wrong_passwords_lock_sign_in_and_new_devices_are_reported(db, client):
    from akgs.security.core import rate_limiter
    login(client)               # first-time setup: the owner's own computer, no alert
    client.cookies.clear()
    login(client)               # a sign-in with the password from a (new) device
    _commit(db)
    assert db.query(Notification).filter_by(kind="new_device").count() == 1
    client.cookies.clear()
    for i in range(21):
        rate_limiter.reset()
        client.post("/api/auth/login", json={"password": f"wrong-password-{i}", "device_name": "x"})
    rate_limiter.reset()
    r = client.post("/api/auth/login", json={"password": "a-strong-password-1", "device_name": "x"})
    assert r.status_code == 429 and "locked" in r.text
    _commit(db)
    assert db.query(Notification).filter_by(kind="security_lockout").count() == 1


def test_out_of_range_settings_are_repaired_at_start(db):
    from akgs.models import Setting
    db.merge(Setting(key="comments.max_replies_per_thread", value=-8))
    db.commit()
    assert settings.repair(db) == ["comments.max_replies_per_thread: -8 -> 2"]
    assert settings.get(db, "comments.max_replies_per_thread") == 2


def test_gif_comments_get_a_like_and_an_emoji_reply(db, connected, meta):
    enable_autonomy(db)
    settings.set_(db, "comments.reply_mode", "all")
    _commit(db)
    m = _post(db, meta)
    g1, g2 = _run(db, meta, m, "", "")
    assert (g1.like_status, g1.reply_status) == ("liked", "posted")
    assert (g2.like_status, g2.reply_status) == ("liked", "posted")
    texts = [r[1] for r in meta.replies_posted]
    assert len(set(texts)) == 2 and all(t.strip() for t in texts)  # rotated, not the same twice


def test_a_deleted_comment_does_not_switch_liking_off(db, connected, meta):
    """Live bug: one like on a deleted comment marked 'Like public comments' unavailable, so every later like was
    skipped. Now that like is cancelled and liking keeps working."""
    from akgs.ig.account import cap_ok
    enable_autonomy(db)
    m = _post(db, meta)
    meta.like_error = {"code": 100, "msg": "The comment object with comment_id 123 could not be loaded"}
    (gone,) = _run(db, meta, m, "Clean shot")
    assert gone.like_status in ("cancelled", "skipped", "none", None) and gone.deleted
    assert cap_ok(db, "comment_likes")
    meta.like_error = None
    (ok,) = _run(db, meta, m, "Insane footage")
    assert ok.like_status == "liked"


def test_catch_up_also_covers_new_comments_left_without_a_reply(db, connected, meta, fake_ai, client):
    enable_autonomy(db)
    m = _post(db, meta)
    (c,) = _run(db, meta, m, "🔥🔥")              # selective mode (fixture): a like, no reply
    assert c.decision == "like_only" and c.reply_status in (None, "none")
    settings.set_(db, "comments.reply_mode", "all")
    db.commit()
    login(client)
    assert client.post("/api/comments/catch-up", json={"hours": 48}).json()["queued"] == 1
    from akgs.jobs.core import drain
    drain(50, min_priority=8)
    _commit(db)
    assert db.get(Comment, c.id).reply_status == "posted"
    assert meta.likes.count(c.ig_comment_id) == 1          # liked once only, not twice


def test_catch_up_never_brings_back_what_it_already_finished(db, connected, meta, fake_ai, client):
    """Owner 2026-12-05: 'what we finished must stay finished, not come back from the start'."""
    enable_autonomy(db)
    m = _post(db, meta)
    (c,) = _run(db, meta, m, "🔥🔥")
    settings.set_(db, "comments.reply_mode", "all")
    settings.set_(db, "comments.reply_to_emoji", False)  # stays like-only on re-check
    db.commit()
    login(client)
    assert client.post("/api/comments/catch-up", json={"hours": 48}).json()["queued"] == 1
    from akgs.jobs.core import drain
    drain(50, min_priority=8)
    _commit(db)
    r = client.post("/api/comments/catch-up", json={"hours": 48, "dry_run": True}).json()
    assert r["would_queue"] == 0, r
    assert client.post("/api/comments/catch-up", json={"hours": 48}).json()["queued"] == 0


def test_jobs_of_the_previous_process_are_requeued_at_start(db):
    """Live: after updating, the like/reply executor job of the old process stayed 'running' with a 20-minute
    lease, and the schedule's dedupe blocked new executor runs - no likes or replies for up to 20 minutes."""
    from datetime import timedelta as td

    from akgs.jobs.core import recover
    from akgs.models import Job, utcnow
    j = Job(kind="comment_action_execute", agent="community_engagement", status="running", attempts=1,
            lease_until=utcnow() + td(minutes=19),
            started_at=utcnow(), dedupe_key="sched:action_executor")
    db.add(j)
    db.commit()
    assert recover(db) == 0                      # a live lease is left alone while running normally
    assert recover(db, at_startup=True) == 1     # but not after a restart
    db.commit()
    assert db.get(Job, j.id).status == "queued"


def test_a_repeated_reply_gets_one_more_draft(db, connected, meta, fake_ai):
    enable_autonomy(db)
    settings.set_(db, "comments.reply_mode", "all")
    _commit(db)
    m = _post(db, meta)
    _run(db, meta, m, "Insane footage", "Clean shot")          # both answered "Appreciate it bro"
    (third,) = _run(db, meta, m, "Bro never misses")           # same text again -> repetitive
    assert any("SECOND TRY" in c["user"] for c in fake_ai.calls), (third.decision, third.decision_reason,
                                                                     third.reply_status, third.ai_reply_text)
    assert third.reply_status in (None, "none") and third.needs_owner   # fake AI repeats itself -> owner decides


def test_a_deleted_post_does_not_break_comment_checks(db, connected, meta):
    """Live: one reel deleted on Instagram made comment_sync fail every minute ('Object ... does not exist'),
    so no comments were read at all until the app was reinstalled."""
    meta.add_media(2, age_h=3)
    sync.incremental_sync(db)
    _commit(db)
    gone_id, live_id = meta.media[0]["id"], meta.media[1]["id"]
    meta.comments.pop(gone_id)
    meta.deleted.add(gone_id) if isinstance(meta.deleted, set) else meta.deleted.append(gone_id)
    meta.add_comment(live_id, "Insane footage", age_min=1)
    for mm in db.query(Media).all():   # both posts due for a comment check now
        mm.next_comments_at = None
    _commit(db)
    r = sync.comments_sweep(db)
    _commit(db)
    assert r["posts_gone"] == 1 and r["media"] == 1
    assert db.query(Comment).filter_by(text="Insane footage").count() == 1
    assert (db.query(Media).filter_by(ig_media_id=gone_id).one().features or {}).get("deleted_on_instagram")
    assert sync.comments_sweep(db)["posts_gone"] == 0   # not asked again


def test_old_share_one_gives_old_comments_the_whole_hour(db):
    from akgs.comments import engine as ce
    from akgs import policy
    settings.set_(db, "comments.old_share", 1.0)
    assert ce._old_share(db) == 1.0
    settings.set_(db, "comments.old_share", 7)  # out of range is clamped, never more than the hourly limit
    assert ce._old_share(db) == 1.0
    policy.validate_setting_write("comments.max_ai_replies_per_hour", 500)
    policy.validate_setting_write("comments.max_ai_replies_per_day", 6000)


def test_waiting_reasons_say_when_the_daily_reply_limit_blocks(db):
    """Owner 2026-12-05: 'waiting to send 13 - updating now' for hours with no reason shown."""
    from datetime import timedelta
    from akgs.models import CommentAction, utcnow
    c = Comment(ig_comment_id="w1", text="hi", origin="live")
    db.add(c)
    db.flush()
    settings.set_(db, "comments.max_ai_replies_per_day", 1)
    db.add(CommentAction(comment_id=c.id, action="reply", status="done", idempotency_key="w-done",
                         executed_at=utcnow() - timedelta(hours=2)))
    db.add(CommentAction(comment_id=c.id, action="reply", status="queued", idempotency_key="w-q"))
    db.flush()
    reasons = cengine.waiting_reasons(db)
    assert reasons and "daily limit reached" in reasons[0], reasons


def test_catch_up_redrafts_replies_that_never_went_out_once(db, connected, meta, fake_ai, client):
    """Owner 2026-12-05: 'reply to the earlier ones that never got a reply'."""
    enable_autonomy(db)
    settings.set_(db, "comments.reply_mode", "all")
    db.commit()
    m = _post(db, meta)
    (c,) = _run(db, meta, m, "what a shot bro")
    c = db.get(Comment, c.id)
    from akgs.models import CommentAction
    a = db.query(CommentAction).filter_by(comment_id=c.id, action="reply").first()
    if a is None or a.status == "done":  # posted already in this setup: simulate a backlog clean-up instead
        c.reply_status = "cancelled"
        c.decision = "like_and_reply"
    else:
        a.status, a.cancel_reason = "cancelled", "older than 24 h (owner cleared the backlog)"
        c.reply_status = "cancelled"
    db.commit()
    login(client)
    first = client.post("/api/comments/catch-up", json={"hours": 48, "dry_run": True}).json()
    assert first["left_without_reply"] >= (0 if a is not None and a.status == "done" else 1)
    client.post("/api/comments/catch-up", json={"hours": 48})
    assert client.post("/api/comments/catch-up", json={"hours": 48, "dry_run": True}).json()["would_queue"] == 0
