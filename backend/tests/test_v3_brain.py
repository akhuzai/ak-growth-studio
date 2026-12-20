"""v3 brain: context before every reply, the self-check, learning from outcomes, teach-me, pulse and smart like pacing.
All data is local and MOCKED (fake Meta Graph API, fake AI provider) - no real account."""
from __future__ import annotations

from datetime import timedelta

import pytest

from akgs import settings
from akgs.comments import brain, critic, engine, learning
from akgs.models import Comment, CommentAction, Fact, Job, Lesson, Media, Notification, ReplyRecord, VoiceExample, utcnow


def _media(db, caption="Night pull GT3", ig="m-v3"):
    from akgs.models import IGAccount
    acct = db.query(IGAccount).first()
    if not acct:
        acct = IGAccount(ig_user_id="u-v3", login_type="facebook", token_secret_name="t")
        db.add(acct)
        db.flush()
    m = Media(ig_media_id=ig, account_id=acct.id, media_type="VIDEO", media_product_type="REELS", caption=caption,
              is_story=False, timestamp=utcnow() - timedelta(hours=5))
    db.add(m)
    db.flush()
    return m


def _c(db, cid, text, m=None, user="fan1", **kw):
    kw.setdefault("timestamp", utcnow() - timedelta(minutes=30))
    c = Comment(ig_comment_id=cid, text=text, media_id=m.id if m else None, username=user, **kw)
    db.add(c)
    db.flush()
    return c


def test_commenter_tiers_and_replies_they_got(db):
    m = _media(db)
    for i in range(6):
        _c(db, f"h{i}", f"fire {i}", m, user="regular1", sentiment="positive", language="en")
    _c(db, "h-root", "what camera?", m, user="regular1")
    db.add(ReplyRecord(ig_comment_id="r-h", parent_ig_id="h-root", text="Insta360 bro", provenance="ai"))
    db.flush()
    now = _c(db, "h-now", "insane again", m, user="regular1")
    p = brain.commenter(db, "regular1", exclude_id=now.id)
    assert p["tier"] == "regular" and p["earlier_comments"] == 7 and p["usual_language"] == "en"
    assert p["replies_they_got"][0] == {"text": "Insta360 bro", "by": "ai"}
    assert brain.commenter(db, "nobody")["tier"] == "first_time"
    assert [brain.tier_for(n) for n in (0, 1, 5, 25)] == ["first_time", "returning", "regular", "superfan"]


def test_post_state_groups_open_questions(db):
    m = _media(db)
    for i in range(3):
        _c(db, f"q{i}", "what camera is this", m, user=f"u{i}", intent="camera_question",
           understanding={"facts_needed": ["camera"]}, sentiment="neutral")
    _c(db, "q-done", "camera?", m, user="u9", intent="camera_question", reply_status="posted")
    _c(db, "ok1", "clean", m, user="u8", intent="compliment", sentiment="positive")
    st = brain.post_state(db, m)
    assert st["comments_total"] == 5 and st["mood"]["positive"] == 1
    cam = next(q for q in st["questions"] if q["about"] == "camera")
    assert cam == {"about": "camera", "asked": 4, "still_open": 3}


def test_reply_prompt_carries_the_brain_and_only_approved_rules(db, connected, fake_ai):
    settings.set_(db, "comments.reply_mode", "all")
    settings.set_(db, "comments.emoji_first", False)  # words, so the AI drafts
    m = _media(db)
    _c(db, "old1", "first video was crazy", m, user="returner", origin="live", process_state="done")
    db.add(Lesson(kind="reply_rule", summary="PENDING-RULE-xyz", confidence="pending", needs_review=True))
    db.add(Lesson(kind="reply_rule", summary="Keep replies under eight words", confidence="approved"))
    c = _c(db, "new1", "this one is even better", m, user="returner", origin="live")
    db.commit()
    engine.process(db, c)
    drafts = [x for x in fake_ai.calls if "draft short public replies" in x["system"]]
    assert drafts, "the reply was drafted"
    user, system = drafts[0]["user"], drafts[0]["system"]
    assert "THE BRAIN" in system
    assert "who_is_commenting" in user and "'tier': 'returning'" in user
    assert "this_post_right_now" in user and "account_right_now" in user
    assert "Keep replies under eight words" in user and "PENDING-RULE-xyz" not in user
    tr = c.understanding.get("brain")
    assert tr and tr["tier"] == "returning" and any("Person: returning" in s for s in tr["steps"])


def test_self_check_can_turn_a_reply_into_a_like(db, connected, fake_ai):
    settings.set_(db, "comments.reply_mode", "all")
    settings.set_(db, "comments.self_check", True)
    settings.set_(db, "comments.emoji_first", False)
    fake_ai.critic_verdicts = ["like_only"]
    m = _media(db)
    c = _c(db, "sc1", "love the sound", m, user="s1", origin="live")
    db.commit()
    engine.process(db, c)
    assert c.understanding["self_check"]["verdict"] == "like_only"
    assert "self-check" in c.decision_reason and c.reply_status != "queued"
    assert not db.query(CommentAction).filter_by(comment_id=c.id, action="reply").first()


def test_self_check_rewrite_drafts_again(db, connected, fake_ai):
    settings.set_(db, "comments.reply_mode", "all")
    settings.set_(db, "comments.self_check", True)
    settings.set_(db, "comments.emoji_first", False)
    fake_ai.critic_verdicts = ["rewrite", "post"]
    m = _media(db)
    c = _c(db, "sc2", "that launch tho", m, user="s2", origin="live")
    db.commit()
    engine.process(db, c)
    drafts = [x for x in fake_ai.calls if "draft short public replies" in x["system"]]
    assert len(drafts) == 2 and "self-check: answer what they said" in drafts[1]["user"]
    assert c.understanding["self_check"]["verdict"] == "post" and c.understanding["self_check"]["rewritten"] is True


def test_same_reply_to_the_same_person_is_never_sent_twice(db):
    c = Comment(ig_comment_id="x1", text="nice")
    out, cost = critic.review(db, c, {}, "Appreciate it bro!", already_got=["appreciate it bro"])
    assert out["verdict"] == "rewrite" and out.get("deterministic") and cost == 0.0


def test_outcomes_give_measured_what_works_only_with_enough_data(db):
    m = _media(db)
    for style, text, n, liked in (("short", "Appreciate it bro", 25, 15), ("emoji", "🔥🔥", 25, 5)):
        for i in range(n):
            p = _c(db, f"p-{style}-{i}", "fire", m, user=f"w{style}{i}", intent="compliment")
            _c(db, f"r-{style}-{i}", text, m, user="akhuzai", from_owner=True, parent_ig_id=p.ig_comment_id,
               understanding={"like_count": 1 if i < liked else 0})
            db.add(ReplyRecord(ig_comment_id=f"r-{style}-{i}", parent_ig_id=p.ig_comment_id, text=text, provenance="ai"))
    db.flush()
    st = learning.stats(db, fresh=True)
    assert st["by_style"]["short"]["liked_pct"] == 60.0 and st["by_style"]["emoji"]["liked_pct"] == 20.0
    ww = learning.what_works(db, "compliment")
    assert ww and "short text replies were liked back 60.0% (n=25)" in ww[0] and "measured" in ww[0]
    learning._STATS.update(t=0.0, v=None)


def test_what_works_says_nothing_below_the_minimum_sample(db):
    learning._STATS.update(t=0.0, v=None)
    assert learning.what_works(db, "compliment") == []


def test_distilled_lessons_wait_for_the_owner(db, fake_ai):
    for i in range(3):
        db.add(VoiceExample(comment_text=f"what camera {i}", reply_text="I'll check bro", source="owner_correction"))
    db.commit()
    out = learning.distill(db)
    assert out["added"] == 1
    les = db.query(Lesson).filter_by(kind="reply_rule").one()
    assert les.confidence == "pending" and les.needs_review and brain.approved_rules(db) == []
    learning.set_lesson(db, les.id, True)
    assert brain.approved_rules(db) == ["Never guess the camera - say you will check"]


def test_teach_me_answers_the_open_questions_again(db):
    m = _media(db)
    for i in range(3):
        _c(db, f"t{i}", "what camera bro?", m, user=f"t{i}", intent="camera_question", process_state="done",
           understanding={"facts_needed": ["camera"]}, decision="like_only",
           decision_reason="drafting chose like-only (needs an unverified fact)")
    db.commit()
    g = learning.gaps(db)
    assert len(g) == 1 and g[0]["topic"] == "camera" and g[0]["count"] == 3 and g[0]["per_video"]
    with pytest.raises(ValueError):
        learning.teach(db, "camera", "Insta360 X5")  # per-video fact needs the post
    out = learning.teach(db, "camera", "Insta360 X5", media_id=m.id)
    assert out["answered_again"] == 3 and out["scope"] == "media"
    f = db.query(Fact).filter_by(key="camera", media_id=m.id).one()
    assert f.verified and f.source == "owner_teach"
    assert db.query(Job).filter_by(kind="comment_process").count() == 3
    assert all(c.process_state == "new" for c in db.query(Comment).filter(Comment.ig_comment_id.like("t%")))


def test_smart_pacing_spreads_likes_over_the_hour(db):
    settings.set_(db, "comments.smart_like_pacing", True)
    settings.set_(db, "comments.max_likes_per_hour", 120)  # one like about every 30 s
    m = _media(db)
    for i in range(10):
        c = _c(db, f"lk{i}", "fire", m, user=f"l{i}")
        db.add(CommentAction(comment_id=c.id, action="like", idempotency_key=f"like:lk{i}"))
    db.commit()
    now = utcnow() + timedelta(seconds=1)
    assert len([a for a in engine.pick_due(db, now) if a.action == "like"]) == 1  # first like: just one
    done = db.query(CommentAction).filter_by(action="like").first()
    done.status, done.executed_at = "done", now - timedelta(seconds=5)
    db.commit()
    assert engine.like_room_now(db, now) == 0  # 5 s after the last like: wait
    done.executed_at = now - timedelta(seconds=120)
    db.commit()
    assert 1 <= engine.like_room_now(db, now) <= engine.MAX_LIKES_PER_TICK  # never a burst
    settings.set_(db, "comments.smart_like_pacing", False)
    assert engine.like_room_now(db, now) > 100


def test_a_block_halves_the_like_speed_and_clean_days_raise_it(db):
    settings.set_(db, "comments.smart_like_pacing", True)
    settings.set_(db, "comments.max_likes_per_hour", 120)
    m = _media(db)
    now = utcnow()
    for i in range(5):
        c = _c(db, f"b{i}", "x", m, user=f"b{i}")
        db.add(CommentAction(comment_id=c.id, action="like", status="failed", executed_at=now - timedelta(minutes=i),
                             error="The action attempted has been deemed abusive or is otherwise disallowed",
                             idempotency_key=f"b{i}"))
    db.commit()
    engine._trip_breaker_if_needed(db, "like")
    assert engine.breaker_open(db, "like")
    assert settings.get(db, "comments.like_pace") == 60 and engine.hourly_limit(db, "like") == 60
    assert learning.recover_like_pace(db).get("waiting")  # not a full day yet
    for a in db.query(CommentAction).filter_by(status="failed"):
        a.executed_at = now - timedelta(hours=30)
    settings.set_(db, "comments.like_pace_changed_at", (now - timedelta(hours=25)).isoformat())
    db.commit()
    assert learning.recover_like_pace(db)["pace"] == 72
    settings.set_(db, "comments.like_pace", 110)
    settings.set_(db, "comments.like_pace_changed_at", (now - timedelta(hours=25)).isoformat())
    assert learning.recover_like_pace(db)["pace"] is None and engine.hourly_limit(db, "like") == 120  # back to his own limit


def test_a_negative_spike_pauses_replies_on_that_post(db, connected):
    from akgs.intel import pulse
    settings.set_(db, "comments.reply_mode", "all")
    m = _media(db, caption="Drift battle", ig="m-spike")
    for i in range(6):
        _c(db, f"n{i}", "this is fake and boring", m, user=f"angry{i}", sentiment="negative",
           timestamp=utcnow() - timedelta(minutes=10 + i))
    _c(db, "n-pos", "love it", m, user="happy", sentiment="positive", timestamp=utcnow() - timedelta(minutes=3))
    db.commit()
    out = pulse.run(db)
    assert out["spikes"] == 1 and out["paused"] == 1
    assert brain.post_paused_until(db.get(Media, m.id)) is not None
    assert db.query(Notification).filter(Notification.kind == "negative_spike").count() == 1
    c = _c(db, "n-new", "nice shot", m, user="calm", origin="live")
    db.commit()
    engine.process(db, c)
    assert "replies paused on this post" in (c.decision_reason or "")
    assert not db.query(CommentAction).filter_by(comment_id=c.id, action="reply").first()


def test_brain_api(client):
    from tests.conftest import login
    assert client.get("/api/brain/overview").status_code in (401, 403)
    login(client)
    ov = client.get("/api/brain/overview")
    assert ov.status_code == 200
    body = ov.json()
    for k in ("pulse", "account", "learning", "lessons", "gaps", "pacing", "switches", "recent"):
        assert k in body
    assert body["pacing"]["enabled"] is True and body["switches"]["self_check"] is True
    r = client.post("/api/brain/lessons", json={"text": "Never promise a part 2 date"})
    assert r.status_code == 200 and r.json()["state"] == "approved"
    assert [x["rule"] for x in client.get("/api/brain/lessons?state=approved").json()] == ["Never promise a part 2 date"]
    assert client.post("/api/brain/teach", json={"topic": "camera", "answer": "X5"}).status_code == 400
    for path in ("/api/brain/gaps", "/api/brain/people", "/api/brain/pulse", "/api/brain/posts", "/api/brain/outcomes"):
        assert client.get(path).status_code == 200, path
    assert client.post("/api/brain/learn-now").json()["queued"] is True


def test_v3_code_passes_the_developer_page_checks():
    """The new modules go out as Developer-page proposals: none may mention the messaging API surface."""
    from pathlib import Path
    from akgs import hotpatch
    root = Path(__file__).resolve().parents[1] / "akgs"
    for rel in ("comments/brain.py", "comments/critic.py", "comments/learning.py", "intel/pulse.py", "api/routes_brain.py"):
        p = f"akgs/{rel}"
        assert not hotpatch.is_protected(p)
        text = (root / rel).read_text(encoding="utf-8")
        assert not hotpatch.DM_RE.search(text), rel
        compile(text, rel, "exec")


def test_a_reply_gone_with_its_deleted_comment_is_not_counted_as_removed(db):
    """The commenter deleted their comment, so our reply vanished with it: not a sign the owner disliked the reply."""
    m = _media(db)
    p1 = _c(db, "gone-1", "nice", m, user="g1", intent="compliment", deleted=True)
    p2 = _c(db, "kept-1", "nice", m, user="g2", intent="compliment")
    for p in (p1, p2):
        db.add(ReplyRecord(ig_comment_id=f"r-{p.ig_comment_id}", parent_ig_id=p.ig_comment_id, text="🔥", provenance="ai_removed",
                           removed_at=utcnow()))
    db.flush()
    out = learning.outcomes(db)
    assert sorted(r["removed"] for r in out) == [False, True]


def test_no_lesson_from_zero_likes_but_wrote_back_counts(db):
    """Instagram may report 0 likes on every reply: that is not a lesson. Whether people wrote back still is."""
    m = _media(db)
    for style, text, n, back in (("long", "That pull was unreal, thanks for watching bro", 25, 8), ("emoji", "🔥🔥", 25, 0)):
        for i in range(n):
            p = _c(db, f"z-{style}-{i}", "fire", m, user=f"z{style}{i}", intent="compliment", timestamp=utcnow() - timedelta(hours=5))
            _c(db, f"zr-{style}-{i}", text, m, user="akhuzai", from_owner=True, parent_ig_id=p.ig_comment_id, understanding={"like_count": 0})
            db.add(ReplyRecord(ig_comment_id=f"zr-{style}-{i}", parent_ig_id=p.ig_comment_id, text=text, provenance="ai",
                               created_at=utcnow() - timedelta(hours=4)))
            if i < back:
                _c(db, f"zb-{style}-{i}", "haha thanks", m, user=f"z{style}{i}", parent_ig_id=p.ig_comment_id, sentiment="positive",
                   timestamp=utcnow() - timedelta(hours=3))
    db.flush()
    learning._STATS.update(t=0.0, v=None)
    ww = learning.what_works(db, "compliment")
    learning._STATS.update(t=0.0, v=None)
    assert not any("liked back" in w for w in ww)
    assert ww and "people wrote back to longer replies 32.0% of the time (n=25)" in ww[0]


def test_a_reply_that_vanished_with_its_comment_is_not_blamed_on_the_owner(db):
    from akgs.ig import sync
    from akgs.models import Lesson as L
    m = _media(db)
    p1 = _c(db, "vp1", "nice", m, user="v1")
    _c(db, "vr1", "🔥", m, user="akhuzai", from_owner=True, parent_ig_id="vp1")
    _c(db, "vp2", "cool", m, user="v2")
    _c(db, "vr2", "🙏", m, user="akhuzai", from_owner=True, parent_ig_id="vp2")
    for rid, pid in (("vr1", "vp1"), ("vr2", "vp2")):
        db.add(ReplyRecord(ig_comment_id=rid, parent_ig_id=pid, text="x", provenance="ai"))
    db.commit()

    class Stub:
        def list_comments(self, media_id):
            yield [{"id": "vp2", "text": "cool", "timestamp": "2026-12-20T10:00:00+0000", "username": "v2", "replies": {"data": []}}], None
    sync.sync_comments_for(db, m, Stub())
    rr = {r.ig_comment_id: r.provenance for r in db.query(ReplyRecord)}
    assert rr == {"vr1": "ai_parent_deleted", "vr2": "ai_removed"}
    assert db.query(Notification).filter(Notification.kind == "reply_removed").count() == 1
    assert db.query(L).filter(L.kind == "reply_removed").count() == 1

