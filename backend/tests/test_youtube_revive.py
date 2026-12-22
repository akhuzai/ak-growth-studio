"""2.0.47 Content Resurrection: matching old YouTube videos to the owner's Reels (visual check), proposals,
apply (daily cap, policy, idempotent), playlists and rollback. All network MOCKED; images are synthetic."""
from __future__ import annotations

import json
import re
from datetime import datetime
from urllib.parse import parse_qs, urlparse

import cv2
import httpx
import numpy as np
import pytest

from akgs import settings
from akgs.crosspost import core as xp
from akgs.crosspost import inventory, revive, youtube
from akgs.models import utcnow

from .conftest import login
from .test_crosspost import _reel, _yt_connected


def _scene(seed: int, w: int = 270, h: int = 480) -> np.ndarray:
    rng = np.random.default_rng(seed)
    img = np.full((h, w, 3), rng.integers(0, 255, 3), np.uint8)
    for _ in range(70):
        c = tuple(int(x) for x in rng.integers(0, 255, 3))
        x, y = int(rng.integers(0, w)), int(rng.integers(0, h))
        if rng.random() < 0.5:
            cv2.rectangle(img, (x, y), (x + int(rng.integers(8, 60)), y + int(rng.integers(8, 60))), c, -1)
        else:
            cv2.circle(img, (x, y), int(rng.integers(4, 30)), c, -1)
    return img


def _letterbox(img: np.ndarray) -> np.ndarray:
    """What i.ytimg.com serves for a vertical video: 480x360 with black bars."""
    h, w = img.shape[:2]
    s = 360 / h
    small = cv2.resize(img, (int(w * s), 360), interpolation=cv2.INTER_AREA)
    out = np.zeros((360, 480, 3), np.uint8)
    x = (480 - small.shape[1]) // 2
    out[:, x:x + small.shape[1]] = small
    return out


def _jpg(img: np.ndarray) -> bytes:
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tobytes()


A, B, C, D = (_scene(s) for s in (1, 2, 3, 4))


class FakeYT:
    """Stateful fake of videos.list/update, playlists and playlistItems + i.ytimg.com thumbnails."""

    def __init__(self, snippets: dict, thumbs: dict):
        self.snippets, self.thumbs = snippets, thumbs
        self.playlists: dict[str, dict] = {}
        self.calls: list[tuple[str, str]] = []
        self.updates: list[dict] = []
        self._n = 0

    def __call__(self, req: httpx.Request) -> httpx.Response:
        u = urlparse(str(req.url))
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        self.calls.append((req.method, u.path))
        if u.netloc == "i.ytimg.com":
            vid, name = u.path.split("/")[2], u.path.split("/")[3].split(".")[0]
            b = self.thumbs.get((vid, name))
            return httpx.Response(200, content=b) if b else httpx.Response(404)
        path = u.path.replace("/youtube/v3/", "")
        body = json.loads(req.content) if req.content else {}
        if path == "videos" and req.method == "GET":
            ids = q["id"].split(",")
            return httpx.Response(200, json={"items": [{"id": i, "snippet": self.snippets[i]} for i in ids if i in self.snippets]})
        if path == "videos" and req.method == "PUT":
            self.updates.append(body)
            self.snippets[body["id"]] = dict(body["snippet"])
            return httpx.Response(200, json=body)
        if path == "playlists" and req.method == "GET":
            return httpx.Response(200, json={"items": [{"id": k, "snippet": {"title": p["title"]}} for k, p in self.playlists.items()]})
        if path == "playlists" and req.method == "POST":
            self._n += 1
            pid = f"PL{self._n}"
            self.playlists[pid] = {"title": body["snippet"]["title"], "items": {}, "privacy": body["status"]["privacyStatus"]}
            return httpx.Response(200, json={"id": pid})
        if path == "playlists" and req.method == "DELETE":
            self.playlists.pop(q["id"])
            return httpx.Response(204)
        if path == "playlistItems" and req.method == "GET":
            items = self.playlists[q["playlistId"]]["items"]
            return httpx.Response(200, json={"items": [{"id": iid, "contentDetails": {"videoId": vid}} for iid, vid in items.items()]})
        if path == "playlistItems" and req.method == "POST":
            self._n += 1
            iid = f"PLI{self._n}"
            self.playlists[body["snippet"]["playlistId"]]["items"][iid] = body["snippet"]["resourceId"]["videoId"]
            return httpx.Response(200, json={"id": iid})
        if path == "playlistItems" and req.method == "DELETE":
            for p in self.playlists.values():
                p["items"].pop(q["id"], None)
            return httpx.Response(204)
        return httpx.Response(404, json={"error": {"message": f"unmocked {req.method} {u.path}"}})

    def transport(self):
        return httpx.MockTransport(self)


def _vid(vid, title, dur, pub, *, short, desc="", views=10, tags=None):
    v = inventory.parse_video({"id": vid, "snippet": {"title": title, "description": desc, "publishedAt": pub,
                                                      "tags": tags or [], "categoryId": "22"},
                               "contentDetails": {"duration": f"PT{int(dur)}S"},
                               "statistics": {"viewCount": str(views)}, "status": {"privacyStatus": "public"}})
    v["is_short"] = short
    v["url"] = f"https://youtube.com/shorts/{vid}" if short else f"https://youtu.be/{vid}"
    return v


S2_DESC = "Too close 💀\n\n#GTR35 #Shorts\n\nInstagram: https://www.instagram.com/reel/R-2/"


@pytest.fixture()
def world(db, tmp_path):
    """One long raw session (18 Dec), one raw Short of Reel 1, the app's Short of Reel 2, and three Reels."""
    _yt_connected(db)
    ch = dict(settings.get(db, xp.K_YT_CHANNEL))
    ch["scopes"] = list(youtube.SCOPES)
    settings.set_(db, xp.K_YT_CHANNEL, ch)
    reels = []
    for i, (ts, cap, img, dur) in enumerate([
            (datetime(2026, 12, 19, 10), "Night pull 🔥\n#PorscheGT3rs #Bahrain #insta360x6", A, 12.0),
            (datetime(2026, 12, 20, 10), "Too close 💀\n#GTR35 #Bahrain", C, 15.0),
            (datetime(2026, 12, 21, 4), "Another day\n#FerrariPista", B, 20.0)], start=1):
        m = _reel(db, tmp_path, ig=f"r-{i}", cached=False, caption=cap)
        m.timestamp, m.features = ts, {"probe": {"duration": dur}}
        f = tmp_path / f"reel{i}.jpg"
        f.write_bytes(_jpg(img))
        m.thumb_path = str(f)
        reels.append(m)
    db.commit()
    vids = [_vid("L1", "VID 20261218 171529 00 038", 1293, "2026-12-18T20:00:00Z", short=False, views=110),
            _vid("S1", "19 December 2026", 12.3, "2026-12-19T12:00:00Z", short=True, views=500),
            _vid("S2", "Too close 💀 | GTR35 · Bahrain", 15, "2026-12-20T11:00:00Z", short=True, desc=S2_DESC, views=50,
                 tags=["GTR35"])]
    now = inventory.iso_utc(utcnow())
    inventory.save({"at": now, "full_at": now, "recent_at": now, "channel_id": "UC1", "videos": vids})
    thumbs = {("L1", "hqdefault"): _jpg(_letterbox(A)), ("L1", "hq1"): _jpg(_letterbox(D)),
              ("L1", "hq2"): _jpg(_letterbox(C)), ("S1", "hqdefault"): _jpg(_letterbox(A))}
    snippets = {v["id"]: {"title": v["title"], "description": v["description"], "tags": v["tags"], "categoryId": "22"}
                for v in vids}
    fake = FakeYT(snippets, thumbs)
    return {"reels": reels, "fake": fake}


def test_visual_check_same_footage_vs_other_scene():
    same = revive.compare([_letterbox(A)], [A])
    other = revive.compare([_letterbox(A)], [B])
    assert same["match"] and same["strong"] and same["inliers"] >= revive.ORB_STRONG
    assert not other["match"] and other["inliers"] < revive.ORB_WITH_HIST
    assert revive.crop_bars(_letterbox(A)).shape[1] < 220          # the black bars are cut


def test_long_session_and_short_proposals_use_only_his_words(db, world):
    t = world["fake"].transport()
    plan = revive.plan(db, t)
    kinds = [(p["kind"], p["video_id"]) for p in plan]
    assert kinds == [("long", "L1"), ("link_short", "S2"), ("short", "S1")]       # long sessions first
    lp, link, sp = plan
    assert {r["media_id"] for r in lp["reels"]} == {world["reels"][0].id, world["reels"][1].id}   # not the Ferrari Reel
    assert set(lp["cars"]) == {"Porsche GT3 RS", "GTR35"}
    assert lp["title"].endswith("| onboard POV session (18 Dec 2026)") and "Porsche GT3 RS" in lp["title"]
    assert "Pista" not in lp["title"] and "Ferrari" not in lp["description"]
    d = lp["description"]
    assert d.startswith("In this session: ") and "https://www.instagram.com/reel/R-1/" in d and "Filmed 18 Dec 2026" in d
    assert "https://youtube.com/shorts/S1" in d and "https://youtube.com/shorts/S2" in d
    assert lp["playlist"]["key"] == "session:2026-12-18" and lp["confidence"] >= 0.75
    assert link["description"] == "Full session: https://youtu.be/L1\n\n" + S2_DESC          # his text kept below
    assert link["changes"] == {"title": False, "description": True, "tags": False}
    assert sp["title"] == "Night pull 🔥 | Porsche GT3 RS · Bahrain" and sp["confidence"] >= 0.85
    assert sp["description"].startswith("Full session: https://youtu.be/L1\n\nNight pull 🔥")
    assert sp["description"].endswith("Filmed 19 Dec 2026") and "instagram.com/reel/R-1/" in sp["description"]
    # no matching Reel -> no proposal
    lonely = _vid("X1", "VID 20250101 101010 00 001", 900, "2025-01-01T10:00:00Z", short=False)
    assert revive.proposal(db, lonely, t) is None


def test_apply_daily_cap_playlists_idempotent_and_rollback(db, world):
    fake, t = world["fake"], world["fake"].transport()
    settings.set_(db, revive.K_PER_DAY, 1)
    r1 = revive.apply(db, transport=t)
    assert r1["updated"] == 1 and r1["items"][0]["video_id"] == "L1" and r1["left_today"] == 0
    up = fake.updates[0]
    assert up["snippet"]["categoryId"] == "2" and up["snippet"]["title"].endswith("onboard POV session (18 Dec 2026)")
    assert r1["playlists"]["created"] == ["PL1"] and fake.playlists["PL1"]["privacy"] == "public"
    assert sorted(fake.playlists["PL1"]["items"].values()) == ["L1", "S1", "S2"]
    assert fake.playlists["PL1"]["title"].endswith("| 18 Dec 2026 session")
    assert revive.apply(db, transport=t)["updated"] == 0              # today's 1 is used
    settings.set_(db, revive.K_PER_DAY, 20)
    r2 = revive.apply(db, transport=t)
    assert {i["video_id"] for i in r2["items"]} == {"S1", "S2"} and r2["playlists"]["ops"] == 0
    assert fake.snippets["S2"]["description"].startswith("Full session: https://youtu.be/L1\n\nToo close")
    assert fake.snippets["S1"]["title"] == "Night pull 🔥 | Porsche GT3 RS · Bahrain"
    n = len(fake.updates)
    r3 = revive.apply(db, transport=t)                              # nothing left to change: no writes
    assert r3["updated"] == 0 and len(fake.updates) == n and len(fake.playlists) == 1
    hist = revive.history()
    assert [e["kind"] for e in hist].count("metadata") == 2 and [e["kind"] for e in hist].count("link_short") == 1
    assert all(e["old"] and e["new"] for e in hist if e["kind"] in revive.UPDATE_KINDS)
    # rollback: his old text back, its playlist entry out, never re-applied
    rb = revive.rollback(db, video_id="L1", transport=t)
    assert rb["rolled_back"] == "L1" and fake.snippets["L1"]["title"] == "VID 20261218 171529 00 038"
    assert fake.snippets["L1"]["description"] == "" and "L1" not in fake.playlists["PL1"]["items"].values()
    assert revive.apply(db, transport=t)["updated"] == 0 and fake.snippets["L1"]["title"].startswith("VID")
    # he edited S2 after us: rollback takes out only our line
    fake.snippets["S2"]["description"] = fake.snippets["S2"]["description"] + "\n\nNew line by Ali"
    revive.rollback(db, video_id="S2", transport=t)
    assert fake.snippets["S2"]["description"] == S2_DESC + "\n\nNew line by Ali"
    assert revive.rollback(db, playlist_id="PL1", transport=t)["kind"] == "playlist" and not fake.playlists
    with pytest.raises(revive.Refused):
        revive.rollback(db, video_id="nope", transport=t)
    assert not any(m == "DELETE" and "videos" in p for m, p in fake.calls)   # videos are never deleted


def test_apply_needs_edit_permission(db, world):
    ch = dict(settings.get(db, xp.K_YT_CHANNEL))
    ch["scopes"] = [youtube.SCOPES[0]]
    settings.set_(db, xp.K_YT_CHANNEL, ch)
    with pytest.raises(xp.NotConnected):
        revive.apply(db, transport=world["fake"].transport())
    assert not world["fake"].updates


def test_revive_job_waits_for_apply_unless_auto(db, world):
    from akgs.jobs.core import enqueue, run_job
    xp.TRANSPORT = world["fake"].transport()
    try:
        j = enqueue(db, "youtube_revive", {}, dedupe_key="t1")
        db.commit()
        assert j.agent == "crossposter" and run_job(j.id) == "done"
        assert not world["fake"].updates                              # proposals only
        j2 = enqueue(db, "youtube_revive", {"manual": True, "limit": 1}, dedupe_key="t2")
        db.commit()
        assert run_job(j2.id) == "done" and len(world["fake"].updates) == 1
    finally:
        xp.TRANSPORT = None


def test_revive_routes(client, cfg):
    login(client)
    r = client.get("/api/crosspost/youtube/revive", params={"kind": "long"})
    assert r.status_code == 200 and r.json()["total"] == 0 and r.json()["settings"]["per_day"] == 20
    assert client.post("/api/crosspost/youtube/revive/apply", json={"limit": 5}).status_code == 400   # not connected
    assert client.post("/api/crosspost/youtube/revive/rollback", json={}).status_code == 400
    assert re.search(r"publishing\.youtube_revive_per_day", open(settings.__file__).read())


def test_tag_only_titles_get_a_real_title_and_his_words_stay():
    parts = {"title": "Ferrari 488 | onboard POV session (25 Nov 2025)", "block": revive.SESSION_MARK + "\nnew"}
    t, d, _ = revive.compose("@insta360 #insta360x5", "x\n" + revive.SESSION_MARK + "\nold", [], parts)
    assert t == parts["title"] and d.count(revive.SESSION_MARK) == 1
    assert revive.compose("F430 Scuderia @insta360", "", [], parts)[0] == "F430 Scuderia @insta360"
    assert revive.compose("#MyOwnWord @insta360", "", [], parts)[0] == "#MyOwnWord @insta360"
    assert revive._no_repeat(["Porsche GT3", "GT3", "BMW M4"]) == ["Porsche GT3", "BMW M4"]
