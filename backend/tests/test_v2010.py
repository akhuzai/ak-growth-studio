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
    from akgs import settings as _st
    _st.set_(db, "ai.free_only", False)              # the paid mode, only when the owner switches it on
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


def test_a_reply_inside_a_thread_is_answered_in_the_parent_thread(db, connected, meta, fake_ai):
    """Live 2026-11-30: '(#100) Field is only available for top-level comments' when replying to a reply."""
    from akgs.ig import sync
    from akgs.ig.account import client_for
    from akgs.jobs import handlers  # noqa: F401
    from akgs.jobs.core import drain
    from akgs.models import Media
    from .conftest import enable_autonomy
    enable_autonomy(db)
    settings.set_(db, "comments.reply_mode", "all")
    meta.add_media(1, age_h=5)
    sync.incremental_sync(db)
    db.commit()
    m = db.query(Media).one()
    m.features = {"comments_baselined": True}
    db.commit()
    top = meta.add_comment(m.ig_media_id, "Insane footage", username="u1", age_min=3)
    nested = meta.add_comment(m.ig_media_id, "Clean shot bro", username="u2", age_min=2, parent=top["id"])
    sync.sync_comments_for(db, m, client_for(db))
    db.commit()
    drain(80, min_priority=8)
    db.commit()
    db.expire_all()
    c = db.query(Comment).filter_by(ig_comment_id=nested["id"]).one()
    assert c.reply_status == "posted", (c.decision, c.decision_reason)
    posted = [x for x in meta.replies_posted if x[1].startswith("@u2 ")]
    assert posted and posted[0][0] == top["id"]          # answered in the parent thread, addressed to u2


def test_two_syncs_saving_the_same_comment_do_not_fail(db, monkeypatch):
    from akgs.comments import engine
    db.add(Comment(ig_comment_id="dup1", text="first", origin="live"))
    db.commit()
    real = db.query

    def stale_query(model, *a, **k):  # simulate the other job saving it right after our check
        q = real(model, *a, **k)
        if model is Comment:
            class Once:
                def filter_by(self, **kw):
                    monkeypatch.setattr(db, "query", real)
                    return type("Q", (), {"first": lambda self: None})()
            return Once()
        return q
    monkeypatch.setattr(db, "query", stale_query)
    c, is_new = engine.ingest(db, {"id": "dup1", "text": "first"}, media=None, via="poll", historical=False)
    assert c.ig_comment_id == "dup1" and is_new is False


def test_core_metrics_are_never_switched_off_for_a_whole_media_type(db):
    """2.0.12: a deleted post had made 'views' look unsupported for every Reel (Viral Radar/DNA showed nothing)."""
    from akgs.models import Setting
    db.add(Setting(key="metrics.unsupported.REELS", value=["views", "reach", "reels_skip_rate"]))
    db.commit()
    fixed = settings.repair(db)
    assert db.get(Setting, "metrics.unsupported.REELS").value == ["reels_skip_rate"]
    assert any("re-enabled" in f for f in fixed)


def test_a_cut_ai_answer_is_asked_again_with_more_room(monkeypatch):
    calls = []

    class Usage:
        def __init__(self, i, o):
            self.input_tokens, self.output_tokens = i, o
            self.cache_creation_input_tokens = self.cache_read_input_tokens = 0

    class Block:
        type = "text"

        def __init__(self, t):
            self.text = t

    class Msgs:
        def create(self, **kw):
            calls.append(kw["max_tokens"])
            if len(calls) == 1:
                return type("R", (), {"stop_reason": "max_tokens", "content": [Block('{"a": "cut')], "usage": Usage(10, 500), "model": "m"})()
            return type("R", (), {"stop_reason": "end_turn", "content": [Block('{"a": "ok"}')], "usage": Usage(10, 20), "model": "m"})()

    class Client:
        def __init__(self, **kw):
            self.messages = Msgs()

    import anthropic
    monkeypatch.setattr(anthropic, "Anthropic", Client)
    res = providers.AnthropicProvider("k", {}).complete("m", providers.AIRequest(system="s", user="u", schema={"type": "object"}, max_tokens=500))
    assert calls == [500, 1000] and res.data == {"a": "ok"} and res.output_tokens == 520


def test_refresh_all_pulls_the_waiting_scheduled_run_forward(db):
    from datetime import timedelta
    from akgs.jobs.core import enqueue
    from akgs.models import Job, utcnow
    from akgs.api.routes_system import refresh_all
    j = enqueue(db, "ig_account_snapshot", {}, dedupe_key="sched:account_snapshot", run_after=utcnow() + timedelta(hours=5))
    db.commit()
    r = refresh_all(db)
    db.commit()
    assert "ig_account_snapshot" in r["already_running"]
    assert db.get(Job, j.id).run_after <= utcnow()
    assert db.query(Job).filter_by(kind="ig_account_snapshot").count() == 1


def test_a_new_reply_on_an_old_post_is_found_in_the_next_minute(db, connected, meta):
    """Live 2026-12-02: replies inside threads on older posts were seen 3-5 hours late."""
    from datetime import timedelta
    from akgs.ig import sync
    from akgs.models import Media, utcnow
    meta.add_media(1, age_h=24 * 30)            # 'mature' post: normally its comments are checked hourly
    sync.incremental_sync(db)
    db.commit()
    m = db.query(Media).one()
    m.features = {**(m.features or {}), "comments_baselined": True}
    top = meta.add_comment(m.ig_media_id, "Insane footage", username="u1", age_min=30)
    m.next_comments_at = None
    db.commit()
    sync.comments_sweep(db)                      # first look: learns the count, schedules the post an hour away
    db.commit()
    assert db.get(Media, m.id).next_comments_at > utcnow() + timedelta(minutes=30)
    meta.add_comment(m.ig_media_id, "@akhuzai 🔥🔥", username="u2", age_min=0, parent=top["id"])
    r = sync.comments_sweep(db)
    db.commit()
    assert r["changed_posts"] == 1 and r["new_live"] == 1
    assert db.query(Comment).filter_by(username="u2").count() == 1


def test_comment_agent_budget_scales_with_owner_budget(db):
    from akgs.ai import router as ai
    settings.set_(db, "ai.daily_budget_usd", 2.0)
    assert ai.agent_daily_budget(db, "comment_understanding") == 1.2       # 60% of $2, not a fixed $0.50
    settings.set_(db, "ai.agent_budgets_usd", {"comment_understanding": 0.3})
    assert ai.agent_daily_budget(db, "comment_understanding") == 0.3       # owner override wins


def test_comments_skipped_for_budget_are_retried_automatically(db):
    from akgs.comments import engine
    from akgs.models import Job, utcnow
    settings.set_(db, "ai.daily_budget_usd", 2.0)
    settings.set_(db, "ai.monthly_budget_usd", 30.0)
    c = Comment(ig_comment_id="b1", text="Can we get another video?", origin="live", process_state="done", needs_owner=True,
                reply_status="none", received_at=utcnow(),
                decision_reason="content_request; drafting chose like-only (AI unavailable or over budget - needs your reply)")
    db.add(c)
    db.commit()
    assert engine.retry_ai_skips(db) == 1
    assert c.process_state == "new" and db.query(Job).filter_by(kind="comment_process").count() == 1


def test_ai_retries_back_off_while_the_credit_is_empty(db):
    from akgs import activity
    from akgs.comments import engine
    from akgs.models import utcnow
    settings.set_(db, "ai.daily_budget_usd", 2.0)
    settings.set_(db, "ai.monthly_budget_usd", 30.0)
    c = Comment(ig_comment_id="b2", text="More please", origin="live", process_state="done", needs_owner=True,
                reply_status="none", received_at=utcnow(), decision_reason="drafting chose like-only (AI unavailable or over budget)")
    db.add(c)
    activity.log(db, "comment_understanding", "AI call failed (comment_reply)", "warn",
                 error="anthropic API error 400: Your credit balance is too low to access the Anthropic API.")
    db.commit()
    assert engine.retry_ai_skips(db) == 0 and c.process_state == "done"


def test_video_doctor_explains_a_weak_and_a_winning_reel(db, connected):
    """Real-number funnel reading vs the owner's own Reels; nothing invented when numbers are missing."""
    from datetime import timedelta
    from akgs.intel import doctor
    from akgs.ig.account import active_account
    from akgs.models import Idea, Media, MetricSnapshot, Notification, utcnow
    acct = active_account(db).id

    def reel(i, views, skip, watch, shares, age_h=60):
        m = Media(ig_media_id=f"r{i}", account_id=acct, media_type="VIDEO", media_product_type="REELS", caption=f"car {i}",
                  timestamp=utcnow() - timedelta(hours=age_h), is_story=False, features={})
        db.add(m)
        db.flush()
        for metric, v in (("views", views), ("reels_skip_rate", skip), ("ig_reels_avg_watch_time", watch), ("shares", shares),
                          ("saved", views * 0.01), ("likes", views * 0.05), ("comments", views * 0.002)):
            for age in (24, 48, 72):
                db.add(MetricSnapshot(media_id=m.id, metric=metric, value=v * (age / 72 if metric in ("views",) else 1),
                                      available=True, age_hours=age, captured_at=m.timestamp + timedelta(hours=age)))
        return m
    for i in range(8):
        reel(i, 10000, 50, 6000, 100, age_h=200)
    weak = reel(90, 2000, 75, 3000, 5, age_h=80)
    win = reel(91, 40000, 35, 9000, 900, age_h=80)
    db.commit()
    r = {x["id"]: x for x in doctor.review_all(db)["items"]}
    assert r[weak.id]["verdict"] == "under"
    assert {"weak_hook", "low_watch", "low_shares"} <= {x["code"] for x in r[weak.id]["reasons"]}
    assert r[win.id]["verdict"] == "winner" and any(a["code"] == "part2" for a in r[win.id]["actions"])
    out = doctor.act(db)
    db.commit()
    assert out["ideas_added"] == 1 and db.query(Idea).filter_by(related_media_id=win.id).count() == 1
    assert db.query(Notification).filter_by(kind="video_doctor").count() == 2
    doctor.act(db)  # second run: no duplicate idea
    db.commit()
    assert db.query(Idea).filter_by(related_media_id=win.id).count() == 1


def test_part_detection_for_series():
    from akgs.intel.doctor import _part
    assert _part("M5 F90 fly by part 2 🔥 #bmw") == ("m5 f90 fly by", 2)
    assert _part("درفت الجزء الثاني ما شاء الله")[1] == 2
    assert _part("too close") is None


def _queued(db, n, age_h, action="reply", prefix="c"):
    from datetime import timedelta
    from akgs.models import CommentAction, utcnow
    out = []
    for i in range(n):
        c = Comment(ig_comment_id=f"{prefix}{i}", text="nice", origin="live", timestamp=utcnow() - timedelta(hours=age_h))
        db.add(c)
        db.flush()
        a = CommentAction(comment_id=c.id, action=action, idempotency_key=f"{prefix}{i}:{action}", payload={"text": "🔥"},
                          not_before=utcnow() - timedelta(minutes=1))
        db.add(a)
        out.append(a)
    db.flush()
    return out


def test_new_comments_go_before_a_big_old_backlog(db):
    """Live 2026-12-03: 759 old replies waiting; new comments sat behind them and likes starved."""
    from akgs.comments import engine
    from akgs.models import utcnow
    settings.set_(db, "comments.max_ai_replies_per_hour", 40)
    old = _queued(db, 60, 30, prefix="old")
    new = _queued(db, 3, 1, prefix="new")
    likes = _queued(db, 5, 1, action="like", prefix="nl")
    picked = engine.pick_due(db, utcnow(), limit=25)
    ids = [a.id for a in picked]
    assert set(ids[:3]) == {a.id for a in new}                             # new replies first
    assert set(a.id for a in likes) <= set(ids)                            # likes are not starved by deferred replies
    n_old = len([a for a in picked if a in old])
    assert n_old <= 40 - 3 - int(40 * 0.3)                                 # 30% of the hour kept for new comments


def test_owner_can_cancel_the_old_backlog_and_queue_shows_new_vs_old(db):
    from akgs.comments import engine
    _queued(db, 10, 30, prefix="o")
    _queued(db, 2, 1, prefix="n")
    _queued(db, 4, 30, action="like", prefix="ol")
    q = engine.queue_summary(db)
    assert q["reply"] == {"new": 2, "old": 10} and q["like"]["old"] == 4
    assert engine.cancel_old(db, 24)["cancelled"] == 10
    q = engine.queue_summary(db)
    assert q["reply"] == {"new": 2, "old": 0} and q["like"]["old"] == 4   # likes kept


def test_old_default_reply_caps_are_raised_but_owner_values_kept(db):
    from akgs.models import Setting
    db.add(Setting(key="comments.max_ai_replies_per_day", value=200))
    db.add(Setting(key="comments.max_ai_replies_per_hour", value=25))
    db.commit()
    settings.repair(db)
    assert db.get(Setting, "comments.max_ai_replies_per_day").value == 600
    assert db.get(Setting, "comments.max_ai_replies_per_hour").value == 25


def test_replies_never_start_by_tagging_someone():
    from akgs.comments.reply import strip_noise
    assert strip_noise("@mr.diversvalley As always 💪🏻") == "As always 💪🏻"
    assert strip_noise("@a, @b ما شاء الله") == "ما شاء الله"
    assert strip_noise("Thanks @friend for the tag") == "Thanks @friend for the tag"


def test_a_compliment_left_for_the_owner_is_redrafted(db, connected, fake_ai):
    """Live: 'Camera got wider with every upshift' was left as 'needs an unverified fact' - it is a compliment."""
    from akgs.comments import reply
    from akgs.models import Media
    from akgs.ig.account import active_account
    m = Media(ig_media_id="m-brief", account_id=active_account(db).id, media_type="VIDEO", media_product_type="REELS", caption="Too close", is_story=False)
    db.add(m)
    db.flush()
    c = Comment(ig_comment_id="cc1", media_id=m.id, text="Camera got wider with every upshift", origin="live")
    db.add(c)
    db.commit()
    reply.draft(db, c, {"intent": "camera_question", "language": "en"})
    drafts = [x for x in fake_ai.calls if "draft short public replies" in x["system"]]
    assert len(drafts) == 2 and "not a question" in drafts[1]["user"]
    assert "video_brief" in drafts[0]["user"] and "other_comments_on_this_post" in drafts[0]["user"]


def test_post_brief_is_built_once_and_reused(db, connected, fake_ai):
    from akgs.comments import postbrief
    from akgs.models import Media
    from akgs.ig.account import active_account
    m = Media(ig_media_id="m-b2", account_id=active_account(db).id, media_type="VIDEO", media_product_type="REELS", caption="Holy abs", is_story=False)
    db.add(m)
    db.commit()
    b1 = postbrief.get(db, m)
    n = len(fake_ai.calls)
    b2 = postbrief.get(db, db.get(Media, m.id))
    assert b1 is not None and b2 == b1 and len(fake_ai.calls) == n      # no second AI call
    assert not any(k.startswith("_") for k in postbrief.for_prompt(b1))


def test_the_comment_sweep_does_not_postpone_metrics(db, connected, meta):
    """Live 2026-12-04: every metrics sweep measured 0 posts, because the per-minute comment sweep kept moving
    each post's metrics check into the future."""
    from akgs.ig import sync
    from akgs.models import Media, utcnow
    meta.add_media(1, age_h=5)
    sync.incremental_sync(db)
    db.commit()
    m = db.query(Media).one()
    due = utcnow()
    m.next_metrics_at = due
    m.next_comments_at = None
    db.commit()
    sync.comments_sweep(db)
    db.commit()
    assert db.get(Media, m.id).next_metrics_at == due          # comment sweep left the metrics timer alone
    assert sync.metrics_sweep(db)["media_measured"] == 1


def test_a_post_waiting_to_be_measured_stays_due_after_a_comment_check(db, connected, meta):
    """2.0.20 live: the start-up 're-measure everything' (next_metrics_at = None) was overwritten by the comment
    sweep for busy posts, so the newest Reels were still not measured."""
    from akgs.ig import sync
    from akgs.models import Media
    meta.add_media(1, age_h=20)
    sync.incremental_sync(db)
    db.commit()
    m = db.query(Media).one()
    m.next_metrics_at = None
    m.next_comments_at = None
    db.commit()
    sync.comments_sweep(db)
    db.commit()
    assert db.get(Media, m.id).next_metrics_at is None


def test_old_comments_use_the_cheap_model(db, monkeypatch):
    from akgs import settings as _st
    _st.set_(db, "ai.free_only", False)              # the paid mode, only when the owner switches it on
    from datetime import timedelta
    from akgs.ai import router
    from akgs.comments import reply
    from akgs.models import utcnow
    _anthropic_route(db)
    monkeypatch.setattr(router.secret_store, "has", lambda db, name: True)
    q_new = Comment(text="what km/h was this?", media_id=None, timestamp=utcnow() - timedelta(hours=5))
    q_old = Comment(text="what km/h was this?", media_id=None, timestamp=utcnow() - timedelta(days=40))
    assert reply._smart_model(db, q_new, {"intent": "automotive_question"}) == "claude-sonnet-5-5"
    assert reply._smart_model(db, q_old, {"intent": "automotive_question"}) is None


def test_budget_waits_are_not_listed_as_needing_the_owner(db):
    from akgs.models import Setting
    old = db.get(Setting, "migrations.budget_skips_2022")
    if old is not None:
        db.delete(old)
        db.commit()
    c = Comment(ig_comment_id="bw1", text="nice", origin="live", process_state="done", needs_owner=True,
                decision_reason="x; drafting chose like-only (AI unavailable or over budget - needs your reply)")
    db.add(c)
    db.commit()
    settings.repair(db)
    db.commit()
    db.expire_all()
    assert db.get(Comment, c.id).needs_owner is False
    assert db.get(Setting, "migrations.budget_skips_2022").value is True


def test_anthropic_schema_is_made_strict():
    from akgs.ai.providers import _strict_schema
    from akgs.comments.postbrief import SCHEMA
    out = _strict_schema({"type": "object", "properties": {"a": {"type": "array", "items": {"type": "object", "properties": {}}}}})
    assert out["additionalProperties"] is False and out["properties"]["a"]["items"]["additionalProperties"] is False
    assert SCHEMA["additionalProperties"] is False


def test_graph_error_shows_real_reason():
    from akgs.ig.graph import classify_error
    assert "bad video" in str(classify_error(400, {"debug_info": {"type": "ProcessingFailedError", "message": "bad video"}}))
    assert "HTTP 400" in str(classify_error(400, {"raw": "oops"}))
    assert "Invalid" in str(classify_error(400, {"error": {"message": "Invalid parameter", "code": 100}}))


def test_blocked_trial_item_returns_to_owner(db):
    from akgs import company
    from akgs.models import LocalAsset, Production, PublishItem, WatchedFolder
    f = WatchedFolder(path="/tmp/studio_x", is_publish_folder=True)
    db.add(f); db.flush()
    a = LocalAsset(folder_id=f.id, path="/tmp/studio_x/x.mp4", filename="x.mp4", kind="video", ext=".mp4",
                   size=1, mtime=0, status="stable")
    db.add(a); db.flush()
    it = PublishItem(asset_id=a.id, caption="c", mode="approved_queue", approved_by_owner=True, trial=True,
                     status="pending", error="Switch 'publishing.trial_reels_allowed' is off")
    db.add(it); db.flush()
    p = Production(asset_id=a.id, stage="approved", publish_item_id=it.id)
    db.add(p); db.flush()
    company.sync_published(db)
    assert p.stage == "ready" and "Trial Reel" in p.error and it.status == "failed"


def test_delivery_makes_instagram_ready_copy(tmp_path):
    from akgs.media import delivery
    from akgs.media.probe import ffprobe, summarize_probe
    from .conftest import make_video
    big = make_video(tmp_path / "wide.mp4", seconds=2, size="2160x3840")
    ok = make_video(tmp_path / "ok.mp4", seconds=2, size="1080x1920")
    assert delivery.check(summarize_probe(ffprobe(big)))
    p, why = delivery.ensure_api_ready(ok, tmp_path / "out", "ok")
    assert p == ok and why is None  # a file that fits is uploaded untouched
    seen = []
    p, why = delivery.ensure_api_ready(big, tmp_path / "out", "wide", lambda pct, s: seen.append(pct))
    out = summarize_probe(ffprobe(p))
    assert why and out["width"] == 1080 and out["height"] == 1920 and out["vcodec"] == "h264"
    assert not delivery.check(out)


def test_quicktime_container_is_rewrapped_as_mp4(tmp_path):
    import subprocess
    from akgs.media import delivery
    from akgs.media.probe import ffmpeg_bin, ffprobe
    src = tmp_path / "clip.MP4"
    subprocess.run([ffmpeg_bin(), "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=320x240:d=1:r=30",
                    "-f", "lavfi", "-i", "sine=d=1", "-c:v", "libx264", "-c:a", "aac", "-f", "mov", str(src)], check=True)
    assert delivery._is_quicktime(src)
    out, note = delivery.ensure_api_ready(src, tmp_path / "o", "x")
    assert out != src and "QuickTime" in (note or "")
    assert ffprobe(out)["format"]["tags"]["major_brand"].strip() == "mp42"


def test_trial_reel_is_refused_before_anything_is_sent(db, cfg, tmp_path):
    """Live finding: Instagram posted a Trial-flagged resumable upload as a normal public Reel. It must never be sent."""
    from akgs import settings
    from akgs.ig import publish
    from akgs.models import LocalAsset, PublishItem, WatchedFolder
    settings.set_(db, "publishing.mode", "approved_queue")
    settings.set_(db, "publishing.trial_reels_allowed", True)
    settings.set_(db, "autopilot.enabled", True)
    from .conftest import make_video
    v = make_video(tmp_path / "pub" / "y.mp4", seconds=2)
    f = WatchedFolder(path=str(tmp_path / "pub"), is_publish_folder=False)
    db.add(f); db.flush()
    a = LocalAsset(folder_id=f.id, path=str(v), filename="y.mp4", kind="video", ext=".mp4", size=v.stat().st_size, mtime=0,
                   status="analyzed", scores={}, tags={})
    db.add(a); db.flush()
    it = PublishItem(asset_id=a.id, caption="c", mode="approved_queue", approved_by_owner=True, trial=True)
    db.add(it); db.commit()
    calls = []
    class Boom:
        def __getattr__(self, n):
            calls.append(n); raise AssertionError("must not call Instagram")
    r = publish.publish_item(db, it, client=Boom(), agent_actions={"publish_approved", "publish_trial_reel"}, sleep=lambda s: None)
    assert "blocked" in r and it.status == "failed" and "Trial Reel not sent" in it.error and not calls


def test_no_ai_fallback_never_writes_words(db, cfg):
    """Live 18 Dec 2026: the AI was out of credit and an old, context-bound reply was posted under a compliment."""
    from akgs.comments import reply
    from akgs.models import Comment, VoiceExample
    db.add(VoiceExample(comment_text="the second best sound to my heart", language="en", intent="compliment",
                        reply_text="why your account is private but your profile picture is there?... same thing.",
                        source="human_reply"))
    db.add(VoiceExample(comment_text="Amazing shot bro", language="en", intent="compliment", reply_text="Appreciate it bro",
                        source="owner_seed"))
    c = Comment(ig_comment_id="x1", text="please continue posting these, the second best sound to my heart", username="u")
    db.add(c); db.commit()
    for intent in ("compliment", "booking_inquiry", "location_question"):
        d = reply.fallback(db, c, {"intent": intent, "language": "en", "confidence": 0.9}, {"location": "BIC"})
        assert d["reply"] == "" and d["should_reply"] is False


def test_emoji_first_and_like_sweep(db, connected):
    """19 Dec 2026: light comments get an emoji (no AI); questions do not; recent unliked comments, the owner's own
    included, are liked by the sweep; spam and negative ones are not."""
    from datetime import timedelta
    from akgs.comments import engine, reply
    from akgs.models import CommentAction, utcnow
    light = Comment(ig_comment_id="e1", text="ما شاء الله جميل", username="a", timestamp=utcnow(), id=7)
    q = Comment(ig_comment_id="e2", text="شنو الكاميرا؟", username="b", timestamp=utcnow())
    u = {"intent": "compliment", "sentiment": "positive", "risk": "low"}
    d = reply.emoji_first_reply(db, light, u)
    assert d and d["should_reply"] and d["generator"] == "deterministic:emoji_first" and not d["reply"].isascii()
    assert reply.emoji_first_reply(db, q, {"intent": "camera_question", "sentiment": "neutral", "risk": "low"}) is None
    assert reply.emoji_first_reply(db, q, u) is None  # a question mark always goes to the real reply path
    settings.set_(db, "comments.emoji_first", False)
    assert reply.emoji_first_reply(db, light, u) is None

    now = utcnow()
    rows = [Comment(ig_comment_id="s1", text="nice", timestamp=now - timedelta(hours=5), like_status="none"),
            Comment(ig_comment_id="s2", text="my own reply", from_owner=True, timestamp=now - timedelta(hours=3), like_status="none"),
            Comment(ig_comment_id="s3", text="old", timestamp=now - timedelta(days=9), like_status="none"),
            Comment(ig_comment_id="s4", text="buy followers", timestamp=now, like_status="none", decision="flag_spam"),
            Comment(ig_comment_id="s5", text="trash", timestamp=now, like_status="none", sentiment="negative"),
            Comment(ig_comment_id="s6", text="done", timestamp=now, like_status="liked")]
    db.add_all(rows)
    db.commit()
    for k, v in {"autopilot.enabled": True, "comments.autonomous": True, "comments.auto_like": True}.items():
        settings.set_(db, k, v)
    db.commit()
    n = engine.like_sweep(db, force=True)
    liked = {a.idempotency_key for a in db.query(CommentAction).filter(CommentAction.action == "like")}
    assert n == 3 and liked == {"like:s1", "like:s2", "like:s3"}, (n, liked)  # all posts, old ones too
    assert engine.like_sweep(db) == 0  # throttled: at most every 10 minutes


def test_like_scan_button(db, connected):
    """Owner button: scan a period (or all posts) and like every comment without a like; spam/negative skipped."""
    from datetime import timedelta
    from akgs.comments import engine
    from akgs.models import CommentAction, utcnow
    for k, v in {"autopilot.enabled": True, "comments.autonomous": True, "comments.auto_like": True}.items():
        settings.set_(db, k, v)
    now = utcnow()
    db.add_all([Comment(ig_comment_id="k1", text="a", timestamp=now - timedelta(hours=5)),
                Comment(ig_comment_id="k2", text="b", from_owner=True, timestamp=now - timedelta(days=10)),
                Comment(ig_comment_id="k3", text="c", timestamp=now - timedelta(days=400)),
                Comment(ig_comment_id="k4", text="spam", timestamp=now, decision="flag_spam"),
                Comment(ig_comment_id="k5", text="done", timestamp=now, like_status="liked")])
    db.commit()
    assert engine.like_scan(db, 48, dry_run=True)["would_queue"] == 1
    assert engine.like_scan(db, 720, dry_run=True)["would_queue"] == 2
    assert engine.like_scan(db, 0, dry_run=True)["would_queue"] == 3  # all posts, no count limit
    r = engine.like_scan(db, 0)
    assert r["queued"] == 3
    assert {a.idempotency_key for a in db.query(CommentAction)} == {"like:k1", "like:k2", "like:k3"}
    assert engine.like_scan(db, 0, dry_run=True)["would_queue"] == 0


def test_comments_skipped_for_ai_get_an_emoji_without_ai(db):
    """19 Dec: 'Best Ferrari made imo' only got a like (AI out of credit) and the one-time catch-up never looked again.
    Emoji-first can answer it with no AI, once per comment."""
    from akgs import activity
    from akgs.comments import engine
    from akgs.models import utcnow
    settings.set_(db, "ai.daily_budget_usd", 2.0)
    settings.set_(db, "ai.monthly_budget_usd", 30.0)
    why = "unknown - reply in the owner's voice; drafting chose like-only (AI unavailable or over budget)"
    light = Comment(ig_comment_id="m1", text="Best Ferrari made imo", origin="live", process_state="done", intent="compliment",
                    sentiment="positive", risk="low", reply_status="none", received_at=utcnow(), decision_reason=why,
                    understanding={"catchup_at": "2026-12-18T21:48:28"})
    ask = Comment(ig_comment_id="m2", text="Is it the exhaust nos?", origin="live", process_state="done", intent="automotive_question",
                  sentiment="neutral", risk="low", reply_status="none", received_at=utcnow(), decision_reason=why)
    db.add_all([light, ask])
    activity.log(db, "comment_understanding", "AI call failed (comment_reply)", "warn",
                 error="anthropic API error 400: Your credit balance is too low to access the Anthropic API.")
    db.commit()
    assert engine.retry_ai_skips(db) == 1  # only the light comment; the question still waits for the AI
    assert light.process_state == "new" and ask.process_state == "done"
    light.process_state = "done"
    db.commit()
    assert engine.retry_ai_skips(db) == 0  # tried once, never in a loop


def test_comment_progress_counters(db):
    """Live dashboard data: queued/done counts, speed and a time-left estimate, read from CommentAction rows."""
    from datetime import timedelta
    from akgs.api.routes_community import comment_progress
    from akgs.models import CommentAction, utcnow
    now = utcnow()
    c = Comment(ig_comment_id="p1", text="x", timestamp=now)
    db.add(c); db.flush()
    for i in range(3):
        db.add(CommentAction(comment_id=c.id, action="like", status="done", executed_at=now - timedelta(minutes=2 + i), idempotency_key=f"d{i}"))
    for i in range(12):
        db.add(CommentAction(comment_id=c.id, action="like", status="queued", idempotency_key=f"q{i}"))
    db.commit()
    out = comment_progress(db)
    assert out["like"]["queued"] == 12 and out["like"]["done_total"] == 3
    assert out["like"]["done_10m"] == 3 and out["like"]["rate_per_hour"] == 18
    assert out["like"]["eta_hours"] == round(12 / 18, 1)
    assert out["reply"]["queued"] == 0 and out["reply"]["eta_hours"] is None


def test_live_dashboard_page_is_served(client):
    """The live page and its script come from the backend (no installer); both need the owner's session."""
    from tests.conftest import login
    assert client.get("/api/comments/live-page").status_code in (401, 403)
    login(client)
    page = client.get("/api/comments/live-page")
    assert page.status_code == 200 and "/api/comments/live.js" in page.text and "<script>" not in page.text
    js = client.get("/api/comments/live.js")
    assert js.status_code == 200 and "javascript" in js.headers["content-type"] and "/api/comments/progress" in js.text
    assert client.get("/api/comments/progress").status_code == 200


def test_owner_queued_likes_obey_limits_and_block_pause(db):
    """2026-12-19: Instagram refused thousands of likes because Like scan / Catch up likes skipped the hourly cap and the breaker."""
    from datetime import timedelta
    from akgs.comments import engine
    from akgs.models import CommentAction, utcnow
    now = utcnow()
    settings.set_(db, "comments.max_likes_per_hour", 3)
    settings.set_(db, "comments.max_likes_per_day", 5)
    c = Comment(ig_comment_id="L0", text="x", timestamp=now - timedelta(days=30))
    db.add(c); db.flush()
    for i in range(10):
        db.add(CommentAction(comment_id=c.id, action="like", status="queued", initiated_by="owner", idempotency_key=f"o{i}"))
    db.commit()
    assert len(engine.pick_due(db, now + timedelta(seconds=30))) == 3            # the hourly cap applies to owner-queued likes too
    for i in range(3):
        db.add(CommentAction(comment_id=c.id, action="like", status="done", executed_at=now - timedelta(hours=3), idempotency_key=f"d{i}"))
    db.commit()
    assert engine._left(db, "like", now) == 2             # 5 per day - 3 done today
    db.add_all([CommentAction(comment_id=c.id, action="like", status="failed", executed_at=now - timedelta(minutes=i),
                              error="graph: The action attempted has been deemed abusive or is otherwise disallowed",
                              idempotency_key=f"f{i}") for i in range(5)])
    db.commit()
    engine._trip_breaker_if_needed(db, "like")
    assert engine.breaker_open(db, "like")
    from datetime import datetime
    until = datetime.fromisoformat(settings.get(db, "breaker.like"))
    assert until > utcnow() + timedelta(hours=5)          # an action block pauses for hours, not one hour
