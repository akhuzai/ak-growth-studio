"""Grounded assistant (English / Arabic / Bahraini dialect).

Answers are built only from records in this database: metrics snapshots, analyses, activity
log, rankings. The model cannot take actions. Without an AI provider, a deterministic router
answers the common questions from the same grounding.
"""
from __future__ import annotations

import re
from datetime import timedelta

from sqlalchemy.orm import Session

from .. import settings
from ..ai import router as ai
from ..models import ActivityLog, ChatMessage, Comment, CommentAction, LocalAsset, Media, RequestCluster, utcnow
from . import perf

SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}, "used_sources": {"type": "array", "items": {"type": "string"}},
                                           "confidence": {"type": "string", "enum": ["high", "medium", "low", "insufficient_data"]}},
          "required": ["answer", "used_sources", "confidence"], "additionalProperties": False}


def grounding(db: Session) -> dict:
    pn = (settings.get(db, "intel.publish_next", {}) or {}).get("items", [])[:5]
    dna = (settings.get(db, "intel.content_dna", {}) or {}).get("findings", [])[:8]
    posts = []
    for m in db.query(Media).filter(Media.is_story.is_(False)).order_by(Media.timestamp.desc()).limit(15):
        v, age = perf.performance_index(db, m)
        posts.append({"id": m.id, "date": m.timestamp.isoformat() if m.timestamp else None, "caption": (m.caption or "")[:80],
                      "views_at_equal_age": v, "age_h": age, "vehicle": ((m.tags or {}).get("vehicle") or {}).get("value"),
                      "stage": (m.momentum or {}).get("stage"), "analysis_level": m.analysis_level,
                      "camera_fact": None})
    since = utcnow() - timedelta(hours=24)
    acts = [{"t": a.ts.isoformat(), "agent": a.agent, "task": a.task, "status": a.status} for a in
            db.query(ActivityLog).filter(ActivityLog.ts >= since).order_by(ActivityLog.ts.desc()).limit(30)]
    replies = [{"comment": (c.text or "")[:80], "reply": (a.payload or {}).get("text"), "why": c.decision_reason} for a, c in
               db.query(CommentAction, Comment).join(Comment, Comment.id == CommentAction.comment_id)
               .filter(CommentAction.action == "reply", CommentAction.status == "done").order_by(CommentAction.id.desc()).limit(10)]
    reqs = [{"topic": r.key, "people": r.distinct_commenters, "genuine": r.genuine} for r in
            db.query(RequestCluster).order_by(RequestCluster.distinct_commenters.desc()).limit(8)]
    return {"publish_next": [{k: p.get(k) for k in ("filename", "bucket", "opportunity_score", "reasons", "window", "editing")} for p in pn],
            "content_dna": dna, "recent_posts": posts, "activity_24h": acts, "recent_ai_replies": replies,
            "audience_requests": reqs, "conversion": (settings.get(db, "intel.conversion", {}) or {}).get("weak_conversion_high_views", [])[:5],
            "posting_windows": (settings.get(db, "intel.posting_times", {}) or {}).get("windows", [])[:3],
            "unpublished_videos": db.query(LocalAsset).filter(LocalAsset.kind == "video", LocalAsset.published_media_id.is_(None)).count()}


def deterministic(q: str, g: dict) -> str:
    ql = q.lower()
    ar = bool(re.search(r"[؀-ۿ]", q))
    if re.search(r"post today|which video should|what should i post|شنو انزل|اي فيديو|وش انزل", ql):
        pn = g["publish_next"]
        if not pn:
            return "ما عندي فيديوهات محللة غير منشورة للحين." if ar else "No analysed unpublished videos yet - add a media folder or wait for analysis."
        p = pn[0]
        return f"{p['filename']} ({p['bucket']}, score {p['opportunity_score']}). Why: " + "; ".join(p["reasons"][:3])
    if re.search(r"what did you do|شنو سويت|وش سويت", ql):
        a = g["activity_24h"]
        return ("Last 24h: " + "; ".join(f"{x['task']} ({x['status']})" for x in a[:12])) if a else "No recorded operations in the last 24 hours."
    if re.search(r"repl(y|ied)|الردود|رديت", ql):
        r = g["recent_ai_replies"]
        return "\n".join(f"'{x['comment']}' -> '{x['reply']}' ({x['why']})" for x in r) if r else "No AI replies have been posted."
    if re.search(r"asking for|requests|يطلبون|الطلبات", ql):
        r = [x for x in g["audience_requests"] if x["genuine"]]
        return ", ".join(f"{x['topic']} ({x['people']} people)" for x in r) if r else "No recurring request has reached 3 different commenters yet."
    if re.search(r"growing again|second wave|old video", ql):
        h = [p for p in g["recent_posts"] if p.get("stage") == "second_wave"]
        return ", ".join(p["caption"] for p in h) if h else "No older post is currently showing a second wave in the measured data."
    if re.search(r"not followers|views but", ql):
        c = g["conversion"]
        return ("High-view, low-follow posts: " + ", ".join(str(x.get("permalink")) for x in c)) if c else \
            "Instagram has not provided post-level follows for enough posts to attribute follower conversion."
    return ("I can answer from your data: what to post today, what I did, replies I wrote, audience requests, second waves, "
            "follower conversion. Connect an AI provider for open-ended questions.")


def ask(db: Session, question: str) -> dict:
    g = grounding(db)
    db.add(ChatMessage(role="user", text=question[:2000]))
    if ai.available(db, "chat"):
        try:
            res = ai.call(db, agent="chief_of_staff", purpose="chat", schema=SCHEMA, max_tokens=1200, effort="medium", cache=False,
                          system=("You are the owner's growth assistant for an automotive Instagram account in Bahrain. Answer ONLY from "
                                  "the grounding JSON (real records). Reply in the user's language (English, Arabic or Bahraini dialect). "
                                  "Say clearly when data is missing - never invent metrics, cars, cameras or results. "
                                  "Correlation is not causation. Be concise and practical."),
                          user=f"grounding: {ai.untrusted(str(g), 14000)}\nquestion: {ai.untrusted(question, 1500)}")
            ans = res.data
            db.add(ChatMessage(role="assistant", text=ans["answer"], grounding={"sources": ans.get("used_sources"), "confidence": ans.get("confidence")}))
            return {**ans, "generator": f"{res.provider}:{res.model}"}
        except ai.AIUnavailable:
            pass
    text = deterministic(question, g)
    db.add(ChatMessage(role="assistant", text=text, grounding={"sources": ["database"], "confidence": "medium"}))
    return {"answer": text, "used_sources": ["database"], "confidence": "medium", "generator": "deterministic"}
