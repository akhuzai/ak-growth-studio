"""Titles of his YouTube videos in the viewers' languages (videos.localizations). The idea comes from VideoLingo; his videos have no speech,
so only the title needs it. Translated by the AI on his computer, checked by code, shown to him, written only after he approves.
The original title and description are never changed."""
from __future__ import annotations

import json
import re

from sqlalchemy.orm import Session

from .. import activity, settings
from ..ai import router as ai
from . import inventory, youtube
from .core import PublishError

LANGS = {"ar": "Arabic", "es": "Spanish", "de": "German", "fr": "French", "ja": "Japanese"}
K_DONE = "crosspost.youtube.localized"           # {video_id: iso time}
PER_ROUND = 5                                    # few enough to really read before pressing Approve
SCRIPT = {"ar": re.compile(r"[\u0600-\u06ff]"), "ja": re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")}
EMOJI = re.compile(r"[\U0001F000-\U0001FAFF\u2600-\u27BF]")
SCHEMA = {"type": "object", "properties": {"titles": {"type": "object", "properties": {k: {"type": "string"} for k in LANGS}, "required": list(LANGS), "additionalProperties": False}},
          "required": ["titles"], "additionalProperties": False}
SYSTEM = ("Translate the title of a car video for YouTube into " + ", ".join(f"{v} ({k})" for k, v in LANGS.items()) + ". Short and natural, the way car fans in that language write. "
          "Copy car makes and models, @names, numbers, units and emoji exactly as they are. Add nothing that is not in the title.")


def keep_words(title: str) -> set[str]:
    """What must survive the translation: names with digits or in capitals (GT3, RS, R35), @names and numbers."""
    from ..studio.daily import brand_of
    words = re.findall(r"@?[A-Za-z0-9][A-Za-z0-9._-]*", title)
    return {w.lower() for w in words if w[0] == "@" or any(ch.isdigit() for ch in w) or (len(w) >= 2 and w.isupper()) or brand_of(w)}


def fits(out: str) -> bool:
    """YouTube's own limits for a title."""
    return bool(out.strip()) and len(out) <= 100 and not re.search(r"[<>\n]", out)


def check(lang: str, title: str, out: str) -> str | None:
    """Why this translation is not good enough, or None."""
    low = out.lower()
    if not fits(out):
        return "length or characters"
    lost = [w for w in keep_words(title) if w not in low]
    if lost:
        return f"lost {lost[:3]}"
    if set(re.findall(r"\d+", out)) - set(re.findall(r"\d+", title)):
        return "a number that is not in the title"
    if {e for e in EMOJI.findall(out)} - {e for e in EMOJI.findall(title)}:
        return "added emoji"
    if lang in SCRIPT and not SCRIPT[lang].search(out):
        return "not in this language"
    return "not translated" if lang not in SCRIPT and out.strip().lower() == title.strip().lower() else None


def candidates(db: Session) -> list[dict]:
    done = settings.get(db, K_DONE) or {}
    vs = [v for v in inventory.load().get("videos") or [] if v.get("privacy") == "public" and v.get("id") not in done and not v.get("raw_title")
          and re.search(r"[A-Za-z]{3}", v.get("title") or "") and not SCRIPT["ar"].search(v.get("title") or "")]
    return sorted(vs, key=lambda v: -(v.get("views") or 0))


def prepare(db: Session) -> dict:
    """One proposal at a time: the most watched videos that have no translated title yet."""
    from ..office import research
    from ..office.models import Proposal, ensure
    ensure(db)
    if not youtube.connected(db) or not youtube.can_edit(db):
        return {"prepared": 0, "waiting": "YouTube is not connected for editing"}
    if db.query(Proposal.id).filter(Proposal.kind == "languages", Proposal.status.in_(("new", "pending"))).first():
        return {"prepared": 0, "waiting": "his decision on the last one"}
    if not ai.available(db, "caption"):
        return {"prepared": 0, "waiting": "no local model yet"}
    seen = {i["id"] for p in db.query(Proposal).filter_by(kind="languages") for i in (p.payload or {}).get("items", [])}
    items, refused = [], 0
    for v in [v for v in candidates(db) if v["id"] not in seen][:3 * PER_ROUND]:
        r = ai.call(db, agent="crossposter", purpose="caption", system=SYSTEM, user=json.dumps({"title": v["title"]}, ensure_ascii=False), schema=SCHEMA, max_tokens=500)
        got = {k: " ".join(str(t).split()) for k, t in (r.data.get("titles") or {}).items() if k in LANGS}
        good = {k: t for k, t in got.items() if check(k, v["title"], t) is None}
        refused += len(LANGS) - len(good)
        db.commit()
        if len(good) >= 3:
            items.append({"id": v["id"], "title": v["title"], "url": v["url"], "views": v.get("views"), "titles": good})
        if len(items) >= PER_ROUND:
            break
    if not items:
        return {"prepared": 0, "refused": refused}
    body = "العنوان الأصلي ما يتغير. اللي لغته من هذي يشوف العنوان بلغته.\n\n" + "\n\n".join(f"{i['title']}\n" + "\n".join(f"{k}: {t}" for k, t in i["titles"].items()) for i in items)
    p = research.propose(db, "languages", "crossposter", f"عناوين {len(items)} فيديوات يوتيوب بلغات ثانية", body, key="languages:" + items[0]["id"], payload={"items": items},
                         evidence={"views": sum(i["views"] or 0 for i in items)})
    return {"prepared": int(p is not None), "videos": len(items), "refused": refused}


def from_text(items: list[dict], body: str) -> list[dict]:
    """What he approved is what stands in the card: his own edits and deletions count."""
    out = {i["title"]: {**i, "titles": {}} for i in items}
    cur = None
    for ln in (x.strip() for x in body.splitlines()):
        m = re.match(r"^(" + "|".join(LANGS) + r"):\s*(.+)$", ln)
        if m and cur is not None:
            cur["titles"][m.group(1)] = m.group(2).strip()
        elif ln in out:
            cur = out[ln]
    return [i for i in out.values() if i["titles"]]


def write(db: Session, item: dict, transport=None) -> bool:
    """Adds the translations to one video. Reads it first and sends its own title, description and tags back unchanged."""
    vid = item["id"]
    got = youtube._get(db, "videos", {"part": "snippet,localizations", "id": vid}, transport).get("items") or []
    if not got:
        raise PublishError("the video is not on the channel any more", retry=False)
    sn = got[0]["snippet"]
    if sn.get("title") != item["title"]:
        raise PublishError("its title changed after the translation", retry=False)
    base = sn.get("defaultLanguage") or "en"
    loc = {**(got[0].get("localizations") or {})}
    new = {k: {"title": t, "description": sn.get("description") or ""} for k, t in item["titles"].items() if k != base and k not in loc and fits(t)}   # wording: what he approved
    if not new:
        return False
    keep = {"defaultAudioLanguage": sn["defaultAudioLanguage"]} if sn.get("defaultAudioLanguage") else {}      # a field left out is erased by YouTube
    body = {"id": vid, "snippet": {**keep, "title": sn["title"], "description": sn.get("description") or "", "tags": sn.get("tags") or [], "categoryId": sn.get("categoryId") or "2", "defaultLanguage": base},
            "localizations": {**loc, **new}}
    with youtube._http(transport) as http:
        r = http.put(f"{youtube.API}/videos", params={"part": "snippet,localizations"}, json=body, headers={"Authorization": f"Bearer {youtube.access_token(db, transport)}"})
    if r.status_code != 200:
        raise youtube._error(r)
    if set(new) - set(r.json().get("localizations") or {}):
        raise PublishError("YouTube did not keep the translations", retry=False)
    return True


def apply(db: Session, items: list[dict], transport=None) -> dict:
    """Runs only for a proposal that he approved."""
    from ..models import utcnow
    done, out = dict(settings.get(db, K_DONE) or {}), {"written": 0, "unchanged": 0, "failed": []}
    for i in items:
        if i["id"] in done:
            continue
        try:
            out["written" if write(db, i, transport) else "unchanged"] += 1
            done[i["id"]] = utcnow().isoformat(timespec="seconds")
            settings.set_(db, K_DONE, done)
            db.commit()                                             # a failure on the next one must not repeat this one
        except PublishError as e:
            out["failed"].append(f"{i['title'][:40]}: {e}")
    activity.log(db, "crossposter", "YouTube titles in more languages", "ok" if not out["failed"] else "warn", source="youtube", result=f"{out['written']} video(s)", evidence=out, external_write=True)
    return out
