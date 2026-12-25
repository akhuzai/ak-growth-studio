"""The red number on the Live page counts only failed uploads that still need a look."""
from akgs.jobs.handlers import _open_failures
from akgs.models import LocalAsset, PublishItem, utcnow
from datetime import timedelta


def test_a_rejected_or_later_posted_video_is_no_problem(db, tmp_path):
    f = tmp_path / "a.mp4"
    f.write_bytes(b"x")
    a = LocalAsset(path=str(f), filename=f.name, kind="video", ext=".mp4", size=1, mtime=1.)
    db.add(a)
    db.flush()

    def item(status):
        db.add(PublishItem(asset_id=a.id, caption="x", mode="approved_queue", approved_by_owner=True, status=status))
        db.flush()
    since = utcnow() - timedelta(hours=6)
    item("failed")
    assert _open_failures(db, since) == 1
    item("failed")
    assert _open_failures(db, since) == 1                 # the same video twice is one problem
    item("published")
    assert _open_failures(db, since) == 0
    item("failed")
    assert _open_failures(db, since) == 1
    f.unlink()                                            # he rejected it
    assert _open_failures(db, since) == 0
