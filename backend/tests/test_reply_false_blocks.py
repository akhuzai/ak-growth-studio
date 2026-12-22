"""False blocks found on 2026-12-22: real questions got only a like although the caption had the answer."""
from akgs.comments import quality
from akgs.models import Comment, IGAccount, Media, utcnow

EN = {"language": "en", "intent": "mount_question"}


def _c(db, caption, text="How was the camera mounted to the car?"):
    acc = db.query(IGAccount).first()
    if acc is None:
        acc = IGAccount(ig_user_id="1", username="akhuzai", login_type="facebook", token_secret_name="t")
        db.add(acc)
        db.flush()
    m = Media(account_id=acc.id, ig_media_id=f"m{abs(hash(caption))}", media_type="VIDEO", caption=caption, timestamp=utcnow())
    db.add(m)
    db.flush()
    c = Comment(ig_comment_id=f"c{m.id}", media_id=m.id, text=text, username="x", timestamp=utcnow())
    db.add(c)
    db.flush()
    return c


def test_a_credited_handle_grounds_the_gear_name(db):
    c = _c(db, "One lap\nCamera: @insta360\nMount: @theghostmount")
    assert quality.check(db, c, "It's the Ghost Mount, tagged in the caption 🎥", EN).ok
    assert quality.check(db, c, "Insta 360 on the Ghost Mount bro", EN).ok
    assert not quality.check(db, c, "Insta360 X6 bro", EN).ok               # the model is still not known
    assert not quality.check(db, _c(db, "too close"), "It's the Ghost Mount", EN).ok


def test_idioms_are_not_race_results_and_a_flag_is_one_emoji(db):
    c = _c(db, "too close", "clean night lap")
    for ok in ("a clean night lap won't wait 😂", "that one lost me bro 😂", "Bahrain 🇧🇭🔥", "lambo things 😮‍💨🔥"):
        assert quality.check(db, c, ok, EN).ok, ok
    for bad in ("he won the race", "he lost the race", "great 🔥🔥🔥 lap"):
        assert not quality.check(db, c, bad, EN).ok, bad
