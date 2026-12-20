"""PUBLIC comments only. There is no DM endpoint in this application."""
from __future__ import annotations

from collections import Counter
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import activity, policy, settings
from ..comments import engine as cengine
from ..comments import quality, voice
from ..intel import content as icontent
from ..jobs.core import enqueue
from ..models import (Comment, CommentAction, Fact, Lesson, Media, ReplyRecord, RequestCluster, VoiceExample, VoicePhrase,
                      utcnow)
from ..models import AuthSession
from .deps import Auth, get_db, iso, page_params, row

router = APIRouter(prefix="/api", dependencies=[Auth])

C_FIELDS = ["id", "ig_comment_id", "media_id", "parent_ig_id", "text", "username", "from_owner", "timestamp", "received_at",
            "origin", "via", "hidden", "deleted", "language", "dialect", "sentiment", "intent", "risk", "confidence",
            "classifier", "decision", "decision_reason", "escalation_reason", "needs_owner", "like_status", "reply_status",
            "ai_reply_text", "handled_at", "process_state"]
FILTERS = {
    "new": lambda q: q.filter(Comment.process_state.in_(("new", "processing"))),
    "liked": lambda q: q.filter(Comment.like_status == "liked"),
    "replied": lambda q: q.filter(Comment.reply_status == "posted"),
    "attention": lambda q: q.filter(Comment.needs_owner.is_(True)),
    "questions": lambda q: q.filter(Comment.intent.like("%question%")),
    "business": lambda q: q.filter(Comment.intent.in_(("booking_inquiry", "pricing_inquiry", "sponsorship_inquiry"))),
    "positive": lambda q: q.filter(Comment.sentiment == "positive"),
    "negative": lambda q: q.filter(Comment.sentiment == "negative"),
    "spam": lambda q: q.filter(Comment.intent.in_(("spam", "scam"))),
    "failed": lambda q: q.filter((Comment.like_status == "failed") | (Comment.reply_status == "failed")),
    "drafted": lambda q: q.filter(Comment.reply_status == "drafted"),
    "historical": lambda q: q.filter(Comment.origin == "historical"),
}


def cdict(db: Session, c: Comment, full: bool = False) -> dict:
    d = row(c, C_FIELDS)
    m = db.get(Media, c.media_id) if c.media_id else None
    d["media"] = m and {"id": m.id, "permalink": m.permalink, "caption": (m.caption or "")[:120],
                        "thumb": f"/api/files/media/{m.id}" if m.thumb_path else m.thumbnail_url, "type": m.media_product_type}
    d["permalink"] = m.permalink if m else None  # Instagram does not expose per-comment URLs; link to the post
    if full:
        d["understanding"] = c.understanding
        d["actions"] = [row(a, ["id", "action", "status", "payload", "created_at", "executed_at", "error", "cancel_reason",
                                "reversible", "initiated_by", "not_before"]) for a in
                        db.query(CommentAction).filter_by(comment_id=c.id).order_by(CommentAction.id)]
        d["replies"] = [row(r, ["ig_comment_id", "text", "provenance", "created_at", "removed_at"]) for r in
                        db.query(ReplyRecord).filter_by(parent_ig_id=c.ig_comment_id)]
        d["thread"] = [row(x, ["id", "text", "username", "from_owner", "timestamp"]) for x in
                       db.query(Comment).filter(Comment.parent_ig_id == (c.parent_ig_id or c.ig_comment_id)).order_by(Comment.timestamp)]
    return d


@router.get("/comments")
def comments(filter: str | None = None, limit: int = 50, offset: int = 0, media_id: int | None = None, live_only: bool = True,
             db: Session = Depends(get_db)):
    limit, offset = page_params(limit, offset)
    q = db.query(Comment).filter(Comment.from_owner.is_(False))
    if live_only and filter != "historical":
        q = q.filter(Comment.origin == "live")
    if media_id:
        q = q.filter(Comment.media_id == media_id)
    if filter in FILTERS:
        q = FILTERS[filter](q)
    total = q.count()
    return {"total": total, "items": [cdict(db, c) for c in q.order_by(Comment.received_at.desc()).offset(offset).limit(limit)]}


LIVE_HTML = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Live Dashboard</title>
<style>
body{margin:0;background:#0d1016;color:#e8eaf0;font:15px system-ui,sans-serif}main{max-width:1150px;margin:0 auto;padding:18px}
.top{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:14px}
h1{font-size:21px;margin:0}.dot{display:inline-block;width:10px;height:10px;border-radius:50%;background:#4ade80;margin-inline-end:8px;animation:pl 1s infinite}@keyframes pl{50%{opacity:.2}}
button{background:#e0414f;color:#fff;border:0;border-radius:8px;padding:9px 16px;font-size:14px;cursor:pointer}button:disabled{opacity:.5}
.l{color:#8b93a7;font-size:12px}.ok{color:#4ade80}.bad{color:#f87171}
.rings{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:12px;margin-bottom:12px}
.box{background:#151a23;border:1px solid #232a38;border-radius:14px;padding:16px;text-align:center}
.ring{position:relative;width:170px;height:170px;margin:0 auto 10px}.ring svg{width:170px;height:170px;transform:rotate(-90deg)}
.ring .bg{stroke:#232a38}.ring .fg{stroke:#e0414f;stroke-linecap:round;transition:stroke-dashoffset .8s}.ring .sp{stroke:#4ade80;animation:sp 1.6s linear infinite;transform-origin:50% 50%}.ring .off{animation:none;opacity:0}
@keyframes sp{to{transform:rotate(360deg)}}
.ring .mid{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center}.mid b{font-size:30px;font-variant-numeric:tabular-nums}
.box h2{font-size:15px;margin:0 0 8px}.row{display:flex;justify-content:space-between;font-size:13px;padding:3px 0;color:#c4c9d6}.row b{font-variant-numeric:tabular-nums}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:10px;margin-bottom:12px}
.t{background:#151a23;border:1px solid #232a38;border-radius:12px;padding:12px}.t .h{display:flex;align-items:center;gap:8px;font-size:13px;color:#c4c9d6}
.s{width:10px;height:10px;border-radius:50%;background:#4ade80}.s.busy{background:none;border:2px solid #4ade80;border-top-color:transparent;animation:sp 0.8s linear infinite}.s.old{background:#f59e0b}
.t b{display:block;font-size:26px;margin:6px 0 2px;font-variant-numeric:tabular-nums}.f{animation:fl .9s}@keyframes fl{0%{color:#4ade80;transform:scale(1.1)}100%{transform:none}}
.log{background:#151a23;border:1px solid #232a38;border-radius:12px;padding:10px 12px}.log h2{font-size:15px;margin:0 0 8px}
.ln{display:flex;gap:10px;font:12.5px ui-monospace,monospace;padding:3px 0;border-top:1px solid #1d2330}.ln:first-of-type{border-top:0}.ln i{color:#8b93a7;font-style:normal;white-space:nowrap}.ln .a{color:#8b93a7;margin-inline-start:auto;white-space:nowrap}
</style><main>
<div class="top"><div><h1><span class="dot"></span>Live Dashboard · لوحة مباشرة</h1><div class="l">Updates about every half second, straight from the app's own records. · تتحدث أقل من ثانية <span id="t"></span></div></div>
<div><button id="rf">Refresh now · رفرش الحين</button><div class="l" id="rm" style="margin-top:4px"></div></div></div>
<div class="rings">
<div class="box"><h2>Likes · اللايكات</h2><div class="ring"><svg viewBox="0 0 100 100"><circle class="bg" cx="50" cy="50" r="42" fill="none" stroke-width="8"/><circle class="fg" id="r1" cx="50" cy="50" r="42" fill="none" stroke-width="8" stroke-dasharray="263.9" stroke-dashoffset="263.9"/><circle class="sp" id="s1" cx="50" cy="50" r="47" fill="none" stroke-width="1.5" stroke-dasharray="20 276"/></svg><div class="mid"><b id="p1">0%</b><span class="l">done · انعطى</span><span class="l" id="k1" style="margin-top:6px;color:#e8eaf0"></span></div></div>
<div class="row"><span>Waiting · باقي</span><b id="lq">0</b></div><div class="row"><span>Last hour · آخر ساعة</span><b id="lh">0</b></div><div class="row"><span>Time left · الوقت المتبقي</span><b id="le">–</b></div></div>
<div class="box"><h2>Replies · الردود</h2><div class="ring"><svg viewBox="0 0 100 100"><circle class="bg" cx="50" cy="50" r="42" fill="none" stroke-width="8"/><circle class="fg" id="r2" cx="50" cy="50" r="42" fill="none" stroke-width="8" stroke-dasharray="263.9" stroke-dashoffset="263.9"/><circle class="sp" id="s2" cx="50" cy="50" r="47" fill="none" stroke-width="1.5" stroke-dasharray="20 276"/></svg><div class="mid"><b id="p2">0%</b><span class="l">sent · انرسل</span><span class="l" id="k2" style="margin-top:6px;color:#e8eaf0"></span></div></div>
<div class="row"><span>Waiting · باقي</span><b id="rq">0</b></div><div class="row"><span>Last hour · آخر ساعة</span><b id="rh">0</b></div><div class="row"><span>Time left · الوقت المتبقي</span><b id="re">–</b></div></div>
<div class="box"><h2>Like speed · سرعة اللايكات</h2><div class="ring"><svg viewBox="0 0 100 100"><circle class="bg" cx="50" cy="50" r="42" fill="none" stroke-width="8"/><circle class="fg" id="r3" cx="50" cy="50" r="42" fill="none" stroke-width="8" stroke-dasharray="263.9" stroke-dashoffset="263.9"/><circle class="sp" id="s3" cx="50" cy="50" r="47" fill="none" stroke-width="1.5" stroke-dasharray="20 276"/></svg><div class="mid"><b id="p3">0</b><span class="l">per hour · بالساعة</span><span class="l" id="k3" style="margin-top:6px;color:#e8eaf0"></span></div></div>
<div class="row"><span>Limit · الحد</span><b id="lm">0</b></div><div class="row"><span>Used · المستخدم</span><b id="us">0%</b></div><div class="row"><span>Failed this hour · فشلت</span><b id="fl">0</b></div></div></div>
<div class="tiles">
<div class="t"><div class="h"><span class="s" id="d1"></span>Checks comments · يفحص الكومنتات</div><b id="n1">0</b><div class="l" id="a1">New in 24h · جديد آخر ٢٤ ساعة</div></div>
<div class="t"><div class="h"><span class="s" id="d2"></span>New likes sent · لايكات جديدة</div><b id="n2">0</b><div class="l" id="a2">last 24h · آخر ٢٤ ساعة</div></div>
<div class="t"><div class="h"><span class="s" id="d3"></span>Replies sent · ردود جديدة</div><b id="n3">0</b><div class="l" id="a3">last 24h · آخر ٢٤ ساعة</div></div>
<div class="t"><div class="h"><span class="s" id="d4"></span>Checks posts · يفحص البوستات</div><b id="n4">–</b><div class="l" id="a4"></div></div>
<div class="t"><div class="h"><span class="s" id="d5"></span>Needs you · تحتاجك</div><b id="n5">0</b><div class="l">Left for you to decide · ينتظر قرارك</div></div>
<div class="t"><div class="h"><span class="s" id="d6"></span>App health · الصحة</div><b id="n6" style="font-size:18px">…</b><div class="l">Account Health check</div></div></div>
<div class="log"><h2>Log · السجل <span class="l">newest first · الأحدث فوق</span></h2><div id="lg"></div></div>
</main><script src="/api/comments/live.js"></script></html>"""

LIVE_JS = """(function(){
var cur={},busy={};function el(i){return document.getElementById(i)}function fmt(v){return Number(v).toLocaleString('en')}
function set(id,to){var e=el(id);if(!e)return;if(cur[id]!==undefined&&cur[id]!==to){e.classList.remove('f');void e.offsetWidth;e.classList.add('f')}cur[id]=to;e.textContent=typeof to==='number'?fmt(to):to}
function hrs(h){if(h==null)return '–';if(h<1)return Math.max(1,Math.round(h*60))+' min · د';if(h<48)return h.toFixed(1)+' h · س';return (h/24).toFixed(1)+' d · يوم'}
function ago(t){if(!t)return '–';var s=Math.max(0,Math.round((Date.now()-new Date(t).getTime())/1000));return s<60?s+'s · ث':s<3600?Math.round(s/60)+'m · د':Math.round(s/3600)+'h · س'}
function ring(id,pct){el(id).style.strokeDashoffset=263.9*(1-Math.max(0,Math.min(100,pct))/100)}
async function j(u,o){var r=await fetch(u,Object.assign({credentials:'same-origin'},o||{}));if(!r.ok)throw new Error(u+' '+r.status);return r.json()}
var run={};function loop(name,ms,fn){async function go(){if(run[name])return;run[name]=1;try{await fn()}catch(e){el('t').textContent=' · '+e.message}run[name]=0}go();setInterval(go,ms)}
function pct(P){var t=P.done_total+P.queued;return t?P.done_total/t*100:100}
loop('p',500,async function(){var p=await j('/api/comments/progress'),L=p.like,R=p.reply;
 var a=pct(L),b=pct(R);ring('r1',a);ring('r2',b);set('p1',a.toFixed(1)+'%');set('p2',b.toFixed(1)+'%');set('k1',fmt(L.queued)+' left · باقي ('+(100-a).toFixed(1)+'%)');set('k2',fmt(R.queued)+' left · باقي ('+(100-b).toFixed(1)+'%)');
 set('lq',L.queued);set('lh',L.done_1h);set('le',hrs(L.eta_hours));set('rq',R.queued);set('rh',R.done_1h);set('re',hrs(R.eta_hours));
 var u=L.limit_per_hour?L.rate_per_hour/L.limit_per_hour*100:0;ring('r3',u);set('p3',L.rate_per_hour);set('lm',L.limit_per_hour);set('us',Math.round(u)+'%');set('k3',Math.round(u)+'% of limit · من الحد');set('fl',L.failed_1h);
 el('s1').classList.toggle('off',!L.queued);el('s2').classList.toggle('off',!R.queued);el('s3').classList.toggle('off',!L.rate_per_hour);
 el('t').textContent=' · '+new Date().toLocaleTimeString('en-GB',{timeZone:'Asia/Bahrain'})+' Bahrain'});
loop('s',1000,async function(){var s=await j('/api/comments/stats');set('n1',s.last_24h.received);set('n2',s.last_24h.liked);set('n3',s.last_24h.replied);set('n5',s.needs_attention)});
loop('u',1000,async function(){var u=await j('/api/last-update');
 function dot(id,x,t){var e=el(id);e.className='s'+(x&&x.busy?' busy':(t&&Date.now()-new Date(t).getTime()>1800000?' old':''))}
 dot('d1',u.comments,u.comments&&u.comments.at);el('a1').textContent='checked '+ago(u.comments&&u.comments.at)+' ago · آخر فحص — new in 24h · جديد';
 dot('d2',u.likes_replies,u.last_like_at);dot('d3',u.likes_replies,u.last_reply_at);dot('d4',u.posts,u.posts&&u.posts.at);dot('d5',null,null);
 el('a2').textContent='last like '+ago(u.last_like_at)+' ago · آخر لايك';el('a3').textContent='last reply '+ago(u.last_reply_at)+' ago · آخر رد';
 set('n4',ago(u.posts&&u.posts.at));el('a4').textContent=u.posts&&u.posts.busy?'checking now… · يفحص الحين':'since the last check · من آخر فحص'});
loop('g',1000,async function(){var d=await j('/api/activity?limit=30');el('lg').innerHTML=d.items.map(function(x){
 var c=x.status==='ok'?'ok':(x.status==='failed'?'bad':'');var t=new Date(x.ts.indexOf('Z')>0?x.ts:x.ts+'Z').toLocaleTimeString('en-GB',{timeZone:'Asia/Bahrain'});
 return '<div class="ln"><i>'+t+'</i><span class="'+c+'">'+(x.status||'')+'</span><span>'+String(x.task||'').replace(/</g,'&lt;')+'</span><span class="a">'+String(x.agent||'').replace(/</g,'&lt;')+'</span></div>'}).join('')});
loop('h',30000,async function(){var h=await j('/api/health'),n=(h.verified_problems||[]).length;var e=el('n6');e.textContent=n?n+' problems':'OK · سليم';e.className=n?'bad':'ok'});
el('rf').onclick=async function(){var b=el('rf');b.disabled=true;try{var c=(await j('/api/auth/state')).csrf;var r=await j('/api/refresh-all',{method:'POST',headers:{'X-CSRF-Token':c}});
 el('rm').textContent='✓ checking now: '+(r.queued.concat(r.already_running)).length+' jobs · قاعد يفحص'}catch(e){el('rm').textContent=e.message}setTimeout(function(){b.disabled=false},3000)};
})();"""


@router.get("/comments/live-page")
def comments_live_page(s: AuthSession = Auth):
    from fastapi.responses import HTMLResponse
    return HTMLResponse(LIVE_HTML)


@router.get("/comments/live.js")
def comments_live_js(s: AuthSession = Auth):
    from fastapi.responses import Response
    return Response(LIVE_JS, media_type="application/javascript")


@router.get("/comments/progress")
def comment_progress(db: Session = Depends(get_db)):
    """Live counters for the Comments page: what was done in the last minutes and a rough time to clear the queue."""
    now = utcnow()
    def done(action, minutes):
        return db.query(CommentAction).filter(CommentAction.action == action, CommentAction.status == "done",
                                              CommentAction.executed_at >= now - timedelta(minutes=minutes)).count()
    out = {}
    for action in ("like", "reply"):
        queued = db.query(CommentAction).filter_by(status="queued", action=action).count()
        total_done = db.query(CommentAction).filter_by(status="done", action=action).count()
        failed = db.query(CommentAction).filter(CommentAction.status == "failed", CommentAction.action == action,
                                                CommentAction.executed_at >= now - timedelta(hours=1)).count()
        d10, d60 = done(action, 10), done(action, 60)
        rate = d10 * 6 if d10 else d60          # per hour, from the last 10 min (else the last hour)
        out[action] = {"queued": queued, "done_total": total_done, "done_10m": d10, "done_1h": d60, "failed_1h": failed,
                       "rate_per_hour": rate, "eta_hours": round(queued / rate, 1) if rate and queued else None,
                       "limit_per_hour": cengine.hourly_limit(db, action)}
    out["like_guard"] = cengine.guard_status(db)
    out["at"] = now.isoformat()
    return out


@router.get("/comments/like-guard")
def like_guard(db: Session = Depends(get_db)):
    """Like guard: stops likes at the first sign of a block and checks every few likes that they land."""
    return cengine.guard_status(db)


@router.post("/comments/like-guard/resume")
def like_guard_resume(db: Session = Depends(get_db)):
    """Owner action: start likes again after the guard stopped them (the next likes are checked sooner)."""
    cengine.resume_likes(db)
    db.commit()
    return cengine.guard_status(db)


@router.post("/comments/like-guard/check-now")
def like_guard_check(db: Session = Depends(get_db)):
    """Read like counts on Instagram now (no write): do the latest likes really land?"""
    from ..ig import account as igacct
    acct = igacct.active_account(db)
    if not acct:
        raise HTTPException(400, "Instagram is not connected")
    r = cengine.verify_likes(db, igacct.client_for(db, acct), force=True)
    db.commit()
    return {**cengine.guard_status(db), "result": r}


@router.get("/comments/stats")
def comment_stats(db: Session = Depends(get_db)):
    since = utcnow() - timedelta(days=1)
    acts = dict(db.query(CommentAction.action, func.count()).filter(CommentAction.status == "done",
                                                                    CommentAction.executed_at >= since).group_by(CommentAction.action))
    out = {"last_24h": {"received": db.query(Comment).filter(Comment.received_at >= since, Comment.origin == "live",
                                                             Comment.from_owner.is_(False)).count(),
                        "liked": acts.get("like", 0), "replied": acts.get("reply", 0)},
           "queued": db.query(CommentAction).filter_by(status="queued").count(),
           "needs_attention": db.query(Comment).filter_by(needs_owner=True).count(),
           "failed_24h": db.query(CommentAction).filter(CommentAction.status == "failed", CommentAction.executed_at >= since).count()}
    out["queue"] = cengine.queue_summary(db)
    out["limits"] = {"replies_per_hour": settings.get(db, "comments.max_ai_replies_per_hour"),
                     "replies_per_day": settings.get(db, "comments.max_ai_replies_per_day")}
    for k in FILTERS:
        out.setdefault("counts", {})[k] = FILTERS[k](db.query(Comment).filter(Comment.from_owner.is_(False),
                                                                              Comment.origin == ("historical" if k == "historical" else "live"))).count()
    return out


@router.get("/comments/{comment_id}")
def comment(comment_id: int, db: Session = Depends(get_db)):
    c = db.get(Comment, comment_id)
    if not c:
        raise HTTPException(404)
    return cdict(db, c, full=True)


def _get(db: Session, comment_id: int) -> Comment:
    c = db.get(Comment, comment_id)
    if not c:
        raise HTTPException(404)
    return c


def _owner_action(db: Session, c: Comment, action: str, payload: dict) -> dict:
    pol = cengine.POLICY_FOR[action]
    d = policy.evaluate(db, pol, owner_approved=True)
    if not d.allowed:
        raise HTTPException(403, d.reason)
    a = cengine.queue_action(db, c, action, payload, delay_s=0, initiated_by="owner")
    if not a and action != "unlike":
        raise HTTPException(409, f"{action} already queued or done for this comment")
    enqueue(db, "comment_action_execute", {}, priority=10, dedupe_key="sched:action_executor")
    activity.log(db, "community_engagement", f"Owner requested {action}", "ok", evidence={"comment_id": c.ig_comment_id})
    return {"queued": True}


class CatchUpIn(BaseModel):
    hours: int = Field(default=48, ge=0, le=cengine.CATCH_UP_MAX_HOURS)  # 0 = all old posts
    dry_run: bool = False
    redo_cancelled: bool = False  # also redo replies the owner cancelled himself


class CancelOldIn(BaseModel):
    older_than_hours: int = Field(default=24, ge=1, le=24 * 365)
    keep_likes: bool = True


@router.post("/comments/cancel-old")
def comments_cancel_old(body: CancelOldIn, db: Session = Depends(get_db)):
    return cengine.cancel_old(db, body.older_than_hours, body.keep_likes)


@router.post("/comments/catch-up")
def catch_up(body: CatchUpIn, db: Session = Depends(get_db)):
    """Owner action: like and (where appropriate) reply to recent comments written before Instagram was connected."""
    return cengine.catch_up(db, body.hours, dry_run=body.dry_run, redo_cancelled=body.redo_cancelled)


class LikeScanIn(BaseModel):
    hours: int = Field(default=48, ge=0, le=cengine.CATCH_UP_MAX_HOURS)  # 0 = all posts
    dry_run: bool = False


@router.post("/comments/like-scan")
def like_scan(body: LikeScanIn, db: Session = Depends(get_db)):
    """Owner button: scan the posts' comments of the chosen period and like every one that has no like yet."""
    return cengine.like_scan(db, body.hours, dry_run=body.dry_run)


@router.post("/comments/{comment_id}/like")
def like(comment_id: int, db: Session = Depends(get_db)):
    c = _get(db, comment_id)
    return _owner_action(db, c, "like", {})


@router.post("/comments/{comment_id}/unlike")
def unlike(comment_id: int, db: Session = Depends(get_db)):
    c = _get(db, comment_id)
    return _owner_action(db, c, "unlike", {})


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=300)


@router.post("/comments/{comment_id}/reply")
def owner_reply(comment_id: int, body: ReplyIn, db: Session = Depends(get_db)):
    """Owner-written (or owner-approved draft) public reply. Still a PUBLIC reply - never a DM."""
    c = db.get(Comment, comment_id)
    if not c:
        raise HTTPException(404)
    qc = quality.check(db, c, body.text, c.understanding or {})
    hard = [b for b in qc.blocking if b.startswith(("contains", "mentions credentials", "claims a DM", "a reply was already"))]
    if hard:
        raise HTTPException(400, "; ".join(hard))
    cengine.cancel_pending(db, c, "owner replaced the AI reply", actions=("reply",))
    for a in db.query(CommentAction).filter_by(comment_id=c.id, action="reply", status="cancelled"):
        a.idempotency_key = f"{a.idempotency_key}:x{a.id}"
    db.flush()
    if c.ai_reply_text and c.ai_reply_text.strip() != body.text.strip():
        voice.record_correction(db, c.text, c.ai_reply_text, body.text, intent=c.intent)
    elif c.ai_reply_text:
        db.add(VoiceExample(comment_text=c.text, reply_text=body.text, language=c.language, intent=c.intent, source="owner_approved"))
    return _owner_action(db, c, "reply", {"text": body.text.strip()})


class CorrectIn(BaseModel):
    better_reply: str | None = Field(default=None, max_length=300)
    note: str | None = Field(default=None, max_length=500)
    correct_intent: str | None = Field(default=None, max_length=40)


@router.post("/comments/{comment_id}/correct")
def correct(comment_id: int, body: CorrectIn, db: Session = Depends(get_db)):
    """One-click correction: teaches the voice profile (retrieval memory) without retraining."""
    c = db.get(Comment, comment_id)
    if not c:
        raise HTTPException(404)
    voice.record_correction(db, c.text, c.ai_reply_text, body.better_reply, body.note, body.correct_intent or c.intent)
    if body.correct_intent:
        c.intent = body.correct_intent
    db.add(Lesson(kind="reply_corrected", summary=body.note or "Owner corrected an AI reply",
                  evidence={"comment": c.text, "ai_reply": c.ai_reply_text, "better": body.better_reply,
                            "intent": body.correct_intent}, epistemic="observed", confidence="high"))
    activity.log(db, "brand_voice", "Owner correction recorded", "ok")
    return {"ok": True}


@router.post("/comments/{comment_id}/dismiss")
def dismiss(comment_id: int, db: Session = Depends(get_db)):
    c = db.get(Comment, comment_id)
    if not c:
        raise HTTPException(404)
    c.needs_owner = False
    return {"ok": True}


@router.post("/comments/{comment_id}/cancel")
def cancel(comment_id: int, db: Session = Depends(get_db)):
    c = db.get(Comment, comment_id)
    if not c:
        raise HTTPException(404)
    n = cengine.cancel_pending(db, c, "cancelled by owner")
    return {"cancelled": n}


# --------------------------------------------------------------------------- audience
@router.get("/audience")
def audience(db: Session = Depends(get_db)):
    since = utcnow() - timedelta(days=90)
    rows = db.query(Comment.language, Comment.sentiment, Comment.intent).filter(Comment.received_at >= since,
                                                                               Comment.from_owner.is_(False)).all()
    return {"window_days": 90, "total": len(rows), "languages": Counter(r[0] or "unknown" for r in rows),
            "sentiment": Counter(r[1] or "unclassified" for r in rows), "intents": Counter(r[2] or "unclassified" for r in rows).most_common(20),
            "note": "Aggregates only - no individual audience profiles are built."}


@router.get("/audience/requests")
def requests_(db: Session = Depends(get_db)):
    return [row(r, ["key", "label", "mentions", "distinct_commenters", "examples", "first_seen", "last_seen", "genuine"])
            for r in db.query(RequestCluster).order_by(RequestCluster.distinct_commenters.desc())]


@router.post("/audience/requests/refresh")
def requests_refresh(db: Session = Depends(get_db)):
    return icontent.audience_requests(db)


# --------------------------------------------------------------------------- brand voice + facts
class KnowledgeIn(BaseModel):
    text: str = Field(min_length=1, max_length=2_000_000)
    filename: str = Field(default="", max_length=300)
    replace: bool = True


@router.post("/voice/import")
def voice_import(body: KnowledgeIn, db: Session = Depends(get_db)):
    """Owner uploads a TXT/Markdown or JSON knowledge base (personality, rules, comment -> reply examples)."""
    from ..comments import knowledge
    try:
        r = knowledge.import_knowledge(db, body.text, body.filename, replace=body.replace)
    except ValueError as e:
        raise HTTPException(400, str(e))
    activity.log(db, "brand_voice", "Owner knowledge base imported", "ok",
                 result=f"{r['examples']} examples, {r['persona_chars']} characters of rules")
    return r


@router.get("/voice/knowledge")
def voice_knowledge(db: Session = Depends(get_db)):
    from ..comments import knowledge
    return knowledge.summary(db)


class PersonaIn(BaseModel):
    text: str = Field(default="", max_length=12000)


@router.put("/voice/persona")
def voice_persona(body: PersonaIn, db: Session = Depends(get_db)):
    from .. import settings as st
    st.set_(db, "voice.persona", body.text.strip())
    return {"ok": True, "chars": len(body.text.strip())}


@router.get("/voice")
def voice_view(db: Session = Depends(get_db)):
    return {"profile": voice.profile(db),
            "examples": [row(e, ["id", "comment_text", "reply_text", "language", "intent", "source", "created_at", "active"])
                         for e in db.query(VoiceExample).order_by(VoiceExample.id.desc()).limit(200)],
            "phrases": [row(p, ["id", "phrase", "kind", "note"]) for p in db.query(VoicePhrase)],
            "lessons": [row(lesson, ["id", "kind", "summary", "evidence", "epistemic", "confidence", "created_at", "needs_review"])
                        for lesson in db.query(Lesson).order_by(Lesson.id.desc()).limit(100)],
            "provenance": dict(db.query(ReplyRecord.provenance, func.count()).group_by(ReplyRecord.provenance).all())}


class ExampleIn(BaseModel):
    comment_text: str = Field(max_length=500)
    reply_text: str = Field(max_length=300)
    intent: str | None = None


@router.post("/voice/examples")
def add_example(body: ExampleIn, db: Session = Depends(get_db)):
    from ..comments.lang import detect
    db.add(VoiceExample(comment_text=body.comment_text, reply_text=body.reply_text, intent=body.intent,
                        language=detect(body.reply_text)["language"], source="owner_seed"))
    return {"ok": True}


@router.delete("/voice/examples/{ex_id}")
def del_example(ex_id: int, db: Session = Depends(get_db)):
    e = db.get(VoiceExample, ex_id)
    if e:
        e.active = False
    return {"ok": True}


class PhraseIn(BaseModel):
    phrase: str = Field(min_length=1, max_length=200)
    kind: str = Field(pattern=r"^(preferred|disliked|banned)$")


@router.post("/voice/phrases")
def add_phrase(body: PhraseIn, db: Session = Depends(get_db)):
    db.add(VoicePhrase(phrase=body.phrase.strip(), kind=body.kind))
    return {"ok": True}


@router.delete("/voice/phrases/{pid}")
def del_phrase(pid: int, db: Session = Depends(get_db)):
    p = db.get(VoicePhrase, pid)
    if p:
        db.delete(p)
    return {"ok": True}


class GFactIn(BaseModel):
    key: str = Field(pattern=r"^[a-z_]{2,40}$")
    value: str = Field(min_length=1, max_length=500)


@router.get("/facts")
def facts(db: Session = Depends(get_db)):
    return [row(f, ["id", "key", "value", "scope", "media_id", "asset_id", "verified", "source", "created_at"])
            for f in db.query(Fact).order_by(Fact.id.desc()).limit(500)]


@router.post("/facts")
def add_fact(body: GFactIn, db: Session = Depends(get_db)):
    from ..comments.facts import MEDIA_SPECIFIC
    if body.key in MEDIA_SPECIFIC:
        raise HTTPException(400, f"'{body.key}' must be set per video/photo (open the post or asset to verify it)")
    db.add(Fact(key=body.key, value=body.value, scope="global", verified=True, source="owner"))
    return {"ok": True}


@router.delete("/facts/{fid}")
def del_fact(fid: int, db: Session = Depends(get_db)):
    f = db.get(Fact, fid)
    if f:
        db.delete(f)
    return {"ok": True}


_ = iso
