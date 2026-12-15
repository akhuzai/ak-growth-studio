"""2.0.27 studio ("company"): raw video -> analysis -> best cut at source quality -> captions -> collabs ->
owner approval -> upload of exactly the chosen file (MOCKED Meta API)."""
import json
import subprocess

import pytest

from akgs import company, settings
from akgs.media import service as media
from akgs.models import EditPreview, Fact, LocalAsset, Production, PublishItem, WatchedFolder

from .conftest import make_video


def _asset(db, tmp_path, seconds=14):
    folder = tmp_path / "studio"
    v = make_video(folder / "raw.mp4", seconds=seconds, size="1080x1920")
    f = WatchedFolder(path=str(folder), is_publish_folder=True)
    db.add(f)
    db.flush()
    a = LocalAsset(folder_id=f.id, path=str(v), filename="raw.mp4", kind="video", ext=".mp4", size=v.stat().st_size,
                   mtime=0, status="stable")
    db.add(a)
    db.flush()
    media.analyze_asset(db, a)
    db.flush()
    return a


def _probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,r_frame_rate", "-of", "json", path], capture_output=True, text=True).stdout
    return json.loads(out)["streams"][0]


def test_studio_takes_a_raw_video_to_one_approval_card(db, cfg, tmp_path, fake_ai):
    a = _asset(db, tmp_path)
    db.add(Fact(key="owner_of_car", value="@fast_owner", verified=True, scope="asset", asset_id=a.id))
    settings.set_(db, "captions.camera_handle", "@insta360")
    db.flush()
    p = company.create(db, a)
    for _ in range(6):
        company.advance(db, p)
        if p.stage == "ready":
            break
    assert p.stage == "ready", p.steps
    assert p.options and any(o["preview_id"] is None for o in p.options), "the untouched original is always an option"
    assert p.captions
    assert [c["username"] for c in p.collaborators] == ["fast_owner"]
    assert any(t["username"] == "insta360" for t in p.user_tags)
    # every rendered cut keeps the source resolution and frame rate (no downscaling)
    src = _probe(a.path)
    for ep in db.query(EditPreview).filter_by(asset_id=a.id, status="done"):
        out = _probe(ep.output_path)
        assert (out["width"], out["height"]) == (src["width"], src["height"])
        assert out["r_frame_rate"] == src["r_frame_rate"]


def test_nothing_uploads_without_approval_and_the_chosen_file_is_uploaded(db, cfg, connected, meta, tmp_path, fake_ai):
    from akgs.ig import publish
    a = _asset(db, tmp_path)
    p = company.create(db, a)
    for _ in range(6):
        company.advance(db, p)
    assert p.stage == "ready"
    assert db.query(PublishItem).count() == 0  # ready means waiting for you - nothing queued for upload
    cut = next((o["preview_id"] for o in p.options if o["preview_id"]), None)
    with pytest.raises(ValueError):
        company.approve(db, p, preview_id=cut, caption="  ", collaborators=[], user_tags=[], scheduled_for=None)
    item = company.approve(db, p, preview_id=cut, caption="Late laps\n#jdm", collaborators=["@a", "b", "c", "d"],
                           user_tags=["insta360"], scheduled_for=None)
    assert item.approved_by_owner and item.collaborators == ["a", "b", "c"]  # Instagram allows 3
    settings.set_(db, "publishing.mode", "approved_queue")
    settings.set_(db, "autopilot.enabled", True)
    db.commit()
    res = publish.publish_item(db, item, agent_actions={"publish_approved"}, sleep=lambda s: None)
    assert res.get("published")
    create = next(r for r in meta.requests if r[1].endswith("/media") and r[0] == "POST")
    assert json.loads(create[2]["collaborators"]) == ["a", "b", "c"]
    assert any("rupload" in r[1] for r in meta.requests)
    company.sync_published(db)
    assert p.stage == "published"


def test_cuts_are_lossless_and_caption_ends_with_the_owner_block(db, cfg, tmp_path, fake_ai):
    a = _asset(db, tmp_path)
    p = company.create(db, a)
    for _ in range(6):
        company.advance(db, p)
    done = db.query(EditPreview).filter_by(asset_id=a.id, status="done").all()
    assert done and all("-qp 0" in ep.ffmpeg_cmd for ep in done), "cuts keep exactly the source pixels"
    footer = "Camera: @insta360 #insta360x6\n\nMount: @theghostmount\n\n#risingtalents #Bahrain"
    for c in p.captions:
        assert footer.split("\n")[0] in c["text"] and c["text"].count("@insta360") == 1
    out = company.with_footer(db, "Sound on 🔥\n.\nCamera: @Insta360 #insta360\n#porsche #gt3rs #bahrain")
    assert out.startswith("Sound on 🔥") and out.endswith("#risingtalents #Bahrain #porsche #gt3rs")
