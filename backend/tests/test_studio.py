"""2.0.27 studio ("company"): raw video -> analysis -> best cut at source quality -> captions -> collabs ->
owner approval -> upload of exactly the chosen file (MOCKED Meta API)."""
import json
import subprocess
from pathlib import Path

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


# =========================================================================== video editor (akgs/studio): moments,
# viral-potential estimate, recuts from several Reels, QC, publishing off by default. Tiny clips; network MOCKED.
def _clip(path, kind="launch", seconds=9, at=2.5):
    """loud burst + motion from `at` s (launch), a static quiet clip, or a short orange burst (flames)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    s, d = "160x284", seconds
    if kind == "launch":
        v = (f"color=c=gray:s={s}:r=15:d={d}[bg];testsrc2=s={s}:r=15:d={d}[fg];"
             f"[bg][fg]overlay=enable='gte(t,{at})'")
        a = f"aevalsrc='if(gte(t,{at}),0.6,0.01)*sin(2*PI*90*t)':s=44100:d={d}"
    elif kind == "flames":
        v = (f"color=c=0x101018:s={s}:r=15:d={d}[bg];color=c=0xff9010:s=80x80:r=15:d={d}[fl];"
             f"[bg][fl]overlay=40:150:enable='between(t,{at},{at + 0.5})'")
        a = f"aevalsrc='if(between(t,{at},{at + 0.6}),0.7,0.02)*sin(2*PI*70*t)':s=44100:d={d}"
    else:
        v = f"color=c=gray:s={s}:r=15:d={d}"
        a = f"aevalsrc='0.004*sin(2*PI*90*t)':s=44100:d={d}"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", v, "-f", "lavfi", "-i", a, "-c:v", "libx264",
                    "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)], check=True)
    return path


def _reel(db, path, ig, caption):
    from akgs.models import IGAccount, Media, utcnow
    acct = db.query(IGAccount).first() or IGAccount(ig_user_id="u-s", username="akhuzai", login_type="facebook",
                                                    token_secret_name="t")
    db.add(acct)
    db.flush()
    m = Media(ig_media_id=ig, account_id=acct.id, media_type="VIDEO", media_product_type="REELS", caption=caption,
              timestamp=utcnow(), permalink=f"https://www.instagram.com/reel/{ig}/", shortcode=ig,
              local_cache_path=str(path), audio_type="ORIGINAL_SOUND")
    db.add(m)
    db.flush()
    return m


def test_loud_burst_with_motion_is_a_launch_and_a_static_quiet_clip_scores_low(tmp_path):
    from akgs.studio import moments, score
    loud = moments.analyze_file(_clip(tmp_path / "l.mp4"), width=160)
    quiet = moments.analyze_file(_clip(tmp_path / "q.mp4", "quiet"), width=160)
    fl = moments.analyze_file(_clip(tmp_path / "f.mp4", "flames", seconds=6, at=3), width=160)
    kinds = [m["kind"] for m in loud["moments"]]
    assert "launch" in kinds or "rev" in kinds
    top = next(m for m in loud["moments"] if m["kind"] in ("launch", "rev"))
    assert 1.5 <= top["peak"] <= 3.5
    assert [m["kind"] for m in quiet["moments"]] in ([], ["calm"])
    assert any(m["kind"] == "possible_flames" for m in fl["moments"])
    w = score.DEFAULT_WEIGHTS
    sl = score.combine(score.video_components(loud, car=None, ctx=None), w)
    sq = score.combine(score.video_components(quiet, car=None, ctx=None), w)
    assert sq < 30 and sl > sq + 15
    assert score.moment_score(top, car=None, ctx=None, w=w)["components"]["rarity"] is None  # unknown car: N/A


def test_moments_are_cached_until_the_file_changes(db, cfg, tmp_path):
    import os
    from akgs.studio import moments, service
    p = _clip(tmp_path / "r.mp4", seconds=6)
    m = _reel(db, p, "S1", "Launch 🚀 #GTR35")
    r = service.analyze_batch(db, 3, width=160)
    assert r["analysed"] == 1 and m.features["moments"]["version"] == moments.VERSION
    assert service.analyze_batch(db, 3, width=160)["analysed"] == 0          # cached: never re-analysed
    _e, again = moments.for_media(db, m, path=p, width=160)
    assert again is False
    os.utime(p, (1, 1))                                                    # the file changed -> analysed once more
    assert moments.for_media(db, m, path=p, width=160)[1] is True


def test_recut_from_several_reels_label_texts_qc_and_near_duplicate_rule(db, cfg, tmp_path):
    from akgs.models import Fact
    from akgs.studio import qc, recut, service
    caps = ["GTR35 laying down 4.335s @someone\n#GTR35 #DragRace #Bahrain", "Rocket launching 🚀🔥\n#revuelto",
            "ما شاء الله 🔥\n#insta360x6 #risingtalents"]
    ms = [_reel(db, _clip(tmp_path / f"c{i}.mp4", at=2.0 + i * 0.3), f"R{i}", c) for i, c in enumerate(caps)]
    db.add(Fact(key="car", value="Ferrari 488 Pista", scope="media", media_id=ms[2].id, verified=True))
    service.analyze_batch(db, 5, width=160)
    side = recut.make(db, "launches", width=108, height=192)
    assert "id" in side, side
    assert 15 <= side["duration"] <= 45 and len({s["key"] for s in side["sources"]}) == 3
    labels = {s["media_id"]: s["label"] for s in side["sources"]}
    assert labels[ms[2].id] == "Ferrari 488 Pista" and labels[ms[0].id] == "GTR35"
    assert "@" not in side["title"] + side["description"] and side["description"].rstrip().endswith("#Shorts")
    assert side["qc"]["passed"], side["qc"]["reasons"]
    assert side["status"] == "ready" and Path(side["file"]).is_file()
    assert recut.make(db, "launches", width=108, height=192).get("existing")     # same selection = same recut
    # near-duplicate rule: one Reel can never be a recut, and 85 % of one source fails QC
    one = [c for c in recut.library(db) if c["media_id"] == ms[0].id]
    assert "skipped" in recut.plan(one, "launches")
    assert not qc.diversity_ok([{"key": "a", "in": 0, "out": 17}, {"key": "b", "in": 0, "out": 3}])
    assert qc.diversity_ok([{"key": "a", "in": 0, "out": 10}, {"key": "b", "in": 0, "out": 8}])


def test_qc_failures_keep_a_draft_with_reasons(tmp_path):
    from akgs.studio import qc
    short = _clip(tmp_path / "s.mp4", seconds=6)
    side = {"title": "Best launches @brand", "description": "x #a #b #c #d",
            "sources": [{"key": "media:1", "in": 0, "out": 6, "label": "Bugatti Chiron"}]}
    r = qc.check(short, side, width=108, height=192, known_cars={"media:1": None})
    names = {c["name"] for c in r["checks"] if not c["ok"]}
    assert not r["passed"]
    assert {"resolution", "duration", "labels", "source_diversity", "title", "hashtags"} <= names


def _yt(db):
    import json as _j
    import time as _t
    from akgs.crosspost import core as xp
    from akgs.crosspost import youtube
    from akgs.security.core import secret_store
    secret_store.put(db, youtube.S_ID, "123-abc.apps.googleusercontent.com")
    secret_store.put(db, youtube.S_SECRET, "GOCSPX-secretsecret")
    secret_store.put(db, youtube.S_REFRESH, "1//refresh")
    secret_store.put(db, youtube.S_ACCESS, _j.dumps({"token": "ya29.t", "exp": _t.time() + 3000}))
    settings.set_(db, xp.K_YT_CHANNEL, {"id": "UC1", "title": "AKHUZAI", "uploads": "UU1"})


def _ready_recut(rid="0123456789abcdef", tmp=None):
    from akgs.studio import recut
    f = recut.recuts_dir() / f"{rid}.mp4"
    f.write_bytes(b"\x00" * 3000)
    return recut.save({"id": rid, "series": "launches", "file": str(f), "title": "Best launches 🚀",
                       "description": "Moments\n\n#GTR35 #Shorts", "tags": ["GTR35"], "status": "ready",
                       "qc": {"passed": True, "reasons": []}, "created_at": "2026-12-21T10:00:00", "estimate": 60})


def test_publishing_is_off_by_default(db, cfg):
    from akgs.jobs import handlers  # noqa: F401
    from akgs.jobs.core import enqueue, run_job
    from akgs.studio import recut
    assert settings.get(db, recut.K_AUTO) is False and settings.get(db, recut.K_PER_DAY) == 2
    _ready_recut()
    assert recut.auto_due(db) == []
    j = enqueue(db, "studio_publish", {"recut_id": "0123456789abcdef", "owner": False})
    db.commit()
    assert j.agent == "editor" and run_job(j.id) == "done"
    db.expire_all()
    assert db.get(type(j), j.id).result == {"skipped": "automatic recut publishing is off"}
    assert recut.load("0123456789abcdef")["status"] == "ready"


def test_publish_goes_through_policy_quietly_and_only_once(db, cfg, monkeypatch):
    from akgs.crosspost import core as xp
    monkeypatch.setattr(xp, "upload_room", lambda *a, **k: True)
    import httpx
    from urllib.parse import parse_qs, urlparse
    from akgs import policy
    from akgs.agents import AGENTS
    from akgs.jobs import handlers  # noqa: F401
    from akgs.jobs.core import JobContext, enqueue, run_job
    from akgs.studio import recut
    _yt(db)
    _ready_recut()
    settings.set_(db, recut.K_AUTO, True)
    settings.set_(db, "autopilot.enabled", True)
    db.commit()
    assert recut.auto_due(db) == []                              # stitched from short pieces: never by itself
    recut.save({**recut.load("0123456789abcdef"), "series": "edit"})
    assert [s["id"] for s in recut.auto_due(db)] == ["0123456789abcdef"]
    seen = []

    def net(req):
        seen.append(req)
        if req.method == "POST":
            return httpx.Response(200, headers={"location": "https://upload.example/s1"})
        return httpx.Response(200, json={"id": "SHORT1"})

    recut.TRANSPORT = httpx.MockTransport(net)
    try:
        j = enqueue(db, "studio_publish", {"recut_id": "0123456789abcdef", "owner": False})
        db.commit()
        assert run_job(j.id) == "done"
        side = recut.load("0123456789abcdef")
        assert side["status"] == "published" and side["video_id"] == "SHORT1"
        assert parse_qs(urlparse(str(seen[0].url)).query)["notifySubscribers"] == ["false"]
        n = len(seen)
        assert recut.publish(db, "0123456789abcdef")["already"] and len(seen) == n     # idempotent
    finally:
        recut.TRANSPORT = None
    # the editor may only publish, never reply/like; the analysis job cannot publish
    ctx = JobContext(1, "studio_analyze", AGENTS["editor"], {}, db)
    with pytest.raises(policy.PolicyViolation):
        ctx.require("reply_comment")


def test_studio_api_and_no_dm_paths(client):
    from pathlib import Path as _P
    from akgs.hotpatch import DM_RE
    from akgs.studio import moments
    from .conftest import login
    assert client.get("/api/studio/status").status_code == 401
    login(client)
    st = client.get("/api/studio/status").json()
    assert st["analyzed"] == 0 and st["auto_publish"] is False and "launches" in st["series"]
    assert client.get("/api/studio/moments", params={"series": "flames"}).json()["items"] == []
    assert client.post("/api/studio/settings", json={"dm": True}).status_code == 400
    assert client.post("/api/studio/settings", json={"recuts_per_day": 3}).json()["recuts_per_day"] == 3
    assert client.post("/api/studio/recuts/make", json={"series": "car"}).status_code == 400
    assert client.post("/api/studio/recuts/zz/discard").status_code == 400
    root = _P(moments.__file__).parent
    for f in list(root.glob("*.py")) + [root.parent / "api" / "routes_studio.py"]:
        assert not DM_RE.search(f.read_text()), f.name


def test_flames_are_seen_and_a_calm_shot_is_never_the_strongest(db, cfg, tmp_path):
    """22 Dec 2026: calm shots had the highest scores and long flames were ignored."""
    import subprocess
    from akgs.studio import moments, score
    f = tmp_path / "night.mp4"
    fl = "between(t,6,8.5)*lt(mod(t,0.4),0.2)"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x303030:s=180x320:r=30:d=20", "-f", "lavfi", "-i",
                    "anoisesrc=d=20:a=0.1:seed=3", "-vf", f"drawbox=0:0:iw:120:black:fill,drawbox=x='mod(t*300,180)':y=290:w=12:h=30:c=0x909090:t=fill,"
                    f"drawbox=65:170:12:30:c=0xF5B446:t=fill:enable='{fl}',drawbox=103:170:12:30:c=0xF5B446:t=fill:enable='{fl}'",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(f)], check=True)
    e = score.score_entry(db, moments.analyze_file(f), m=None, ctx=None)
    top = max(e["moments"], key=lambda m: m["estimate"]["score"])
    assert top["kind"] == "possible_flames" and 5.5 <= top["peak"] <= 9, [(m["kind"], m["peak"], m["estimate"]["score"]) for m in e["moments"]]
    assert all(m["estimate"]["score"] <= 30 for m in e["moments"] if m["kind"] == "calm")
