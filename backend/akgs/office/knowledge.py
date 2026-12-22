"""Finding what matters in everything he said, decided and posted, by meaning and not only by word. Vectors are made on this computer (CPU)
and kept in his database; each text is processed once. Also: learning about him from his own chat messages, with his words as the proof."""
from __future__ import annotations

import hashlib
import re

import numpy as np
from sqlalchemy.orm import Session

from .. import activity, settings
from ..ai import local
from ..ai import router as ai
from ..models import ChatMessage, Media
from . import memory
from .models import Decision, Memory, Proposal, Vector, ensure

LABEL = {"memory": "ذاكرة", "chat": "كلامه", "decision": "قراره", "proposal": "اقتراح", "reel": "ريل"}


def _texts(db: Session) -> dict[str, str]:
    out = {f"memory:{m.id}": m.statement for m in db.query(Memory).filter(Memory.active.is_(True))}
    for m in db.query(ChatMessage).filter(ChatMessage.text != "").order_by(ChatMessage.id.desc()).limit(3000):
        if len(m.text) > 12:
            out[f"chat:{m.id}"] = ("علي: " if m.role == "user" else "المساعد: ") + m.text[:900]
    for d in db.query(Decision).order_by(Decision.id.desc()).limit(2000):
        about = (d.features or {}).get("title") or (d.features or {}).get("car") or d.kind
        out[f"decision:{d.id}"] = f"{'رفض' if d.verdict == 'rejected' else 'وافق على'} {about}" + (f"، السبب: {memory.NOTES.get(d.note, d.note)}" if d.note else "")
    for p in db.query(Proposal).filter(Proposal.status.in_(("done", "rejected", "pending"))).order_by(Proposal.id.desc()).limit(1000):
        out[f"proposal:{p.id}"] = f"{p.title}. {p.body[:500]}"
    for m in db.query(Media).filter(Media.is_story.is_(False)).order_by(Media.timestamp.desc()).limit(1500):
        if (m.caption or "").strip():
            out[f"reel:{m.id}"] = m.caption.split("#")[0].strip()[:400]
    return out


def index(db: Session, limit: int = 400) -> dict:
    """Only new or changed texts are processed."""
    ensure(db)
    texts = _texts(db)
    have = dict(db.query(Vector.ref, Vector.sha).all())
    sha = {r: hashlib.sha256(t.encode()).hexdigest()[:16] for r, t in texts.items()}
    gone = [r for r in have if r not in texts]
    for i in range(0, len(gone), 400):
        db.query(Vector).filter(Vector.ref.in_(gone[i:i + 400])).delete(synchronize_session=False)
    todo = [r for r in texts if have.get(r) != sha[r]]
    n = 0
    for i in range(0, min(limit, len(todo)), 32):
        refs = todo[i:i + 32]
        db.commit()
        vs = local.embed(db, [texts[r] for r in refs])
        if vs is None:
            return {"indexed": n, "left": len(todo) - n, "waiting": "the memory model is not installed yet"}
        db.query(Vector).filter(Vector.ref.in_(refs)).delete(synchronize_session=False)
        for r, v in zip(refs, vs, strict=True):
            a = np.asarray(v, np.float32)
            db.add(Vector(ref=r, sha=sha[r], text=texts[r], vec=(a / (np.linalg.norm(a) or 1)).tobytes()))
        db.flush()
        n += len(refs)
    return {"indexed": n, "left": len(todo) - n}


def search(db: Session, query: str, k: int = 8, kinds: tuple[str, ...] = (), skip: set[str] = frozenset()) -> list[dict]:
    """By meaning when the memory model is there, by words when it is not."""
    ensure(db)
    if not query.strip():
        return []
    q = local.embed(db, [query]) if db.query(Vector.id).first() else None
    if q:
        rows = [r for r in db.query(Vector.ref, Vector.text, Vector.vec) if r.ref not in skip and (not kinds or r.ref.split(":")[0] in kinds)]
        a = np.asarray(q[0], np.float32)
        a /= np.linalg.norm(a) or 1
        rows = [r for r in rows if len(r.vec) == a.nbytes]
        if rows:
            s = np.stack([np.frombuffer(r.vec, np.float32) for r in rows]) @ a
            return [{"kind": rows[i].ref.split(":")[0], "ref": rows[i].ref, "text": rows[i].text, "score": round(float(s[i]), 3)} for i in np.argsort(-s)[:k] if s[i] > 0.3]
    words = {w for w in re.findall(r"\w{3,}", query.lower())}
    hits = [(len(words & set(re.findall(r"\w{3,}", t.lower()))), r, t) for r, t in _texts(db).items() if r not in skip and (not kinds or r.split(":")[0] in kinds)]
    return [{"kind": r.split(":")[0], "ref": r, "text": t, "score": n} for n, r, t in sorted(hits, reverse=True)[:k] if n]


# --------------------------------------------------------------------------- getting to know him
K_READ = "office.talk_read"
SCHEMA = {"type": "object", "properties": {"facts": {"type": "array", "items": {"type": "object", "properties": {
    "topic": {"type": "string", "enum": ["person", "style", "content", "caption", "business", "rule"]}, "fact": {"type": "string"}, "quote": {"type": "string"}},
    "required": ["topic", "fact", "quote"], "additionalProperties": False}}}, "required": ["facts"], "additionalProperties": False}
SYSTEM = ("Read what Ali, a car filmmaker in Bahrain, wrote to his assistant. Extract only lasting facts about him: what he likes or refuses, how he wants things done, goals, "
          "standing rules. Not one-time tasks, not moods, not guesses, nothing about health, religion, politics, family matters or money amounts. `fact`: one short Arabic sentence "
          "that starts with the verb (يحب، يرفض، يبي ...). `quote`: the exact words of his that prove it, copied letter by letter. No lasting fact -> empty list. At most 4.")


def learn_from_talk(db: Session, minimum: int = 3) -> dict:
    """A fact is kept only when its quote really stands in his own message."""
    since = int(settings.get(db, K_READ) or 0)
    ms = db.query(ChatMessage).filter(ChatMessage.role == "user", ChatMessage.id > since).order_by(ChatMessage.id).limit(25).all()
    if len(ms) < minimum:
        return {"learned": 0, "waiting": "not enough new messages"}
    if not ai.available(db, "summarization"):
        return {"learned": 0, "waiting": "no local model yet"}
    said, last = "\n".join(f"- {m.text[:800]}" for m in ms), ms[-1].id
    db.commit()
    r = ai.call(db, agent="memory_keeper", purpose="summarization", system=SYSTEM, user=said, schema=SCHEMA, max_tokens=700, cache=False)
    flat, n, refused = memory._norm(said), 0, 0
    for f in (r.data.get("facts") or [])[:4]:
        q = memory._norm(str(f.get("quote") or ""))
        if len(q) < 8 or q not in flat:
            refused += 1
            continue
        n += bool(memory.remember(db, str(f.get("topic")), str(f.get("fact")), source="chat", evidence={"quote": str(f["quote"])[:200]}))
    settings.set_(db, K_READ, last)
    activity.log(db, "memory_keeper", "Read his messages", "ok", source=f"{r.provider}:{r.model}", result=f"{n} new fact(s), {refused} without proof dropped", evidence={"messages": len(ms)})
    return {"learned": n, "refused": refused}
