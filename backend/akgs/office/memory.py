"""Lasting memory. Three ways in: he says it (chat / settings), he decides it (approve, reject, edit), or it is measured."""
from __future__ import annotations

import re
from collections import defaultdict
from difflib import SequenceMatcher

from sqlalchemy.orm import Session

from ..models import utcnow
from .models import Decision, Memory, ensure

TOPICS = ("person", "style", "content", "caption", "business", "rule", "market", "system", "team")
SOURCE_RANK = {"owner": 0, "chat": 1, "decision": 2, "measured": 3, "review": 4}
MAX_ACTIVE = 400
# what he said himself on 2026-12-22 while building this
SEED = [
    ("rule:instagram-real", "rule", "على الانستا بس لقطاته الحقيقية وصوتها الأصلي، نفس محتواه الموجود، بدون إعلانات ولا رسومات."),
    ("rule:instagram-approve", "rule", "ولا فيديو ينزل الانستا إلا بعد موافقته عليه هو نفسه."),
    ("rule:collab", "rule", "الكولابوريشن دايماً: drag_bah و drag973 و theghostmount."),
    ("rule:text", "rule", "الكتابة على الفيديو سطر واحد أول ثواني بس ويختفي، وما يطلع غيره. وهذا لليوتيوب."),
    ("rule:duplicates", "rule", "ما ينزل فيديو مكرر أبداً. تعديل جديد من لقطة قديمة مسموح بكابشن ثاني."),
    ("rule:money", "rule", "أدوات مجانية بس. أي صرف فلوس أو عقد أو تغيير إعدادات الحساب لازم موافقته."),
    ("style:talk", "style", "يبي الكلام معاه قصير وبسيط وباللهجة البحرينية، والشغل ينسوى بدون ما يكرر الطلب."),
    ("person:work", "person", "مصور سيارات من البحرين: دراغ، رولنق ريس، درفت وأوبن تراك في حلبة البحرين. كاميرات Insta360 وماونت Ghost Mount."),
    ("business:goal", "business", "هدفه: مشاهدات أكثر، وفلوس من يوتيوب ومن رعايات الشركات."),
]
SECRET = re.compile(r"password|passcode|api[_ -]?key|token|secret|\bcvv\b|\biban\b|كلمة السر|الباسورد|\b\d{12,19}\b", re.I)


def _norm(s: str) -> str:
    return re.sub(r"[\W_]+", " ", s.lower()).strip()


def seed(db: Session) -> None:
    ensure(db)
    if not db.query(Memory.id).first():
        for k, t, s in SEED:
            db.add(Memory(key=k, topic=t, statement=s, source="owner", evidence={"said": "2026-12-22"}))
        db.flush()


def remember(db: Session, topic: str, statement: str, *, source: str, key: str | None = None, evidence: dict | None = None) -> Memory | None:
    """One line. The same thing said again updates the line; a forgotten line is not brought back by a machine source."""
    ensure(db)
    statement = re.sub(r"\s+", " ", statement or "").strip()[:400]
    if len(statement) < 6 or SECRET.search(statement):
        return None
    topic = topic if topic in TOPICS else "content"
    row = db.query(Memory).filter_by(key=key).first() if key else None
    if row is None and not key:                                 # a keyed line is its own subject, however similar the words are
        n = _norm(statement)
        row = next((m for m in db.query(Memory).filter_by(topic=topic) if SequenceMatcher(None, n, _norm(m.statement)).ratio() > 0.88), None)
    if row is None:
        if db.query(Memory.id).filter(Memory.active.is_(True)).count() >= MAX_ACTIVE:
            old = (db.query(Memory).filter(Memory.active.is_(True), Memory.source.in_(("measured", "review")))
                   .order_by(Memory.updated_at).first())
            if old is None:
                return None
            old.active = False
        row = Memory(key=key or f"{topic}:{_norm(statement)[:150]}", topic=topic, statement=statement, source=source, evidence=evidence or {})
        if db.query(Memory.id).filter_by(key=row.key).first():
            return None
        db.add(row)
    else:
        if not row.active and source not in ("owner", "chat"):
            return None
        if SOURCE_RANK.get(source, 9) > SOURCE_RANK.get(row.source, 9):
            return row                                         # a measurement never overwrites his own words
        row.statement, row.source, row.evidence, row.active, row.updated_at = statement, source, evidence or {}, True, utcnow()
    db.flush()
    return row


def recall(db: Session, query: str = "", limit: int = 60) -> list[Memory]:
    """His rules always, then what matches the question, then the freshest."""
    seed(db)
    words = {w for w in _norm(query).split() if len(w) > 2}

    def rank(m: Memory):
        hit = len(words & set(_norm(m.statement).split()))
        return (m.topic not in ("rule", "style", "person"), -hit, SOURCE_RANK.get(m.source, 9), -m.updated_at.timestamp())
    return sorted(db.query(Memory).filter(Memory.active.is_(True), Memory.topic != "team"), key=rank)[:limit]


# --------------------------------------------------------------------------- decisions
def decide(db: Session, kind: str, ref: str, verdict: str, *, features: dict | None = None, changes: dict | None = None, note: str | None = None) -> None:
    ensure(db)
    db.add(Decision(kind=kind, ref=str(ref)[:80], verdict=verdict, features=features or {}, changes=changes or {}, note=(note or None) and note[:500]))
    db.flush()


def features_of(side: dict) -> dict:
    from ..studio.daily import brand_of
    src = side.get("sources") or []
    return {"car": side.get("car"), "brand": brand_of(side.get("car")), "series": side.get("series"),
            "kind": src[0].get("kind") if src else None, "duration": side.get("duration")}


def weight(db: Session, brand: str | None, kind: str | None) -> float:
    """How much he likes this sort of video, from his own decisions: 1 = unknown, 0.4..1.6."""
    ensure(db)
    w = 1.0
    for field, val in (("brand", brand), ("kind", kind)):
        if not val:
            continue
        ds = [d for d in db.query(Decision).filter(Decision.kind == "video") if (d.features or {}).get(field) == val
              and not (d.verdict == "rejected" and d.note in ("caption", "duplicate"))]      # those were not about the car
        good = sum(d.verdict != "rejected" for d in ds)
        w *= ((good + 1.5) / (len(ds) + 3)) / 0.5
    return max(0.4, min(1.6, w))


def own_lines(db: Session) -> list[str]:
    """First lines he wrote himself instead of ours, the car replaced by {c}. The next captions start from these."""
    ensure(db)
    out = []
    for d in db.query(Decision).filter(Decision.verdict == "edited").order_by(Decision.id.desc()).limit(100):
        ln = ((d.changes or {}).get("line") or {}).get("to")
        car = (d.features or {}).get("car")
        if ln:
            ln = re.sub(re.escape(car), "{c}", ln, flags=re.I) if car else ln
            if ln.count("{") <= 1 and "}" not in ln.replace("{c}", ""):
                out.append(ln)
    return list(dict.fromkeys(out))


NOTES = {"clip": "المقطع نفسه", "caption": "الكابشن", "car": "السيارة", "duplicate": "مكرر", "quality": "الجودة"}


def learn(db: Session) -> dict:
    """Turn his decisions into memory lines (at least three decisions behind each). Returns how many lines were written."""
    ensure(db)
    ds = db.query(Decision).filter(Decision.kind == "video").all()
    n = 0
    by = defaultdict(list)
    for d in ds:
        for f in ("brand", "kind"):
            if (d.features or {}).get(f):
                by[(f, d.features[f])].append(d)
    for (f, v), xs in by.items():
        good = sum(d.verdict != "rejected" for d in xs)
        if len(xs) >= 3 and (good / len(xs) >= 0.8 or good / len(xs) <= 0.34):
            like = good / len(xs) >= 0.8
            n += bool(remember(db, "content", f"{'يوافق غالباً على' if like else 'يرفض غالباً'} فيديوهات {v} ({good} موافقة من {len(xs)}).",
                               source="decision", key=f"decision:{f}:{v}", evidence={"approved": good, "of": len(xs)}))
    why = defaultdict(int)
    for d in ds:
        if d.verdict == "rejected" and d.note:
            why[d.note] += 1
    for k, c in why.items():
        if c >= 2:
            n += bool(remember(db, "content", f"رفض {c} فيديوهات بسبب: {NOTES.get(k, k)}.", source="decision", key=f"decision:why:{k}"[:200], evidence={"n": c}))
    for d in db.query(Decision).filter(Decision.verdict == "edited").order_by(Decision.id.desc()).limit(20):
        ln = (d.changes or {}).get("line")
        if ln and ln.get("to"):
            n += bool(remember(db, "caption", f"غيّر الكابشن من \"{ln.get('from')}\" إلى \"{ln['to']}\".", source="decision", key=f"decision:line:{d.ref}",
                               evidence={"decision": d.id}))
    return {"decisions": len(ds), "learned": n}
