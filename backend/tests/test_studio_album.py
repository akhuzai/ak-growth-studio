"""His iCloud album: matched by sound, fetched one at a time, deleted at once. iCloud is MOCKED with the shapes it really sent (22 Dec 2026)."""
import base64
import json
import subprocess
from datetime import timedelta

import httpx
import pytest

from akgs import settings
from akgs.models import utcnow
from akgs.studio import album, daily, recut, rescue, service, trials

from .test_studio_rescue import _reel, _video

GUID = "0aBcDeFgHiJkLmNoPqRsTuVwX"


def _sound(path, src, seed):
    """The picture of src with an uneven sound of its own (a loudness curve like a real drive)."""
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-f", "lavfi", "-i",
                    f"aevalsrc='(0.03+0.5*between(t,6,9)+0.55*between(t,14,17)+0.02*random({seed}))*(1+0.6*sin(t*{1.1 + seed / 3})*sin(t*{0.37 + seed / 7}))*sin(2*PI*90*t)':s=44100:d=22",
                    "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-t", "22", str(path)], check=True)
    return path


class Cloud:
    def __init__(self, files):
        self.files, self.calls, self.down = files, [], False

    def __call__(self, r):
        u = r.url
        self.calls.append(u.host + u.path)
        if self.down:
            return httpx.Response(503)
        if u.path.endswith("/public/records/resolve"):
            assert json.loads(r.content) == {"shortGUIDs": [{"value": GUID}]}
            return httpx.Response(200, json={"results": [{"zoneID": {"zoneName": "Z"}, "anonymousPublicAccess": {
                "token": "t+/=", "databasePartition": "https://p52-ckdatabasews.icloud.com:443"}}]})
        if u.path.endswith("/shared/records/query"):
            assert u.params["publicAccessAuthToken"] == "t+/="
            rank = json.loads(r.content)["query"]["filterBy"][0]["fieldValue"]["value"]
            recs = []
            for i, (k, f) in enumerate(self.files.items()):
                if i < rank:
                    continue
                res = lambda kind: {"value": {"size": f.stat().st_size, "downloadURL": f"https://cvws-h2.icloud-content.com/B/{kind}/{k}/${{f}}?e=1"}}  # noqa: E731,B023
                recs += [{"recordType": "CPLMaster", "recordName": f"M{k}", "fields": {
                    "filenameEnc": {"value": base64.b64encode(f"{k}.mp4".encode()).decode()}, "resOriginalRes": res("big"), "resVidSmallRes": res("small"),
                    "resOriginalWidth": {"value": 2160}, "resOriginalHeight": {"value": 3840}}},
                    {"recordType": "CPLAsset", "recordName": k, "fields": {"duration": {"value": 22000}, "assetDate": {"value": 1766000000000 + i},
                                                                           "masterRef": {"value": {"recordName": f"M{k}"}}}}]
            return httpx.Response(200, json={"records": recs})
        assert u.host.endswith(".icloud-content.com") and u.path.endswith("/video.mp4")
        return httpx.Response(200, content=self.files[u.path.split("/")[3]].read_bytes())


@pytest.fixture
def cloud(db, cfg, tmp_path, monkeypatch):
    v = _video(tmp_path / "v.mp4")
    a, b = _sound(tmp_path / "a.mp4", v, 1), _sound(tmp_path / "b.mp4", v, 5)
    m = _reel(db, 1, 900_000, path=a, caption="Late night pulls 🔥 #GTR35", timestamp=utcnow() - timedelta(days=200))
    c = Cloud({"POSTED-1": a, "FRESH-2": b})
    monkeypatch.setattr(album, "TRANSPORT", httpx.MockTransport(c))
    monkeypatch.setattr(album, "MIN_FREE", 0)
    album._LIVE.update(at=0.0, guid=None, urls={})
    settings.set_(db, album.K_ALBUM, f"https://photos.icloud.com/shared/album/{GUID}")
    db.commit()
    service.analyze_batch(db, 5)
    return m, c


def _left(cfg):
    return [f.name for f in (cfg.sub("studio") / "album").glob("*") if f.suffix != ".json"]


def test_each_video_is_known_as_posted_or_new_and_nothing_stays_on_the_disk(db, cfg, cloud):
    m, _c = cloud
    r = album.look_through(db)
    assert (r["posted"], r["new"], r["left"]) == (1, 1, 0), album.load()
    it = album.load()["items"]
    assert it["POSTED-1"]["reel"] == m.id and it["POSTED-1"]["same_cut"] and it["FRESH-2"]["state"] == "new"
    assert album.for_reel(m) == "POSTED-1" and [k for k, _ in album.unseen(db, set(), [m])] == ["FRESH-2"]
    assert album.unseen(db, {"FRESH-2"}, [m]) == [] and _left(cfg) == []
    assert album.look_through(db)["measured"] == 0


def test_daily_reels_use_the_originals_and_the_new_footage(db, cfg, cloud):
    m, c = cloud
    album.look_through(db)
    c.calls.clear()
    assert daily.run(db, width=108, height=192)["made"] == 1                    # only the one nobody saw
    assert not any("/big/" in x for x in c.calls[:1])
    assert daily.run(db, media_id=m.id, width=108, height=192)["made"] == 1
    new, old = sorted(daily.sides(), key=lambda s: s["media_id"] or 0)
    assert new["album_id"] == "FRESH-2" and new["car"] is None and "{" not in new["caption"] and new["status"] == "ready", new["qc"]["reasons"]
    assert old["media_id"] == m.id and old["footage"] == new["footage"] == "icloud_original" and old["status"] == "ready"
    assert [s["role"] for s in new["sources"]] == ["opening", "whole"]
    assert sum("/big/" in x for x in c.calls) == 2 and _left(cfg) == []
    assert daily.run(db, width=108, height=192)["made"] == 0                    # neither is made twice
    vs = trials.build(db, new)
    assert vs[0]["rid"] == new["id"] and _left(cfg) == []
    assert all(recut.load(v["rid"])["album_id"] == "FRESH-2" for v in vs)
    a = daily.approve(db, new["id"], caption=new["caption"], collaborators=[], user_tags=[]) if not new.get("trial") else None
    assert a["approved_at"]


def test_icloud_down_means_the_old_way_not_a_stop(db, cfg, cloud):
    m, c = cloud
    album.look_through(db)
    c.down, album._LIVE["at"] = True, 0.0
    assert daily.run(db, width=108, height=192)["made"] == 0
    r = daily.run(db, media_id=m.id, width=108, height=192)
    assert r["made"] == 1 and daily.sides()[0]["media_id"] == m.id and daily.sides()[0]["footage"] == "instagram_copy" and _left(cfg) == []


def test_foreign_addresses_and_a_missing_link_are_refused(db, cfg):
    assert album.look_through(db) == {"skipped": "no album link"} and album.unseen(db, set(), []) == []
    for bad in ("http://p52-ckdatabasews.icloud.com", "https://icloud.com.evil.example/x", "https://127.0.0.1/x"):
        with pytest.raises(album.NoAlbum):
            album._apple(bad, ".icloud.com", ".icloud-content.com")
    assert rescue.MAX_S - rescue.HOOK_S == album.MAX_S


def test_a_new_video_starts_at_its_launch_when_that_is_the_strongest_shot():
    def entry(first, later):
        mk = lambda t, p: {"kind": "visual", "peak": t, "strength": 1.0, "estimate": {"score": p * 8}, "seen": {"see": "launch", "power": p}}  # noqa: E731
        return {"duration": 30.0, "width": 1080, "height": 1920, "has_audio": True, "cuts": [], "moments": [mk(1.0, first), mk(25.0, later)]}
    whole = daily.album_plan(entry(9, 4))["segments"]
    assert [s["role"] for s in whole] == ["whole"] and whole[0]["in"] == 0 and whole[0]["out"] > 29.9
    assert len(daily.album_plan(entry(6, 6))["segments"]) == 1                    # a later shot has to be stronger, not equal
    assert [s["role"] for s in daily.album_plan(entry(6, 8))["segments"]] == ["opening", "whole"]
    e = entry(9, 4)
    for m in e["moments"]:                                       # without the eye nothing changes
        m.pop("seen")
    assert len(daily.album_plan(e)["segments"]) == 2


def test_a_new_video_without_an_opening_in_front_is_rendered_and_passes(db, cfg, cloud, monkeypatch):
    album.look_through(db)
    db.commit()                                                  # as the job does
    keep = daily.rescue.plan
    monkeypatch.setattr(daily, "album_plan", lambda e: {**keep(e), "segments": keep(e)["segments"][1:], "loop": "from_start"})
    s = daily.make_new(db, "FRESH-2", [])
    assert s["status"] == "ready", s["qc"]["reasons"]
    assert [c["role"] for c in s["sources"]] == ["whole"] and daily.album_rank(db, "FRESH-2") >= 0 and daily.album_rank(db, "none") == 0


def test_a_file_from_the_album_keeps_its_own_size_and_an_approved_smaller_one_gets_it(db, cfg, cloud, monkeypatch):
    """24 Dec 2026: "the file I take from the cloud stays in its own resolution"."""
    from akgs.media import probe as P
    from akgs.models import LocalAsset, PublishItem
    m, c = cloud
    album.look_through(db)
    assert daily.run(db, width=108, height=192)["made"] == 1
    s = daily.sides()[0]
    s = daily.approve(db, s["id"], caption="my words", collaborators=["drag_bah"], user_tags=[])
    db.commit()
    r = daily.full_line(db)
    assert r == {"done": 1, "left": 0}, r
    n = recut.load(s["id"])
    pr = P.summarize_probe(P.ffprobe(n["file"]))
    assert (pr["width"], pr["height"]) == (n["width"], n["height"]) == (160, 284) and n["difference"]["original_file"].startswith("160x284 15 fps")
    assert n["qc"]["passed"] and {k: n[k] for k in ("caption", "goes_up_at", "approved_at", "publish_item_id", "sources", "file")} == {
        k: s[k] for k in ("caption", "goes_up_at", "approved_at", "publish_item_id", "sources", "file")}
    a = db.get(LocalAsset, db.query(PublishItem).one().asset_id)
    assert a.probe["width"] == 160 and a.size == __import__("os").path.getsize(n["file"])
    assert daily.full_line(db) is None and _left(cfg) == [] and not list(recut.recuts_dir().glob("*.full*"))
    # a new one is made in the original's size at once
    made = daily.run(db, media_id=m.id)
    assert made["made"] == 1
    x = next(q for q in daily.sides() if q["media_id"] == m.id)
    assert (x["width"], x["height"]) == (160, 284) and x["difference"]["original_file"]


def test_sizes_and_frames_follow_the_original(monkeypatch):
    def of(w, h, fps):
        monkeypatch.setattr(daily.P, "ffprobe", lambda p: {})
        monkeypatch.setattr(daily.P, "summarize_probe", lambda p: {"width": w, "height": h, "fps": fps, "bit_rate": 100_000_000})
        return daily.full_size(None)[:3]
    assert of(2160, 3840, 29.97) == (2160, 3840, 30) and of(2160, 3840, 59.94) == (2160, 3840, 60)
    assert of(3024, 4032, 30) == (2268, 4032, 30)


def test_the_upload_copy_is_as_wide_as_the_api_takes(tmp_path):
    import subprocess
    from akgs.media import delivery, probe as P
    src = tmp_path / "big.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=2160x3840:r=30:d=0.5", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(src)], check=True)
    out, why = delivery.ensure_api_ready(src, tmp_path / "o", "x", portrait=1920)
    pr = P.summarize_probe(P.ffprobe(out))
    assert (pr["width"], pr["height"]) == (1920, 3414 if pr["height"] == 3414 else 3412) and why
