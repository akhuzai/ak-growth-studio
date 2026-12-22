"""His originals: the iCloud album he shared for this (22 Dec 2026), 4K files that are far better than Instagram's copies.

The album is open to everybody who has its link, so nothing is signed in to. The link itself stays in his settings (media.album),
never in this code. How the files are used, so his disk stays free:
  * look_through() takes Apple's small copy of every video once, measures it, and deletes it. By the sound (studio/dupes.py) it finds
    which of his Reels each video became. A video that is not among his Reels is "new": his followers never saw it;
  * original() fetches ONE original when an edit is made from it and deletes it as soon as the edit is finished.
Nothing is ever written to or removed from the album. When iCloud does not answer, edits are made from Instagram's copy as before."""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx
from sqlalchemy.orm import Session

from .. import activity, settings
from ..config import get_config
from ..media import probe as P
from ..models import Media, utcnow
from . import dupes, moments

K_ALBUM = "media.album"
RESOLVE = "https://ckdatabasews.icloud.com/database/1/com.apple.photos.cloud/production/public/records/resolve"
HEAD = {"Content-Type": "text/plain", "Origin": "https://photos.icloud.com", "Referer": "https://photos.icloud.com/"}
MIN_FREE = 25 * 10**9          # always left free on his disk
MAX_FILE = 6 * 10**9
MIN_S, MAX_S = 12.0, 90.0      # new videos that can be shown whole; under 12 s the sound cannot be compared
SAME_LEN_S = 0.25
LIST_EVERY_H = 6
TRANSPORT = None               # tests put a mocked iCloud here
_LIVE: dict = {"at": 0.0, "guid": None, "urls": {}}


class NoAlbum(Exception):
    """No album, or iCloud did not give it right now."""


class Unusable(NoAlbum):
    """This one file cannot be used; the others can."""


# --------------------------------------------------------------------------- what is known about the album
def _dir() -> Path:
    d = get_config().sub("studio") / "album"
    d.mkdir(parents=True, exist_ok=True)
    return d


def load() -> dict:
    try:
        return json.loads((_dir() / "album.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {"items": {}}


def _save(data: dict) -> None:
    f = _dir() / "album.json"
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    os.replace(tmp, f)


def guid(db: Session) -> str | None:
    m = re.search(r"(?:/album/|/photos/|^)([A-Za-z0-9_-]{15,40})/?(?:[?#].*)?$", str(settings.get(db, K_ALBUM) or "").strip())
    return m.group(1) if m else None


# --------------------------------------------------------------------------- iCloud
def _apple(url: str, *hosts: str) -> str:
    u = urlsplit(url)
    if u.scheme != "https" or not any((u.hostname or "").endswith(h) for h in hosts):
        raise NoAlbum("iCloud gave an address that is not Apple's")
    return url


def _post(http: httpx.Client, url: str, body: dict) -> dict:
    try:
        r = http.post(url, content=json.dumps(body), headers=HEAD)
        if r.status_code != 200:
            raise NoAlbum(f"iCloud answered {r.status_code}")
        return r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise NoAlbum(f"iCloud did not answer ({type(e).__name__})") from e


def _val(f: dict, k: str):
    return (f.get(k) or {}).get("value")


def _name(f: dict) -> str:
    try:
        return base64.b64decode(_val(f, "filenameEnc") or "").decode("utf-8")
    except ValueError:
        return ""


def _read(g: str) -> dict[str, dict]:
    """Every video of the album: {id: {name, seconds, day, size, width, height}}; the download addresses go to _LIVE."""
    items, urls = {}, {}
    with httpx.Client(timeout=60, transport=TRANSPORT) as http:
        res = (_post(http, RESOLVE + "?remapEnums=true&getCurrentSyncToken=true", {"shortGUIDs": [{"value": g}]}).get("results") or [{}])[0]
        a = res.get("anonymousPublicAccess") or {}
        if not a.get("token") or not a.get("databasePartition"):
            raise NoAlbum("the album is not open to everybody with the link")
        base = _apple(a["databasePartition"], ".icloud.com").rstrip("/")
        url = (f"{base}/database/1/com.apple.photos.cloud/production/shared/records/query?remapEnums=true&getCurrentSyncToken=true"
               f"&sharing_url_key={g}&publicAccessAuthToken={quote(a['token'], safe='')}")
        rank = 0
        for _ in range(100):
            recs = _post(http, url, {"query": {"recordType": "CPLAssetAndMasterByAssetDateWithoutHiddenOrDeleted", "filterBy": [
                {"fieldName": "startRank", "comparator": "EQUALS", "fieldValue": {"type": "INT64", "value": rank}},
                {"fieldName": "direction", "comparator": "EQUALS", "fieldValue": {"type": "STRING", "value": "ASCENDING"}}]},
                "resultsLimit": 100, "zoneID": res["zoneID"]}).get("records") or []
            assets = [r for r in recs if r.get("recordType") == "CPLAsset"]
            master = {r["recordName"]: r.get("fields") or {} for r in recs if r.get("recordType") == "CPLMaster"}
            if not assets:
                break
            for r in assets:
                f = r.get("fields") or {}
                m = master.get((_val(f, "masterRef") or {}).get("recordName")) or {}
                big, small = _val(m, "resOriginalRes") or {}, _val(m, "resVidSmallRes") or _val(m, "resVidMedRes") or {}
                if not _val(f, "duration") or not big.get("downloadURL") or not small.get("downloadURL"):
                    continue                                       # a photo, or still uploading from his phone
                rid = re.sub(r"[^A-Za-z0-9-]", "", r["recordName"])
                items[rid] = {"name": _name(m), "seconds": round(_val(f, "duration") / 1000, 2), "size": int(big.get("size") or 0),
                              "day": datetime.utcfromtimestamp((_val(f, "assetDate") or 0) / 1000).date().isoformat(),
                              "width": _val(m, "resOriginalWidth"), "height": _val(m, "resOriginalHeight")}
                urls[rid] = {"original": (big["downloadURL"], int(big.get("size") or 0)), "small": (small["downloadURL"], int(small.get("size") or 0))}
            rank += len(assets)
    if not items:
        raise NoAlbum("the album has no videos")
    _LIVE.update(at=time.time(), guid=g, urls=urls)
    return items


def refresh(db: Session, *, force: bool = False) -> dict:
    """The list of the album; what was already measured is kept."""
    g = guid(db)
    if not g:
        raise NoAlbum("no album link")
    data = load()
    if not force and data.get("guid") == g and data.get("at", "") > (utcnow() - timedelta(hours=LIST_EVERY_H)).isoformat():
        return data
    fresh = _read(g)
    old = data.get("items") or {}
    data = {"guid": g, "at": utcnow().isoformat(timespec="seconds"), "items": {k: {**(old.get(k) or {}), **v} for k, v in fresh.items()}}
    _save(data)
    return data


def _fetch(db: Session, rid: str, kind: str, dst: Path) -> Path:
    for again in (False, True):
        if again or _LIVE["guid"] != guid(db) or time.time() - _LIVE["at"] > 1800 or rid not in _LIVE["urls"]:
            _read(guid(db) or "")
        if rid not in _LIVE["urls"]:
            raise Unusable("this video is no longer in the album")
        url, size = _LIVE["urls"][rid][kind]
        if size > MAX_FILE or shutil.disk_usage(dst.parent).free < size + MIN_FREE:
            raise NoAlbum("not enough free space on the disk") if size <= MAX_FILE else Unusable("the file is too large")
        tmp = dst.with_suffix(".part")
        try:
            with httpx.Client(timeout=120, transport=TRANSPORT) as http, http.stream("GET", _apple(url.replace("${f}", "video.mp4"), ".icloud-content.com")) as r:
                if r.status_code in (401, 403, 404, 410) and not again:
                    continue                                       # the address was too old: ask for a new one, once
                if r.status_code != 200:
                    raise NoAlbum(f"iCloud answered {r.status_code}")
                n = 0
                with tmp.open("wb") as f:
                    for chunk in r.iter_bytes(1 << 20):
                        n += len(chunk)
                        if n > MAX_FILE:
                            raise NoAlbum("the file is larger than iCloud said")
                        f.write(chunk)
            if size and n != size:
                raise NoAlbum("the download was cut off")
            os.replace(tmp, dst)
            return dst
        except (httpx.HTTPError, OSError) as e:
            raise NoAlbum(f"the download stopped ({type(e).__name__})") from e
        finally:
            tmp.unlink(missing_ok=True)
    raise NoAlbum("iCloud did not give the file")


def sweep() -> int:
    """Video files a closed app left behind."""
    n = 0
    for f in _dir().glob("*"):
        if f.suffix in (".mp4", ".part") and time.time() - f.stat().st_mtime > 3 * 3600:
            f.unlink(missing_ok=True)
            n += 1
    return n


@contextmanager
def original(db: Session, rid: str):
    """The 4K file for as long as one edit is made from it."""
    dst = _dir() / f"{rid}.mp4"
    try:
        _fetch(db, rid, "original", dst)
        v = next((s for s in P.ffprobe(dst).get("streams") or [] if s.get("codec_type") == "video"), {})
        if v.get("color_transfer") in ("arib-std-b67", "smpte2084"):   # would look grey and washed out after a plain conversion
            raise Unusable("the original is an HDR file")
        yield dst
    finally:
        dst.unlink(missing_ok=True)


# --------------------------------------------------------------------------- which Reel is it?
def _seconds(m: Media) -> float | None:
    f = m.features or {}
    return (f.get("moments") or {}).get("duration") or (f.get("probe") or {}).get("duration")


def match(it: dict, curve: list | None, rows: list[Media]) -> dict:
    """{'reel': id|None, 'same_cut': bool, 'state': 'posted'|'new'|'unsure'}. In doubt it is never called new."""
    best, sec = None, 0.0
    for m in rows:
        c = dupes.curve_of(m)
        s = dupes.shared_seconds(curve, c) if curve and c else 0.0
        if s > sec:
            best, sec = m, s
    if best is not None:
        d = _seconds(best)
        return {"reel": best.id, "shared": sec, "state": "posted",
                "same_cut": bool(d and abs(d - it["seconds"]) <= SAME_LEN_S and sec >= 0.8 * it["seconds"] - 2)}
    if not curve or it["seconds"] < MIN_S:
        return {"reel": None, "state": "unsure", "same_cut": False}
    # posted with a song over it: the sound says nothing, but the length is the same and it was near in time (or has no sound to compare)
    day = datetime.fromisoformat(it["day"])
    if any((d := _seconds(m)) and abs(d - it["seconds"]) <= 0.15 and (not dupes.curve_of(m) or (m.audio_type or "").upper() == "MUSIC"
           or (m.timestamp and -3 <= (m.timestamp - day).days <= 21)) for m in rows):
        return {"reel": None, "state": "unsure", "same_cut": False}
    return {"reel": None, "state": "new", "same_cut": False}


def look_through(db: Session, *, seconds: float = 480, limit: int = 60) -> dict:
    """Measure album videos that were not measured yet, the newest first."""
    if not guid(db):
        return {"skipped": "no album link"}
    sweep()
    data = refresh(db)
    db.commit()
    todo = [k for k, v in sorted(data["items"].items(), key=lambda x: x[1]["day"], reverse=True)
            if not v.get("state") and (v.get("failed_at") or "") < (utcnow() - timedelta(hours=12)).isoformat()]
    rows, end, done = dupes._library(db), time.time() + seconds, 0
    for rid in todo[:limit]:
        if time.time() > end:
            break
        it, tmp = data["items"][rid], _dir() / f"small-{rid}.mp4"
        try:
            _fetch(db, rid, "small", tmp)
            entry = moments.analyze_file(tmp)
            curve = (entry.get("loudness_db_025") if entry.get("has_audio") else None) or None
            it.update(match(it, curve, rows))
            it["curve"] = [round(float(x), 1) for x in curve[:2400]] if curve else None
            if it["state"] == "new":
                (_dir() / f"{rid}.json").write_text(json.dumps(entry, ensure_ascii=False), "utf-8")
            it.pop("failed_at", None)
            done += 1
        except NoAlbum as e:
            it["failed_at"], it["error"] = utcnow().isoformat(timespec="seconds"), str(e)[:200]
            if "answered" in str(e) or "did not answer" in str(e):
                _save(data)
                raise
        except Exception as e:  # noqa: BLE001 - one unreadable file must not stop the others
            it["failed_at"], it["error"] = utcnow().isoformat(timespec="seconds"), f"{type(e).__name__}: {e}"[:200]
        finally:
            tmp.unlink(missing_ok=True)
        _save(data)
    st = [v.get("state") for v in data["items"].values()]
    out = {"measured": done, "videos": len(st), "posted": st.count("posted"), "new": st.count("new"), "unsure": st.count("unsure"), "left": st.count(None)}
    if done:
        activity.log(db, "editor", "Looked through the iCloud album", "ok", result=f"{out['posted']} already posted, {out['new']} new, {out['left']} left", evidence=out)
    return out


# --------------------------------------------------------------------------- for the editors
def for_reel(m: Media) -> str | None:
    """The original of exactly this Reel (same take, same length), the largest file when there are several."""
    hits = [(v["size"], k) for k, v in load()["items"].items() if v.get("reel") == m.id and v.get("same_cut")]
    return max(hits)[1] if hits else None


@contextmanager
def best_file(db: Session, m: Media, path: Path):
    """(file, 'icloud_original' | '') - his 4K original for the time of the edit, else the file that is there already."""
    rid = for_reel(m) if guid(db) else None
    cm = original(db, rid) if rid else None
    try:
        f = cm.__enter__() if cm else None
    except NoAlbum as e:
        activity.log(db, "editor", "The iCloud original did not come, using Instagram's copy", "warn", result=str(e)[:200])
        db.commit()
        cm = f = None
    try:
        yield (f, "icloud_original") if f else (path, "")
    finally:
        if cm:
            cm.__exit__(None, None, None)


def entry_of(rid: str) -> dict:
    return json.loads((_dir() / f"{rid}.json").read_text("utf-8"))


def unseen(db: Session, used: set[str], rows: list[Media]) -> list[tuple[str, dict]]:
    """Videos his followers never saw, the newest first; one per take, none that is already in an edit or went up meanwhile."""
    if not guid(db):
        return []
    items = load()["items"]
    out: list[tuple[str, dict]] = []
    taken = [items[r].get("curve") for r in used if r in items and items[r].get("curve")]
    recent = [c for m in rows if m.timestamp and m.timestamp > utcnow() - timedelta(days=45) and (c := dupes.curve_of(m))]
    for rid, it in sorted(items.items(), key=lambda x: (x[1]["day"], x[1]["size"]), reverse=True):
        if (it.get("state") != "new" or rid in used or it.get("refused") or not MIN_S <= it["seconds"] <= MAX_S
                or (it.get("width") or 0) > (it.get("height") or 1) or not (_dir() / f"{rid}.json").is_file()):
            continue
        if any(dupes.shared_seconds(it["curve"], c) for c in (*taken, *recent)):
            continue
        taken.append(it["curve"])
        out.append((rid, it))
    return out


def refuse(rid: str, why: str) -> None:
    data = load()
    if rid in data["items"]:
        data["items"][rid]["refused"] = why[:200]
        _save(data)


def status(db: Session) -> dict:
    data = load()
    st = [v.get("state") for v in data["items"].values()]
    return {"connected": bool(guid(db)), "at": data.get("at"), "videos": len(st), "posted": st.count("posted"), "new": st.count("new"),
            "unsure": st.count("unsure"), "left": st.count(None), "same_cut": sum(1 for v in data["items"].values() if v.get("same_cut")),
            "error": next((v["error"] for v in data["items"].values() if v.get("failed_at")), None)}
