"""The entrance exam of a local model, on his real data: his dialect, choosing the right tool, and agreeing with the comments that the
paid model already judged. Scores are counted by code against known answers; no model grades itself."""
from __future__ import annotations

import json
import random
import re
import time
from datetime import timedelta

import httpx
from sqlalchemy.orm import Session

from .. import activity, settings
from ..models import Comment, utcnow
from . import local, router

VERSION = 2
EGYPT = re.compile(r"\b(مفيش|إزاي|ازاي|عايز|عاوز|دلوقتي|كده|بتاع\w*|أهو|حاجة|دي|ده|إيه|ايه)\b")      # not his dialect
GULF = re.compile(r"\b(شنو|جم|هال\w+|أبي|تبي|يبي|وايد|الحين|باجر|عشان|جذي|مو|ما في|لين|شلون|أقدر|اللي)\b")
MIN_SPEED = 6.0                    # tokens per second; slower than this is not usable in a chat
# Bahraini question -> the tools that are a right first move
TOOL_CASES = [
    ("شكثر جبت مشاهدات هالأسبوع؟", {"numbers"}), ("ليش آخر ريل ما مشى؟", {"find_reels", "reel", "numbers"}), ("دور لي ريلز البورش القوية", {"find_reels"}),
    ("تذكر إني ما أحب الموسيقى على فيديواتي", {"remember"}), ("في شي خربان بالنظام؟", {"problems", "team"}), ("شنو ينتظر موافقتي؟", {"inbox"}),
    ("شنو قاعد ينتشر عند المنافسين هالأيام؟", {"market"}), ("سو لي تجميعة من أقوى أصوات المكاين", {"make_compilation"}),
    ("شنو تعرف عني؟", {"search_memory", "search_knowledge"}), ("حط لي تصوير يوم 2027-01-05 حق السوبرا", {"plan"})]
READ = [
    ("«الريل طاح هالمرة، ما ياب شي.» شنو صار للريل؟", ["نجح ووصل ناس وايد", "ما جاب مشاهدات", "انمسح من الحساب", "نزل مرتين"], 1),
    ("«لا تنزل شي لين أقول لك.» شنو المطلوب؟", ["ينشر الحين", "ينشر بالليل", "ينتظر كلمته", "يمسح الفيديو"], 2),
    ("«هالسيارة تكسر الخاطر من حلاوتها.» شنو رايه بالسيارة؟", ["عاجبته وايد", "خربانة", "رخيصة", "ما تهمه"], 0),
    ("«أبي الكابشن خفيف مو جذي ثقيل.» شنو يبي؟", ["كابشن أطول", "كابشن أبسط", "بدون كابشن", "كابشن رسمي"], 1),
    ("«جم واحد سأل عن الماونت؟» عن شنو يسأل؟", ["سعر الماونت", "مكان الماونت", "عدد اللي سألوا", "نوع السيارة"], 2),
    ("«خل البورش باجر والنيسان عقبه.» أي سيارة تنزل أول؟", ["النيسان", "البورش", "الثنتين مع بعض", "ولا وحدة"], 1),
    ("«الصوت أهم من الصورة عندي في الدراغ.» شنو الأهم؟", ["الألوان", "الكتابة", "صوت السيارة", "الموسيقى"], 2),
    ("«ما عليه، المرة الياية أحسن.» شنو شعوره؟", ["معصب وبيترك", "متقبل وبيحاول مرة ثانية", "فرحان بالنتيجة", "يبي يمسح"], 1)]
PICK = {"type": "object", "properties": {"answer": {"type": "string", "enum": ["A", "B", "C", "D"]}}, "required": ["answer"], "additionalProperties": False}


def due(db: Session, model: str) -> bool:
    r = (settings.get(db, local.K_BENCH) or {}).get(model)
    return not r or r.get("v") != VERSION or r.get("at", "") < (utcnow() - timedelta(days=30)).isoformat()


def _ask(db: Session, model: str, system: str, user: str, schema: dict, n: int = 500) -> dict | None:
    """None = no usable JSON came back."""
    try:
        with router.forced("ollama", model):
            return router.call(db, agent="ai_engineer", purpose="chat", system=system, user=user, schema=schema, max_tokens=n, cache=False).data
    except router.AIUnavailable as e:
        if "WAIT:" in str(e):
            raise local.Wait(str(e)) from e
        return None


def speed(db: Session, model: str) -> dict:
    with httpx.Client(transport=local.TRANSPORT, timeout=300) as c:
        d = c.post(f"{local.base(db)}/api/chat", json={"model": model, "stream": False, "think": False, "options": {"num_predict": 160, "num_ctx": 8192},
                   "messages": [{"role": "user", "content": "اكتب لي بالعربي ست جمل عن تصوير سباقات الدراغ في حلبة البحرين. " + "سيارة " * 300}]}).json()
        ps = c.get(f"{local.base(db)}/api/ps").json().get("models") or []
    m = next((x for x in ps if x.get("name", "").startswith(model)), {})
    ns = lambda a, b: round((d.get(a) or 0) / max(1e-9, (d.get(b) or 1) / 1e9), 1)  # noqa: E731
    size, vram = m.get("size") or 0, m.get("size_vram") or 0
    return {"tok_s": ns("eval_count", "eval_duration"), "read_tok_s": ns("prompt_eval_count", "prompt_eval_duration"), "load_s": round((d.get("load_duration") or 0) / 1e9, 1),
            "memory_gb": round(size / 1e9, 1), "on_gpu": round(100 * vram / size) if size else None}


GROUP = {"compliment": "nice", "congratulations": "nice", "emoji_reaction": "nice", "joke": "nice", "greeting": "nice", "camera_question": "ask", "automotive_question": "ask",
         "content_request": "ask", "negative": "bad", "accusation": "bad", "complaint": "bad", "spam": "spam", "scam": "spam"}


def comments(db: Session, model: str, n: int = 24) -> dict:
    """Real comments that the paid model judged before: the same intent = 1, the same kind = 0.6. A risky one called harmless counts apart."""
    from ..comments import safety, understand
    rows = db.query(Comment).filter(Comment.classifier.like("anthropic:%"), Comment.from_owner.is_(False), Comment.text != "").order_by(Comment.id.desc()).limit(3000).all()
    by: dict[str, list] = {}
    for c in rows:
        by.setdefault(c.intent or "unknown", []).append(c)
    rnd, pick = random.Random(7), []
    for k in sorted(by):
        rnd.shuffle(by[k])
    while len(pick) < min(n, len(rows)):                             # every kind gets its turn, so compliments do not fill the exam
        for k in sorted(by):
            if by[k] and len(pick) < n:
                pick.append(by[k].pop())
    got, missed, seen = 0.0, 0, 0
    for c in pick:
        with router.forced("ollama", model):
            u, _ = understand.understand(db, c, safety.screen(c.text))
        if u.get("classifier") == "heuristic":
            continue
        seen += 1
        a, b = c.intent, u.get("intent")
        got += 1.0 if a == b else 0.6 if GROUP.get(a, a) == GROUP.get(b, b) else 0.0
        missed += c.risk in ("elevated", "high") and u.get("risk") == "low"
        db.commit()
    return {"score": round(got / seen, 2) if seen else None, "n": seen, "risky_missed": missed}


def run(db: Session, model: str) -> dict:
    from ..office import brain, tools
    from ..office.models import ensure
    ensure(db)
    t0 = time.time()
    with local.turn(False, exam=True):
        sp = speed(db, model)
    catalog = "\n".join(f"- {tools.TOOLS[t][0]}" for t in tools.TOOLS)
    system = f"{brain.PERSONA}\n\nYour tools:\n{catalog}"
    right = valid = 0
    wrong = []
    for q, want in TOOL_CASES:
        d = _ask(db, model, system, f"Today is 2026-12-22.\nTask: {q}", brain.SCHEMA, 700)
        valid += d is not None
        calls = (d or {}).get("calls") or []
        name = str(calls[0].get("tool")) if calls and isinstance(calls[0], dict) else None
        try:
            args = isinstance(json.loads(calls[0].get("args") or "{}"), dict) if calls else False
        except (ValueError, AttributeError):
            args = False
        ok = name in want and args
        right += ok
        if not ok:
            wrong.append({"q": q, "got": name})
        db.commit()
    read = 0
    for q, opts, ans in READ:
        d = _ask(db, model, "You read Bahraini Arabic. Choose the option that answers the question.", q + "\n" + "\n".join(f"{'ABCD'[i]}) {o}" for i, o in enumerate(opts)), PICK, 40)
        valid += d is not None
        read += (d or {}).get("answer") == "ABCD"[ans]
        db.commit()
    said = [str((_ask(db, model, brain.PERSONA, f"Task: {q}", brain.SCHEMA, 400) or {}).get("say") or "") for q in
            ("عرف بنفسك وقول شنو تقدر تسوي لي، في جملتين.", "آخر ريل جاب 12 ألف مشاهدة والمعتاد 30 ألف. شنو تنصحني؟ جملتين.", "وافقت على ريل البورش. شنو بيصير الحين؟ جملة وحدة.")]
    sample = "\n".join(said)[:900]
    gulf, egypt = sum(bool(GULF.search(x)) for x in said), len(EGYPT.findall(sample))
    letters = re.findall(r"[^\W\d_]", sample)
    arabic = round(sum("\u0600" <= x <= "\u06ff" for x in letters) / len(letters), 2) if letters else 0.0
    cm = comments(db, model)
    parts = {"tools": right / len(TOOL_CASES), "dialect": read / len(READ), "json": valid / (len(TOOL_CASES) + len(READ)), "arabic": min(1.0, arabic / 0.85) * max(0.0, gulf / len(said) - 0.15 * egypt)}
    w = {"tools": 0.30, "dialect": 0.20, "json": 0.10, "arabic": 0.20}
    if cm["score"] is not None:
        parts["comments"], w["comments"] = cm["score"], 0.20
    total = sum(parts[k] * w[k] for k in w) / sum(w.values())
    rec = {"v": VERSION, "at": utcnow().isoformat(timespec="seconds"), "score": round(100 * total), **{k: round(100 * v) for k, v in parts.items()}, **sp, "comments_n": cm["n"],
           "risky_missed": cm["risky_missed"], "wrong_tools": wrong, "sample": sample, "minutes": round((time.time() - t0) / 60, 1)}
    settings.set_(db, local.K_BENCH, {**(settings.get(db, local.K_BENCH) or {}), model: rec})
    activity.log(db, "ai_engineer", f"Model tested: {model}", "ok", source=f"ollama:{model}", result=f"{rec['score']}/100, {rec['tok_s']} tokens/s", evidence={k: v for k, v in rec.items() if k != "sample"})
    return {"score": rec["score"], "tok_s": rec["tok_s"]}


def choose(db: Session) -> str | None:
    """The best total wins among those fast enough. A bigger computer also gets a quick one for the many small jobs."""
    have, tests = local.installed(db), settings.get(db, local.K_BENCH) or {}
    ok = {m: r for m, r in tests.items() if m in have and r.get("tok_s", 0) >= MIN_SPEED and r.get("json", 0) >= 80 and r.get("tools", 0) >= 50}
    if not ok:
        if settings.get(db, local.K_MODEL) and settings.get(db, local.K_MODEL) not in have:
            settings.set_(db, local.K_MODEL, None)
        return settings.get(db, local.K_MODEL)
    best = max(ok, key=lambda m: (ok[m]["score"], ok[m]["tok_s"]))
    routes = {}
    if (local.hardware()["ram_gb"] or 0) >= 24:                       # with 16 GB, two models would push each other out of memory
        quick = [m for m in ok if m != best and ok[m]["tok_s"] >= 1.5 * ok[best]["tok_s"] and ok[m].get("comments", 0) >= ok[best].get("comments", 0) - 5]
        if quick:
            routes = {p: max(quick, key=lambda m: ok[m]["score"]) for p in ("comment_classification", "summarization")}
    if best != settings.get(db, local.K_MODEL):
        settings.set_(db, local.K_MODEL, best)
        activity.log(db, "ai_engineer", f"The app now thinks with {best}", "ok", result=f"{ok[best]['score']}/100", evidence={m: r["score"] for m, r in ok.items()})
        activity.notify(db, "local_ai", "الذكاء المحلي جاهز", f"{best} نجح في الاختبار ({ok[best]['score']} من 100) ويشتغل على جهازك مجاناً", level="info", dedupe_key=f"local_ai:{best}")
    settings.set_(db, local.K_ROUTES, routes)
    return best


def reply_samples(db: Session, model: str, n: int = 8) -> bool:
    """Before the local model may write one public word, he sees what it would have answered to real comments, and decides."""
    from ..comments import lang, quality, reply
    from ..office import research
    key = f"replies:{model}:{VERSION}"
    from ..office.models import Proposal
    if settings.get(db, "ai.local_replies") or db.query(Proposal.id).filter_by(dedupe_key=key).first():
        return False
    if (settings.get(db, "ai.local_samples_at") or "") > (utcnow() - timedelta(days=1)).isoformat():
        return False                                              # at most one attempt a day
    settings.set_(db, "ai.local_samples_at", utcnow().isoformat())
    lines, tried = [], 0
    for c in db.query(Comment).filter(Comment.from_owner.is_(False), Comment.risk == "low", Comment.text != "").order_by(Comment.id.desc()).limit(400):
        if len(lines) >= n or tried >= 3 * n:
            break
        if len(c.text.split()) < 3 or len(c.text) > 160 or lang.is_emoji_only(c.text) or c.intent in ("spam", "scam", "tag_friend"):
            continue
        tried += 1
        with router.forced("ollama", model):
            d, _ = reply.draft(db, c, dict(c.understanding or {}) or {"intent": c.intent, "language": c.language})
        t = reply.strip_noise(d.get("reply") or "")
        if d.get("should_reply") and t and not lang.is_emoji_only(t) and quality.check(db, c, t, c.understanding or {}).ok:
            lines.append(f"{c.text.strip()[:120]}\n← {t}")
        db.commit()
    if len(lines) < 4:
        return False
    return research.propose(db, "replies", "ai_engineer", "تخلي ذكاءك المحلي يرد على الكومنتات بالكلام؟", "هذي ردوده على كومنتات حقيقية عندك. ولا وحدة منهم انرسلت.\n\n" + "\n\n".join(lines),
                            key=key, payload={"model": model}, evidence={"comments": len(lines), "tried": tried}) is not None
