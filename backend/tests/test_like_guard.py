"""Like guard (owner 2026-12-21): stop likes at the first sign of a block, and every few likes check on Instagram that
likes really land. All Instagram calls here are a fake client - no real account."""
from __future__ import annotations

from datetime import datetime, timedelta

from akgs import settings
from akgs.comments import engine
from akgs.ig.graph import GraphError
from akgs.models import Comment, CommentAction, Notification, utcnow

ABUSIVE = "The action attempted has been deemed abusive or is otherwise disallowed"


class FakeIG:
    def __init__(self, fail_on: int | None = None, counts: dict | None = None):
        self.fail_on, self.counts, self.likes, self.reads = fail_on, counts or {}, [], []

    def like_comment(self, uid, cid, style="user_likes"):
        if self.fail_on is not None and len(self.likes) == self.fail_on:
            raise GraphError(ABUSIVE, status=400, code=368)
        self.likes.append(cid)
        return {"success": True}

    def get(self, cid, **params):
        self.reads.append(cid)
        return {"id": cid, "like_count": self.counts.get(cid, self.counts.get("*", 1))}


def _queue(db, n, prefix="g"):
    out = []
    for i in range(n):
        c = Comment(ig_comment_id=f"{prefix}{i}", text="fire", username=f"u{i}", origin="live", timestamp=utcnow() - timedelta(minutes=5))
        db.add(c)
        db.flush()
        db.add(CommentAction(comment_id=c.id, action="like", idempotency_key=f"like:{prefix}{i}", not_before=utcnow() - timedelta(seconds=5)))
        out.append(c)
    db.commit()
    return out


def _run(db, fake):
    return engine.execute_due(db, {"like_comment"}, limit=25, client_factory=lambda _db: fake)


def _ready(db):
    for k, v in (("autopilot.enabled", True), ("comments.autonomous", True), ("comments.auto_like", True)):
        settings.set_(db, k, v)
    db.commit()


def test_the_first_block_stops_likes_at_once_and_keeps_the_queue(db, connected):
    _ready(db)
    _queue(db, 6)
    fake = FakeIG(fail_on=2)  # two likes work, the third is refused as abusive
    st = _run(db, fake)
    assert len(fake.likes) == 2 and st["failed"] == 1
    assert engine.likes_stopped(db)["reason"].startswith("Instagram refused a like")
    until = datetime.fromisoformat(settings.get(db, "breaker.like"))
    assert until > utcnow() + timedelta(days=7)  # stays stopped until the owner resumes
    assert db.query(CommentAction).filter_by(action="like", status="queued").count() == 3  # nothing cancelled
    assert db.query(Notification).filter(Notification.kind == "likes_stopped").count() == 1
    _run(db, FakeIG())
    assert db.query(CommentAction).filter_by(action="like", status="queued").count() == 3  # still stopped
    engine.resume_likes(db)
    db.commit()
    fake2 = FakeIG()
    _run(db, fake2)
    assert len(fake2.likes) == 3 and not engine.likes_stopped(db)


def test_every_few_likes_it_confirms_they_land(db, connected):
    _ready(db)
    settings.set_(db, "comments.like_guard_every", 4)
    _queue(db, 6)
    fake = FakeIG(counts={"*": 1})
    _run(db, fake)
    last = settings.get(db, "comments.like_guard_last")
    assert fake.reads and last["ok"] is True and "landed" in last["note"]
    assert not engine.likes_stopped(db)


def test_likes_that_do_not_land_stop_likes(db, connected):
    _ready(db)
    old = _queue(db, 1, prefix="old")[0]
    a = db.query(CommentAction).filter_by(comment_id=old.id).one()
    a.status, a.executed_at = "done", utcnow() - timedelta(days=2)  # liked two days ago: Instagram shows its like
    db.commit()
    _queue(db, 5)
    fake = FakeIG(counts={"*": 0, "old0": 3})  # new likes show 0, the old one shows 3: new likes are not landing
    _run(db, fake)
    stopped = engine.likes_stopped(db)
    assert stopped and "not landing" in stopped["reason"]
    assert len(fake.likes) <= 4  # stopped right after the first check (3 likes), not after the whole queue


def test_zero_counts_everywhere_is_not_a_false_stop(db, connected):
    """If Instagram shows 0 likes even on old liked comments, like counts prove nothing: keep going on error messages only."""
    _ready(db)
    old = _queue(db, 1, prefix="old")[0]
    a = db.query(CommentAction).filter_by(comment_id=old.id).one()
    a.status, a.executed_at = "done", utcnow() - timedelta(days=2)
    db.commit()
    _queue(db, 5)
    fake = FakeIG(counts={"*": 0})
    _run(db, fake)
    assert not engine.likes_stopped(db) and len(fake.likes) == 5
    assert "cannot confirm" in settings.get(db, "comments.like_guard_last")["note"]


def test_like_guard_api(client):
    from tests.conftest import login
    login(client)
    g = client.get("/api/comments/like-guard").json()
    assert g["enabled"] is True and g["every"] == 10 and g["stopped"] is None
    assert "like_guard" in client.get("/api/comments/progress").json()
    assert client.post("/api/comments/like-guard/resume").json()["stopped"] is None


def test_slow_likes_after_a_block_are_still_checked(db):
    """At the slowest speed (20/h) ten likes take 30 minutes: the guard must still reach its check."""
    settings.set_(db, "comments.like_guard_checked_at", (utcnow() - timedelta(minutes=50)).isoformat())
    c = Comment(ig_comment_id="slow", text="x", origin="live")
    db.add(c)
    db.flush()
    for i in range(10):
        db.add(CommentAction(comment_id=c.id, action="like", status="done", executed_at=utcnow() - timedelta(minutes=45 - 4 * i),
                             idempotency_key=f"slow{i}"))
    db.commit()
    assert engine._likes_since_check(db) == 10

