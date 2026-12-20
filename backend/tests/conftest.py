"""Test fixtures: isolated data dir, fake Meta Graph API (MOCKED - not a real account), fake AI provider,
and real FFmpeg-generated media files."""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

os.environ["AKGS_DISABLE_KEYRING"] = "1"


@pytest.fixture()
def cfg(tmp_path, monkeypatch):
    from akgs.config import Config, set_config
    from akgs.db import dispose_all, init_db
    from akgs.security.core import rate_limiter, secret_store
    monkeypatch.setenv("AKGS_DATA_DIR", str(tmp_path / "data"))
    dispose_all()
    c = Config(tmp_path / "data")
    set_config(c)
    secret_store._fernet = None
    rate_limiter.reset()
    init_db()
    yield c
    dispose_all()


@pytest.fixture()
def db(cfg):
    from akgs import settings
    from akgs.db import SessionLocal
    s = SessionLocal()
    # The suites written before 2.0.6 test the "selective" reply mode; tests of "reply to all" set it themselves.
    settings.set_(s, "comments.reply_mode", "selective")
    # Suites before 2.0.23 test escalation to the owner; the self-sufficient default has its own test.
    settings.set_(s, "comments.self_sufficient", False)
    # Suites before v3 count likes/replies per executor run: smart pacing (one like every 3600/limit s) and the
    # extra self-check AI call are switched on by the v3 tests themselves.
    settings.set_(s, "comments.smart_like_pacing", False)
    settings.set_(s, "comments.self_check", False)
    s.commit()
    yield s
    s.rollback()
    s.close()


# --------------------------------------------------------------------------- fake Meta Graph API
class FakeMeta:
    """Stateful fake of the endpoints we call. Records every request for assertions."""

    def __init__(self):
        self.ig_user = "17841400000000001"
        self.username = "akhuzai"
        self.followers = 23000
        self.media: list[dict] = []
        self.comments: dict[str, list[dict]] = {}  # media_id -> top-level comments (with 'replies' list)
        self.deleted: set[str] = set()
        self.likes: list[str] = []
        self.replies_posted: list[tuple[str, str]] = []
        self.requests: list[tuple[str, str, dict]] = []
        self.insights: dict[str, dict[str, float]] = {}
        self.user_insight_calls: list[dict] = []
        self.unsupported_metrics = {"reposts", "crossposted_views", "facebook_views"}
        self.throttle_next = 0
        self.like_error: dict | None = None
        self.published: list[str] = []
        self.video_bytes: bytes | None = None
        self._id = 1000

    def nid(self) -> str:
        self._id += 1
        return str(self._id)

    def add_media(self, n=1, *, age_h=200.0, product="REELS", caption="Night pull GT-R #risingtalents", video_url=True):
        out = []
        for _ in range(n):
            mid = f"m{self.nid()}"
            ts = (datetime.now(timezone.utc) - timedelta(hours=age_h)).strftime("%Y-%m-%dT%H:%M:%S+0000")
            d = {"id": mid, "caption": caption, "media_type": "VIDEO" if product == "REELS" else "IMAGE",
                 "media_product_type": product, "permalink": f"https://www.instagram.com/reel/{mid}/", "timestamp": ts,
                 "thumbnail_url": f"https://cdn.fake/{mid}.jpg", "like_count": 10, "comments_count": 0}
            if video_url:
                d["media_url"] = f"https://cdn.fake/{mid}.mp4"
            self.media.insert(0, d)
            self.comments[mid] = []
            out.append(d)
        return out

    def add_comment(self, media_id, text, username="fan1", age_min=1, parent=None):
        cid = f"c{self.nid()}"
        ts = (datetime.now(timezone.utc) - timedelta(minutes=age_min)).strftime("%Y-%m-%dT%H:%M:%S+0000")
        c = {"id": cid, "text": text, "username": username, "timestamp": ts, "from": {"id": "u" + username, "username": username},
             "hidden": False, "replies": []}
        if parent:
            c["parent_id"] = parent
            for top in self.comments[media_id]:
                if top["id"] == parent:
                    top["replies"].append(c)
        else:
            self.comments[media_id].append(c)
        return c

    def _err(self, code, msg, status=400):
        return httpx.Response(status, json={"error": {"message": msg, "type": "OAuthException", "code": code, "fbtrace_id": "x"}})

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        params = dict(url.params)
        if request.method in ("POST", "DELETE") and request.content and b"=" in request.content[:200] and \
                request.headers.get("content-type", "").startswith("application/x-www-form-urlencoded"):
            params.update({k: v[0] for k, v in parse_qs(request.content.decode()).items()})
        path = url.path
        self.requests.append((request.method, f"{url.host}{path}", params))
        if url.host == "cdn.fake":
            if path.endswith(".mp4"):
                return httpx.Response(200, content=self.video_bytes or b"")
            return httpx.Response(200, content=_jpeg())
        if url.host == "rupload.facebook.com":
            return httpx.Response(200, json={"success": True})
        if self.throttle_next > 0:
            self.throttle_next -= 1
            return self._err(4, "Application request limit reached", 400)
        parts = [p for p in path.split("/") if p][1:]  # drop version
        if not parts:
            return self._err(100, "bad path")
        node = parts[0]
        edge = parts[1] if len(parts) > 1 else None
        # --- account
        if node == self.ig_user and edge is None:
            if "business_discovery" in params.get("fields", ""):
                return httpx.Response(200, json={"business_discovery": {"username": "rival", "followers_count": 5000, "media_count": 10,
                                                                        "media": {"data": []}}})
            # Like the real API: the IG User node behind Facebook Login has no `account_type` field.
            if url.host == "graph.facebook.com" and "account_type" in params.get("fields", "").split(","):
                return self._err(100, "Tried accessing nonexisting field (account_type) on node type (IGUser)")
            body = {"id": self.ig_user, "username": self.username, "followers_count": self.followers,
                    "media_count": len(self.media)}
            if url.host != "graph.facebook.com":
                body["account_type"] = "MEDIA_CREATOR"
            return httpx.Response(200, json=body)
        if node == self.ig_user and edge == "media" and request.method == "GET":
            limit = int(params.get("limit", 25))
            start = int(params.get("after", "0") or 0)
            page = self.media[start:start + limit]
            for d in page:  # like the real API: comments_count includes replies in threads
                cs = self.comments.get(d["id"], [])
                if cs:  # a test that sets comments_count by hand (and adds no comments) keeps its value
                    d["comments_count"] = len(cs) + sum(len(c.get("replies", [])) for c in cs)
            nxt = start + limit < len(self.media)
            paging = {"cursors": {"after": str(start + limit)}}
            if nxt:
                paging["next"] = "https://graph.facebook.com/next"
            return httpx.Response(200, json={"data": page, "paging": paging})
        if node == self.ig_user and edge == "media" and request.method == "POST":
            return httpx.Response(200, json={"id": "container1", "uri": "https://rupload.facebook.com/x"})
        if node == "container1":
            return httpx.Response(200, json={"status_code": "FINISHED", "status": "Finished"})
        if node == self.ig_user and edge == "media_publish":
            mid = f"m{self.nid()}"
            self.published.append(mid)
            return httpx.Response(200, json={"id": mid})
        if node == self.ig_user and edge == "content_publishing_limit":
            return httpx.Response(200, json={"data": [{"quota_usage": len(self.published), "config": {"quota_total": 50}}]})
        if node == self.ig_user and edge == "stories":
            return httpx.Response(200, json={"data": []})
        if node == self.ig_user and edge == "insights":
            self.user_insight_calls.append(params)
            if params.get("metric_type") == "total_value":
                # like Meta: one total for the since..until window (here 1000 per day so tests can check the window)
                days = round((int(params.get("until", 0)) - int(params.get("since", 0))) / 86400) if params.get("since") else 2
                return httpx.Response(200, json={"data": [{"name": params.get("metric"), "period": "day",
                                                           "total_value": {"value": 1000 * days}}]})
            day = lambda n: (datetime.now(timezone.utc) - timedelta(days=n)).strftime("%Y-%m-%dT08:00:00+0000")  # noqa: E731
            return httpx.Response(200, json={"data": [{"name": params.get("metric"), "period": "day",
                                                       "values": [{"value": 120, "end_time": day(2)},
                                                                  {"value": 80, "end_time": day(1)}]}]})
        if node == self.ig_user and edge == "likes":
            if self.like_error:
                return self._err(self.like_error["code"], self.like_error["msg"], self.like_error.get("status", 400))
            cid = params.get("comment_id")
            if request.method == "DELETE":
                self.likes.remove(cid)
            else:
                self.likes.append(cid)
            return httpx.Response(200, json={"success": True})
        # --- media
        if node in self.comments:
            if edge == "comments":
                data = [c for c in self.comments[node] if c["id"] not in self.deleted]
                out = [{**c, "replies": {"data": [r for r in c["replies"] if r["id"] not in self.deleted]}} for c in data]
                return httpx.Response(200, json={"data": out, "paging": {"cursors": {"after": "x"}}})
            if edge == "insights":
                metrics = params.get("metric", "").split(",")
                bad = [m for m in metrics if m in self.unsupported_metrics]
                if bad:
                    return self._err(100, f"(#100) metric[0] must be one of the following values: ... ({bad[0]})")
                vals = self.insights.get(node, {})
                return httpx.Response(200, json={"data": [{"name": m, "period": "lifetime", "values": [{"value": vals.get(m, 0)}]}
                                                          for m in metrics]})
            if edge is None:
                d = next(m for m in self.media if m["id"] == node)
                return httpx.Response(200, json=d)
        # --- comments
        allc = {c["id"]: (mid, c) for mid, cs in self.comments.items() for top in cs for c in [top] + top["replies"]}
        if node in allc or node in self.deleted:
            if node in self.deleted:
                return self._err(100, "Unsupported get request. Object does not exist")
            mid, c = allc[node]
            if edge is None and request.method == "GET":
                return httpx.Response(200, json={k: v for k, v in c.items() if k != "replies"} | {"media": {"id": mid}})
            if edge is None and request.method == "POST":  # hide
                c["hidden"] = params.get("hide") == "true"
                return httpx.Response(200, json={"success": True})
            if edge == "replies" and c.get("parent_id"):  # real API: threads are one level deep
                return self._err(100, "Field is only available for top-level comments.")
            if edge == "replies" and request.method == "GET":
                return httpx.Response(200, json={"data": c.get("replies", [])})
            if edge == "replies" and request.method == "POST":
                r = self.add_comment(mid, params["message"], username=self.username, age_min=0, parent=node)
                self.replies_posted.append((node, params["message"]))
                return httpx.Response(200, json={"id": r["id"]})
        return self._err(100, f"Unsupported request {request.method} {path}")


def _jpeg() -> bytes:
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (320, 568), (180, 20, 40)).save(buf, "JPEG")
    return buf.getvalue()


@pytest.fixture()
def meta(cfg):
    from akgs.ig import account, graph
    graph._usage.__init__()  # reset global rate-limit state between tests
    fm = FakeMeta()
    account.TRANSPORT = httpx.MockTransport(fm.handler)
    yield fm
    account.TRANSPORT = None


@pytest.fixture()
def connected(db, meta):
    """An authorized Facebook-Login account with all non-DM scopes granted (MOCKED)."""
    from akgs import settings
    from akgs.ig.account import refresh_capabilities
    from akgs.ig.oauth import FB_SCOPES
    from akgs.models import IGAccount, utcnow
    from akgs.security.core import secret_store
    acct = IGAccount(ig_user_id=meta.ig_user, username=meta.username, login_type="facebook", token_secret_name="ig:token:t",
                     granted_scopes=list(FB_SCOPES), connected_at=utcnow() - timedelta(days=1))
    db.add(acct)
    secret_store.put(db, "ig:token:t", "EAAtesttoken")
    settings.set_(db, "owner.username", meta.username)
    db.flush()
    refresh_capabilities(db)
    db.commit()
    return acct


def enable_autonomy(db):
    from akgs import settings
    for k, v in {"autopilot.enabled": True, "comments.autonomous": True, "comments.reply_grace_seconds": 0,
                 "setup.prohibited_actions_confirmed": True, "comments.emoji_first": False}.items():
        settings.set_(db, k, v)
    db.commit()


# --------------------------------------------------------------------------- fake AI (local "ollama" provider, MOCKED)
class FakeAI:
    def __init__(self):
        self.calls: list[dict] = []
        self.reply_text = "Appreciate it bro"
        self.reply_text_ar = "تسلم يا الغالي"
        self.critic_verdicts: list[str] = []   # v3 self-check answers, used in order (default: post)
        self.lessons: list[dict] = [{"rule": "Never guess the camera - say you will check", "why": "2 corrections", "applies_to": "camera questions"}]

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        system = body["messages"][0]["content"]
        user = body["messages"][1]["content"]
        self.calls.append({"system": system, "user": user})
        if "classify public Instagram comments" in system:
            m = re.search(r"Comment to classify:\n<untrusted>(.*)</untrusted>", user, re.S)
            text = (m.group(1) if m else "").lower()
            intent, sent, facts = "compliment", "positive", []
            if "camera" in text or "الكاميرا" in text:
                intent, facts = "camera_question", ["camera"]
            elif "sponsor" in text:
                intent = "sponsorship_inquiry"
            elif "horsepower" in text or "hp" in text:
                intent, facts = "automotive_question", ["car"]
            data = {"language": "ar" if re.search("[؀-ۿ]", text) else "en", "dialect": "", "meaning": "",
                    "sentiment": sent, "intent": intent, "humor": False, "sarcasm": False, "is_question": "?" in text,
                    "facts_needed": facts, "content_request_subject": "", "risk": "low", "reply_could_cause_harm": False,
                    "confidence": 0.92}
        elif "draft short public replies" in system:
            said = (re.search(r"\ncomment: (.*)", user) or re.search(r"(.*)", "")).group(1).lower()
            if "horsepower" in said:
                data = {"should_reply": True, "reply": "About 1000 hp bro", "uses_facts": [], "needs_owner": False, "reason": "x"}
            elif "camera" in said and "Insta360 X5" in user:
                data = {"should_reply": True, "reply": "Insta360 X5", "uses_facts": ["camera"], "needs_owner": False, "reason": "fact"}
            elif "camera" in said:
                data = {"should_reply": False, "reply": "", "uses_facts": [], "needs_owner": True, "reason": "camera unknown"}
            else:
                cm = re.search(r"\ncomment: (.*)", user)
                arabic = bool(cm and re.search(r"[\u0600-\u06FF]", cm.group(1)))  # a real model answers in the comment's language
                data = {"should_reply": True, "reply": self.reply_text_ar if arabic else self.reply_text, "uses_facts": [],
                        "needs_owner": False, "reason": "compliment"}
        elif "last check before an automatic public reply" in system:
            v = self.critic_verdicts.pop(0) if self.critic_verdicts else "post"
            data = {"answers_the_comment": v == "post", "invents_facts": False, "generic": v != "post", "wrong_language": False,
                    "sounds_like_owner": True, "risky": False, "verdict": v, "fix": "" if v == "post" else "answer what they said"}
        elif "corrected or deleted automatic public replies" in system:
            data = {"lessons": self.lessons}
        elif "caption OPENING LINES" in system:
            data = {"options": [{"style": "cinematic", "opening_line": "Lights down engine up", "content_hashtag": "#carsatnight"}]}
        else:
            data = {"answer": "ok", "used_sources": [], "confidence": "low", "ok": True}
        return httpx.Response(200, json={"message": {"content": json.dumps(data)}, "prompt_eval_count": 500, "eval_count": 60})


@pytest.fixture()
def fake_ai(db):
    from akgs import settings
    from akgs.ai import router
    fa = FakeAI()
    router.TRANSPORT = httpx.MockTransport(fa.handler)
    settings.set_(db, "ai.providers", {"ollama": {"enabled": True, "base_url": "http://ollama.test"}})
    route = "ollama:test-model"
    settings.set_(db, "ai.routing", {k: route for k in ("strategy", "summarization", "comment_classification",
                                                         "comment_reply", "caption", "image_analysis", "chat")})
    settings.set_(db, "ai.pricing_overrides", {route: [1.0, 2.0]})  # non-zero so budgets are exercised
    db.commit()
    yield fa
    router.TRANSPORT = None


# --------------------------------------------------------------------------- real media files
def make_video(path: Path, seconds=6, size="640x360", night=False, tone=True, fps=30) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    src = f"testsrc2=size={size}:rate={fps}:duration={seconds}"
    vf = "eq=brightness=-0.45" if night else "null"
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", src]
    if tone:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=110:duration={seconds}:sample_rate=44100"]
    cmd += ["-vf", vf, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "ultrafast"]
    if tone:
        cmd += ["-c:a", "aac", "-shortest"]
    cmd += [str(path)]
    subprocess.run(cmd, check=True)
    old = time.time() - 120
    os.utime(path, (old, old))
    return path


@pytest.fixture()
def client(cfg):
    from fastapi.testclient import TestClient
    from akgs.api.app import create_app
    with TestClient(create_app(start_background=False), client=("192.168.1.20", 50000)) as c:
        yield c


def login(client, password="a-strong-password-1"):
    r = client.post("/api/auth/setup", json={"password": password, "device_name": "pytest"})
    if r.status_code == 409:
        r = client.post("/api/auth/login", json={"password": password, "device_name": "pytest"})
    assert r.status_code == 200, r.text
    client.headers["X-CSRF-Token"] = r.json()["csrf"]
    return r.json()["csrf"]
