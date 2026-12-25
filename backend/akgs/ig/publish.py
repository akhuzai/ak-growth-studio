"""Official Content Publishing (Reels via resumable upload - no public media hosting needed).

Modes (settings 'publishing.mode'):
  prepare_only         - default. Nothing is ever published by the app.
  approved_queue       - publishes only PublishItems the owner approved, at their scheduled time.
  restricted_autopilot - may also publish from the designated publish folder within the owner's
                         explicit policy (categories, frequency, windows, quality, audio, sponsors).
Trial Reels (trial_params) require 'publishing.trial_reels_allowed'. Existing posts are never deleted.
"""
from __future__ import annotations

import json
import time
from datetime import timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from .. import activity, policy, settings
import httpx

from ..models import LocalAsset, PublishItem, WatchedFolder, utcnow
from .account import active_account, client_for, set_cap
from .graph import GraphClient, GraphError

RUPLOAD = "https://rupload.facebook.com/ig-api-upload"


def autopilot_violations(db: Session, item: PublishItem, asset: LocalAsset) -> list[str]:
    pol = settings.get(db, "publishing.autopilot_policy") or {}
    v = []
    folder = db.get(WatchedFolder, asset.folder_id) if asset.folder_id else None
    if not folder or not folder.is_publish_folder:
        v.append("asset is not in the designated approved publish folder")
    cats = pol.get("categories") or []
    cat = ((asset.tags or {}).get("category") or {}).get("value")
    if cats and cat not in cats:
        v.append(f"category '{cat}' not in approved categories")
    q = float((asset.scores or {}).get("quality", 0))
    if q < float(pol.get("min_quality", 0.65)):
        v.append(f"quality {q:.2f} below policy minimum")
    if pol.get("require_original_audio") and ((asset.tags or {}).get("music_like") or {}).get("value"):
        v.append("music-like audio detected; policy requires original audio (copyright safety)")
    if item.partnership_sponsor_ids and not pol.get("allow_sponsored"):
        v.append("sponsored content not allowed on autopilot")
    now_bh = utcnow() + timedelta(hours=3)
    wins = pol.get("windows") or []
    if wins and not any(w.get("dow") in (None, now_bh.weekday()) and w["start"] <= now_bh.strftime("%H:%M") < w["end"] for w in wins):
        v.append("outside allowed posting windows")
    day = db.query(PublishItem).filter(PublishItem.status == "published", PublishItem.created_at >= utcnow() - timedelta(days=1)).count()
    week = db.query(PublishItem).filter(PublishItem.status == "published", PublishItem.created_at >= utcnow() - timedelta(days=7)).count()
    if day >= int(pol.get("max_per_day", 1)):
        v.append("daily publishing limit reached")
    if week >= int(pol.get("max_per_week", 4)):
        v.append("weekly publishing limit reached")
    return v


PROGRESS: dict[int, dict] = {}  # publish item id -> {pct, step} while an upload is running (shown in the Studio)


def _set_progress(item_id: int, pct: int, step: str) -> None:
    PROGRESS[item_id] = {"pct": int(max(0, min(99, pct))), "step": step}


def _container_accepted(client: GraphClient, container_id: str) -> bool:
    try:
        return (client.get(container_id, fields="status_code") or {}).get("status_code") in ("IN_PROGRESS", "FINISHED")
    except Exception:
        return False


def _container_diagnosis(client: GraphClient, container_id: str) -> str:
    """Ask Instagram why it rejected the file (status of the media container). Read-only; best effort."""
    try:
        d = client.get(container_id, fields="status_code,status")
    except Exception as e:  # never hide the original error
        return f"status lookup failed: {str(e)[:80]}"
    bits = [f"{k}={d[k]}" for k in ("status_code", "status") if d.get(k)]
    return "Instagram says: " + "; ".join(bits) if bits else ""


def _file_chunks(path: Path, on_bytes, chunk: int = 4 * 1024 * 1024):
    done = 0
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                return
            done += len(b)
            on_bytes(done)
            yield b


def _wait_container(client: GraphClient, cid: str, timeout_s: int = 900, sleep=time.sleep, on_tick=None) -> dict:
    t0 = time.time()
    while True:
        if on_tick:
            on_tick(time.time() - t0)
        st = client.get(cid, fields="status_code,status")
        code = st.get("status_code")
        if code in ("FINISHED", "PUBLISHED"):
            return st
        if code in ("ERROR", "EXPIRED"):
            raise GraphError(f"container {code}: {st.get('status')}", kind="error")
        if time.time() - t0 > timeout_s:
            raise GraphError("container processing timed out", kind="transient")
        sleep(10)


def _container(db: Session, client: GraphClient, acct_id: str, data: dict) -> dict:
    """An account that does not allow tags (or changed its name) makes Instagram refuse the whole video. Then each tag is asked for alone
    (an empty container: nothing is uploaded or posted) and the video goes up with the ones that are allowed."""
    try:
        return client.post(f"{acct_id}/media", **data)
    except GraphError as e:
        tags = json.loads(data.get("user_tags") or "[]")
        if not tags or e.kind in ("network", "transient", "throttled", "token", "permission"):
            raise
        ok, bad = [], []
        for t in tags:
            try:
                client.post(f"{acct_id}/media", media_type="REELS", upload_type="resumable", user_tags=json.dumps([t]))
                ok.append(t)
            except GraphError as x:
                if x.kind in ("network", "transient", "throttled", "token", "permission"):
                    raise
                bad.append(t["username"])
        if not bad:
            raise                                                  # the tags are fine: the reason is something else
        activity.log(db, "publishing_strategist", "Instagram does not allow some tags; the Reel goes up without them", "warn",
                     source="instagram_graph_api", evidence={"left_out": bad, "reason": str(e)[:200]})
        rest = {k: v for k, v in data.items() if k != "user_tags"}
        return client.post(f"{acct_id}/media", **rest, **({"user_tags": json.dumps(ok)} if ok else {}))


def _send_file(db: Session, client: GraphClient, acct_id: str, item: PublishItem, data: dict, path: Path) -> None:
    """One attempt: a new container and the whole file into it. Nothing is posted here, and a container that got no file just expires."""
    c = _container(db, client, acct_id, data)
    item.container_id = str(c["id"])
    size = path.stat().st_size
    _set_progress(item.id, 22, "uploading the video · نرفع الفيديو")
    try:
        client.request("POST", f"{RUPLOAD}/{client.version}/{item.container_id}",
                       headers={"Authorization": f"OAuth {client.token}", "offset": "0", "file_size": str(size), "Content-Length": str(size)},
                       timeout=httpx.Timeout(30.0, read=900.0, write=900.0), max_retries=0,
                       content=lambda: _file_chunks(path, lambda n: _set_progress(
                           item.id, 22 + int(53 * n / max(1, size)), f"uploading the video · نرفع الفيديو ({n // 1048576}/{max(1, size // 1048576)} MB)")))
    except GraphError as e:
        if e.kind in ("network", "transient") and _container_accepted(client, item.container_id):
            return                                                 # Instagram has the file even though its reply did not reach us: carry on
        extra = _container_diagnosis(client, item.container_id)
        if extra:
            e.args = (f"{e.args[0] if e.args else e} [{extra}]",)
        raise


def _by_link(db: Session, client: GraphClient, acct_id: str, item: PublishItem, data: dict, path: Path, source: Path, sleep) -> None:
    """Meta's upload host refuses good files with "Request processing failed" (23 and 25 Dec 2026, and in other projects since November).
    Then Instagram fetches the same file from a short-lived public address, as for Trial Reels. If it cannot use the large copy, a 1080 one is sent.
    Leaves a finished container; nothing is posted here."""
    from ..config import get_config
    from ..media import delivery
    from . import onelink
    rest = {k: v for k, v in data.items() if k != "upload_type"}
    for last in (False, True):
        item.status = "uploading"
        db.commit()                                                # no write lock while the tunnel starts
        _set_progress(item.id, 40, "sending the video through a link · نرسل الفيديو برابط")
        try:
            with onelink.public(path) as url:
                item.container_id = str(_container(db, client, acct_id, {**rest, "video_url": url})["id"])
                item.status = "processing"
                db.commit()
                _set_progress(item.id, 75, "Instagram is processing the video · إنستقرام يعالج الفيديو")
                _wait_container(client, item.container_id, sleep=sleep)
            return
        except GraphError as e:
            if last or not str(e).startswith("container ERROR"):
                raise
            activity.log(db, "publishing_strategist", "Instagram could not use the large copy; sending a 1080 one", "warn", source="instagram_graph_api",
                         evidence={"publish_item": item.id, "reason": str(e)[:200]})
            db.commit()
            small, why = delivery.ensure_api_ready(source, get_config().sub("previews"), f"instagram_1080_{item.id}",
                                                   lambda pct, step: _set_progress(item.id, 1 + int(pct * 0.35), step))
            if why is None:
                raise                                              # it was not larger than that: another copy changes nothing
            path = small
        except (RuntimeError, OSError) as e:
            if isinstance(e, onelink.NoLink):
                raise
            raise GraphError(str(e)[:300], kind="error") from e


def publish_item(db: Session, item: PublishItem, *, agent_actions: set[str], client: GraphClient | None = None,
                 sleep=time.sleep) -> dict:
    asset = db.get(LocalAsset, item.asset_id)
    if not asset or not Path(asset.path).exists():
        item.status, item.error = "failed", "source file not available"
        return {"failed": item.error}
    upload_path = Path(asset.path)  # the original file, byte for byte (no re-encode)
    if item.preview_id:
        from ..models import EditPreview
        ep = db.get(EditPreview, item.preview_id)
        if not ep or ep.asset_id != asset.id or not ep.output_path or not Path(ep.output_path).exists():
            item.status, item.error = "failed", "the chosen cut is no longer available"
            return {"failed": item.error}
        upload_path = Path(ep.output_path)  # rendered at source quality (media.creative.quality_args)
    mode = settings.get(db, "publishing.mode")
    if item.mode == "restricted_autopilot":
        action = "publish_autopilot"
        bad = autopilot_violations(db, item, asset)
        if bad:
            item.error = "; ".join(bad)
            return {"blocked": bad}
    else:
        action = "publish_approved"
        if not item.approved_by_owner:
            return {"blocked": ["not approved by owner"]}
    if action not in agent_actions:
        raise policy.PolicyViolation("agent not permitted to publish")
    policy.require(db, action)
    if item.trial:
        policy.require(db, "publish_trial_reel")
        # Live test (17 Dec 2026): a Reel sent as Trial through the resumable upload was published to all followers.
        # Meta documents trial_params for the video_url flow only, so trials take that way (_publish_trial).
    if mode == "prepare_only":
        return {"blocked": ["prepare only"]}
    acct = active_account(db)
    client = client or client_for(db, acct)
    lim = client.publishing_limit(acct.ig_user_id)
    usage = (lim.get("data") or [{}])[0]
    if usage.get("quota_usage", 0) >= (usage.get("config") or {}).get("quota_total", 50):
        item.error = "Instagram 24h publishing quota reached"
        return {"blocked": [item.error]}
    if asset.kind == "photo":
        return _publish_photos(db, item, client, acct, sleep)
    if item.trial:
        return _publish_trial(db, item, asset, upload_path, client, acct, sleep)
    data = {"media_type": "REELS", "upload_type": "resumable", "caption": item.caption, "share_to_feed": "true"}
    if item.cover_offset_ms is not None:
        data["thumb_offset"] = item.cover_offset_ms
    if item.is_ai_generated:
        data["is_ai_generated"] = "true"
    if item.collaborators:  # Collab invites (Instagram allows up to 3); each person accepts in their app
        data["collaborators"] = json.dumps([c.lstrip("@") for c in item.collaborators][:3])
    if item.thumb_offset_ms is not None:  # cover frame chosen in the studio
        data["thumb_offset"] = str(int(item.thumb_offset_ms))
    if item.user_tags:
        data["user_tags"] = json.dumps([{"username": u.lstrip("@")} for u in item.user_tags][:20])
    item.status = "uploading"
    db.flush()
    from . import onelink
    try:
        from ..config import get_config
        from ..media import delivery
        try:
            upload_path, why = delivery.ensure_api_ready(
                upload_path, get_config().sub("previews"), f"instagram_ready_{item.id}",
                lambda pct, step: _set_progress(item.id, 1 + int(pct * 0.19), step),
                portrait=delivery.MAX_WIDTH)                       # his words, 24 Dec 2026: the largest size; 1920 is the widest Meta's API takes
        except (RuntimeError, OSError) as e:
            raise GraphError(str(e), kind="error") from e
        if why:
            activity.log(db, "publishing_strategist", "Made an Instagram-ready copy for upload", "ok",
                         source="ffmpeg", evidence={"asset": asset.filename, "reason": why,
                                                    "note": "the original file is untouched"})
        _set_progress(item.id, 20, "preparing the upload · نجهز الرفع")
        try:
            _send_file(db, client, acct.ig_user_id, item, data, upload_path)
            item.status = "processing"
            db.flush()
            _set_progress(item.id, 75, "Instagram is processing the video · إنستقرام يعالج الفيديو")
            _wait_container(client, item.container_id, sleep=sleep, on_tick=lambda t: _set_progress(
                item.id, 75 + int(min(t, 300) / 300 * 19), "Instagram is processing the video · إنستقرام يعالج الفيديو"))
        except GraphError as e:
            if e.status != 400 or "processing failed" not in str(e).lower():
                raise
            activity.log(db, "publishing_strategist", "Instagram refused the direct upload; it fetches the file from a link instead", "warn",
                         source="instagram_graph_api", evidence={"publish_item": item.id, "reason": str(e)[:200]})
            _by_link(db, client, acct.ig_user_id, item, data, upload_path, Path(asset.path) if not item.preview_id else upload_path, sleep)
        _set_progress(item.id, 95, "publishing · ننشر")
        pub = client.post(f"{acct.ig_user_id}/media_publish", creation_id=item.container_id)
    except onelink.NoLink as e:
        return _later(db, item, e)
    finally:
        PROGRESS.pop(item.id, None)
    item.published_ig_media_id = str(pub.get("id"))
    item.status = "published"
    item.error = None  # an earlier failed attempt must not stay on a published item
    asset.published_media_id = None  # linked once the sync imports the new media
    set_cap(db, "publishing", "authorized", "published successfully")
    activity.log(db, "publishing_strategist", "Reel published", "ok",
                 source="instagram_graph_api", external_write=True,
                 evidence={"asset": asset.filename, "ig_media_id": item.published_ig_media_id, "mode": item.mode})
    activity.notify(db, "published", "Reel published", asset.filename, level="info", ref={"publish_item": item.id})
    return {"published": item.published_ig_media_id}


def _later(db: Session, item: PublishItem, e: Exception) -> dict:
    if utcnow() - (item.scheduled_for or utcnow()) > timedelta(hours=6):
        raise GraphError(str(e)[:300], kind="error") from e
    from ..jobs.core import enqueue
    item.status, item.error = "pending", f"waiting for the link: {e}"[:300]
    at = utcnow() + timedelta(minutes=20)
    enqueue(db, "publish_execute", {}, priority=6, dedupe_key=f"publish_execute:retry:{item.id}:{at:%H%M}", run_after=at, trigger="schedule")
    return {"blocked": [item.error]}


def _publish_photos(db: Session, item: PublishItem, client: GraphClient, acct, sleep) -> dict:
    """The pictures he approved as one post. Instagram fetches them from a short-lived public address: Meta has no upload for pictures."""
    from ..studio import photos
    from . import onelink
    files = photos.chosen(item)
    if not files or not all(f.is_file() for f in files):
        item.status, item.error = "failed", "the approved pictures are not available"
        return {"failed": item.error}
    item.status, me = "uploading", f"{acct.ig_user_id}/media"
    db.commit()                                                    # no write lock while the tunnel starts
    try:
        _set_progress(item.id, 5, "preparing the pictures · نجهز الصور")
        with onelink.public(files[0], more=tuple(files[1:])) as url:
            one, ids = len(files) == 1, []
            for i in range(len(files)):
                c = client.post(me, image_url=onelink.beside(url, i), **({"caption": item.caption} if one else {"is_carousel_item": "true"}))
                _wait_container(client, str(c["id"]), timeout_s=300, sleep=sleep)
                ids.append(str(c["id"]))
                _set_progress(item.id, 20 + int(60 * len(ids) / len(files)), f"sending the pictures · نرفع الصور ({len(ids)}/{len(files)})")
        item.container_id = ids[0] if one else str(client.post(me, media_type="CAROUSEL", children=",".join(ids), caption=item.caption)["id"])
        item.status = "processing"
        db.commit()
        _wait_container(client, item.container_id, timeout_s=300, sleep=sleep)
        _set_progress(item.id, 95, "publishing · ننشر")
        try:
            pub = client.post(f"{acct.ig_user_id}/media_publish", creation_id=item.container_id)
        except GraphError as e:
            if e.kind in ("network", "transient"):                 # it may be up although the answer was lost: he looks before it is ever sent again
                try:
                    up = client.get(item.container_id, fields="status_code").get("status_code") == "PUBLISHED"
                except GraphError:
                    up = None
                if up is not False:
                    raise GraphError("Instagram did not confirm the post. Look at your profile before approving it again · شوف حسابك قبل توافق عليه مرة ثانية", kind="error") from e
            raise
    except onelink.NoLink as e:
        return _later(db, item, e)
    except (RuntimeError, OSError) as e:
        raise GraphError(str(e)[:300], kind="error") from e
    finally:
        PROGRESS.pop(item.id, None)
    item.published_ig_media_id, item.status, item.error = str(pub.get("id")), "published", None
    db.commit()
    activity.log(db, "publishing_strategist", "Photo post published", "ok", source="instagram_graph_api", external_write=True,
                 evidence={"ig_media_id": item.published_ig_media_id, "pictures": len(files)})
    activity.notify(db, "published", "Photo post published · نزل بوست الصور", item.caption.split("\n")[0][:100], level="info", ref={"publish_item": item.id})
    return {"published": item.published_ig_media_id, "pictures": len(files)}


def _publish_trial(db: Session, item: PublishItem, asset: LocalAsset, path: Path, client: GraphClient, acct, sleep) -> dict:
    """Instagram fetches the one file from a short-lived public address (ig/onelink.py). Collab partners are not possible on trials."""
    from ..config import get_config
    from ..media import delivery
    from . import onelink
    item.status = "uploading"
    db.commit()                                                    # no write lock while the tunnel starts
    try:
        path, _why = delivery.ensure_api_ready(path, get_config().sub("previews"), f"instagram_ready_{item.id}",
                                               lambda pct, step: _set_progress(item.id, 1 + int(pct * 0.19), step))
        with onelink.public(path) as url:
            data = {"media_type": "REELS", "video_url": url, "caption": item.caption,
                    "trial_params": {"graduation_strategy": item.trial_graduation or "MANUAL"}}
            if item.thumb_offset_ms is not None:
                data["thumb_offset"] = str(int(item.thumb_offset_ms))
            if item.is_ai_generated:
                data["is_ai_generated"] = "true"
            c = client.post(f"{acct.ig_user_id}/media", **data)
            item.container_id, item.status = str(c["id"]), "processing"
            db.commit()
            _wait_container(client, item.container_id, sleep=sleep)
        pub = client.post(f"{acct.ig_user_id}/media_publish", creation_id=item.container_id)
    except onelink.NoLink as e:                                    # the free service is busy: nothing was sent, so try again later
        return _later(db, item, e)
    except (RuntimeError, OSError) as e:
        raise GraphError(str(e)[:300], kind="error") from e
    finally:
        PROGRESS.pop(item.id, None)
    item.published_ig_media_id, item.status, item.error = str(pub.get("id")), "published", None
    db.commit()
    # Meta has no "is trial" field; a trial is not on the profile feed. Anything else counts as not confirmed.
    feed = None
    for _ in range(3):
        try:
            feed = client.get(item.published_ig_media_id, fields="is_shared_to_feed").get("is_shared_to_feed")
        except GraphError:
            pass
        if feed is not None:
            break
        sleep(10)
    activity.log(db, "publishing_strategist", "Trial Reel published", "ok" if feed is False else "warn", source="instagram_graph_api", external_write=True,
                 evidence={"asset": asset.filename, "ig_media_id": item.published_ig_media_id, "is_shared_to_feed": feed})
    if feed is False:
        set_cap(db, "trial_reels", "authorized", "trial reel published")
    else:
        from ..studio import trials
        trials.seen_by_everyone(db, item)
    return {"published": item.published_ig_media_id, "trial": feed is False}


def due_items(db: Session) -> list[PublishItem]:
    now = utcnow()
    return (db.query(PublishItem).filter(PublishItem.status == "pending",
                                         (PublishItem.scheduled_for.is_(None)) | (PublishItem.scheduled_for <= now))
            .order_by(PublishItem.scheduled_for).limit(3).all())
