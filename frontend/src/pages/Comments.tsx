import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ExternalLink, Heart, HeartOff, Send } from "lucide-react";
import { bh, patch, post, useApi } from "../api";
import { Badge, Button, Card, Drawer, Empty, ErrorBox, JsonView, Loading, Page, Stat, statusTone, Tabs, Thumb, Toggle } from "../components/ui";
import { useI18n } from "../i18n";

const FILTERS = [["all", "All"], ["new", "New"], ["liked", "Auto-liked"], ["replied", "Auto-replied"], ["attention", "Needs me"], ["drafted", "Drafts"],
  ["questions", "Questions"], ["business", "Business"], ["positive", "Positive"], ["negative", "Negative"], ["spam", "Spam"], ["failed", "Failed"], ["historical", "Historical (learning)"]];

function CommentDrawer({ id, onClose, onChange }: { id: number; onClose: () => void; onChange: () => void }) {
  const { data: c, reload } = useApi<any>(`/api/comments/${id}`, [id]);
  const [text, setText] = useState("");
  const [better, setBetter] = useState("");
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { if (c?.ai_reply_text) setText(c.ai_reply_text); }, [c?.ai_reply_text]);
  if (!c) return <Drawer open onClose={onClose}><Loading /></Drawer>;
  const act = async (fn: () => Promise<any>) => { setErr(null); try { await fn(); reload(); onChange(); } catch (e: any) { setErr(e.message); } };
  return (
    <Drawer open onClose={onClose} title="Public comment">
      <div className="space-y-4 text-sm">
        <div className="flex gap-3">
          <Thumb src={c.media?.thumb} className="h-28 w-16 shrink-0 rounded" />
          <div className="min-w-0">
            <div className="text-xs text-muted">@{c.username || "unknown"} · {bh(c.timestamp || c.received_at)} · via {c.via}</div>
            <div className="mt-1 text-base" dir="auto">{c.text}</div>
            <div className="mt-1 text-[11px] text-muted">on: {c.media?.caption}</div>
            {c.permalink && <a href={c.permalink} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-accent2">Open post on Instagram <ExternalLink size={11} /></a>}
          </div>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <Badge>{c.language}{c.dialect ? ` · ${c.dialect}` : ""}</Badge><Badge tone={c.sentiment === "positive" ? "ok" : c.sentiment === "negative" ? "bad" : "muted"}>{c.sentiment}</Badge>
          <Badge tone="accent">{c.intent}</Badge><Badge>risk {c.risk}</Badge><Badge>conf {c.confidence?.toFixed?.(2)}</Badge><Badge>{c.classifier}</Badge>
        </div>
        <Card title="Decision">
          <div><b>{c.decision}</b> — <span className="text-muted">{c.decision_reason}</span></div>
          {c.escalation_reason && <div className="mt-1 text-warn">Escalated: {c.escalation_reason}</div>}
          <div className="mt-2 flex gap-2"><Badge tone={statusTone(c.like_status)}>like: {c.like_status}</Badge><Badge tone={statusTone(c.reply_status)}>reply: {c.reply_status}</Badge></div>
        </Card>
        <Card title="Reply (public)">
          <textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} dir="auto" placeholder="Write a public reply…" />
          <div className="mt-2 flex flex-wrap gap-2">
            <Button kind="primary" small onClick={() => act(() => post(`/api/comments/${id}/reply`, { text }))}><Send size={13} /> Post public reply</Button>
            <Button small onClick={() => act(() => post(`/api/comments/${id}/like`))}><Heart size={13} /> Like</Button>
            <Button small onClick={() => act(() => post(`/api/comments/${id}/unlike`))}><HeartOff size={13} /> Unlike</Button>
            <Button small onClick={() => act(() => post(`/api/comments/${id}/cancel`))}>Cancel pending</Button>
            {c.needs_owner && <Button small onClick={() => act(() => post(`/api/comments/${id}/dismiss`))}>Mark handled</Button>}
          </div>
          <div className="mt-1 text-[11px] text-muted">Editing the AI draft and posting it teaches the voice profile. Private replies / DMs are not possible in this app.</div>
          <ErrorBox error={err} />
        </Card>
        {c.ai_reply_text && (
          <Card title="Correct the AI (one step)">
            <div className="space-y-2">
              <input placeholder="Better reply (how you would say it)" value={better} onChange={(e) => setBetter(e.target.value)} dir="auto" />
              <input placeholder='Optional note, e.g. "never say bro to brands"' value={note} onChange={(e) => setNote(e.target.value)} />
              <Button small onClick={() => act(async () => { await post(`/api/comments/${id}/correct`, { better_reply: better || null, note: note || null }); setBetter(""); setNote(""); })}>Save correction</Button>
            </div>
          </Card>
        )}
        <Card title="Action history">
          {c.actions?.length ? c.actions.map((a: any) => <div key={a.id} className="flex justify-between border-b border-line/60 py-1 text-xs"><span>{a.action} {a.payload?.text && <i className="text-muted">“{a.payload.text}”</i>} · {a.initiated_by}</span><span><Badge tone={statusTone(a.status)}>{a.status}</Badge> {a.cancel_reason || a.error}</span></div>) : <span className="text-xs text-muted">No actions.</span>}
          {c.replies?.map((r: any) => <div key={r.ig_comment_id} className="mt-1 text-xs">Reply on Instagram: “{r.text}” <Badge>{r.provenance}</Badge></div>)}
        </Card>
        <details><summary className="cursor-pointer text-xs text-muted">Evidence (understanding, QC)</summary><JsonView value={c.understanding} /></details>
      </div>
    </Drawer>
  );
}

export default function Comments() {
  const { t } = useI18n();
  const [sp] = useSearchParams();
  const [f, setF] = useState(sp.get("f") || "all");
  const [sel, setSel] = useState<number | null>(null);
  const [catchUp, setCatchUp] = useState("");
  const [cuHours, setCuHours] = useState(48);
  const [cuPreview, setCuPreview] = useState<any>(null);
  const [sure, setSure] = useState(false);
  const [lsHours, setLsHours] = useState(48);
  const [lsPreview, setLsPreview] = useState<any>(null);
  const [lsMsg, setLsMsg] = useState("");
  // "All" includes older comments the app only learns from (it never likes/replies to those automatically)
  const list = useApi<any>(`/api/comments?limit=100${f !== "all" ? `&filter=${f}` : "&live_only=false"}`, [f], 20000);
  const stats = useApi<any>("/api/comments/stats", [], 20000);
  const s = useApi<any>("/api/settings");
  const toggle = async (k: string, v: boolean) => { await patch("/api/settings", { [k]: v }); s.reload(); };
  const st = s.data || {};
  return (
    <Page title={t("Public Comment Center")} subtitle="PUBLIC comments only. Direct Messages are never read, sent or stored.">
      <Card>
        <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
          <div className="flex items-center gap-2"><span className="text-xs font-bold tracking-wider">AUTONOMOUS COMMENTS</span><Toggle big on={!!st["comments.autonomous"]} onChange={(v) => toggle("comments.autonomous", v)} /></div>
          <Toggle on={!!st["comments.auto_like"]} onChange={(v) => toggle("comments.auto_like", v)} label="Automatic likes" />
          <Toggle on={!!st["comments.auto_reply"]} onChange={(v) => toggle("comments.auto_reply", v)} label="Automatic replies" />
          <Toggle on={!!st["comments.follow_up_replies"]} onChange={(v) => toggle("comments.follow_up_replies", v)} label="Follow-up replies" />
          <Toggle on={!!st["comments.moderation"]} onChange={(v) => toggle("comments.moderation", v)} label="Hide obvious spam" />
          <Toggle on={st["comments.reply_mode"] === "all"} onChange={async (v) => { await patch("/api/settings", { "comments.reply_mode": v ? "all" : "selective" }); s.reload(); }} label="Reply to every comment" />
          <Toggle on={!!st["comments.reply_to_emoji"]} onChange={(v) => toggle("comments.reply_to_emoji", v)} label="Reply to emoji comments" />
          <Toggle on={!!st["comments.reply_to_gif"]} onChange={(v) => toggle("comments.reply_to_gif", v)} label="Reply to GIF comments" />
          <Toggle on={!!st["comments.reply_to_spam"]} onChange={(v) => toggle("comments.reply_to_spam", v)} label="Reply to spam (never scams)" />
          {!st["autopilot.enabled"] && <Badge tone="warn">AUTOPILOT is OFF — nothing is sent</Badge>}
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-line pt-3 text-xs text-muted">
          <span className="font-semibold text-fg">Catch up · رجّع للكومنتات القديمة:</span>
          <select className="rounded-lg border border-line bg-surface2 px-2 py-1" value={cuHours} onChange={(e) => { setCuHours(Number(e.target.value)); setCuPreview(null); }}>
            <option value={48}>Last 48 hours · آخر يومين</option>
            <option value={168}>Last 7 days · آخر أسبوع</option>
            <option value={720}>Last 30 days · آخر شهر</option>
            <option value={0}>All old posts · كل البوستات القديمة</option>
          </select>
          {!cuPreview
            ? <Button small onClick={async () => { setCuPreview(await post("/api/comments/catch-up", { hours: cuHours, dry_run: true })); }}>Check how many · شوف كم كومنت</Button>
              : cuPreview.would_queue === 0 ? <Button small onClick={() => setCuPreview(null)}>OK</Button>
            : <Button small kind="primary" onClick={async () => { const r = await post("/api/comments/catch-up", { hours: cuHours }); setCatchUp(`✓ ${r.queued} comments queued for like/reply · انضافوا للطابور`); setCuPreview(null); list.reload(); stats.reload(); }}>
                Start: like & reply to {cuPreview.would_queue} · ابدا
              </Button>}
          <span dir="auto">{cuPreview
            ? (cuPreview.would_queue === 0 ? "✓ Nothing left - every comment was already liked, replied to or decided on · ما باقي شي" : `${cuPreview.explain || `${cuPreview.would_queue} comments`} · about $${cuPreview.estimated_cost_usd} of AI. Hourly and daily limits still apply.`)
            : catchUp || "Likes and replies to comments that got none. Comments you already answered are skipped. Same limits and checks as new comments."}</span>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-line pt-3 text-xs text-muted">
          <span className="font-semibold text-fg">Like scan · افحص اللايكات:</span>
          <select className="rounded-lg border border-line bg-surface2 px-2 py-1" value={lsHours} onChange={(e) => { setLsHours(Number(e.target.value)); setLsPreview(null); setLsMsg(""); }}>
            <option value={48}>Last 2 days · آخر يومين</option>
            <option value={720}>Last month · آخر شهر</option>
            <option value={0}>All posts · كل البوستات</option>
          </select>
          {!lsPreview
            ? <Button small onClick={async () => { setLsMsg(""); setLsPreview(await post("/api/comments/like-scan", { hours: lsHours, dry_run: true })); }}>Scan posts · افحص</Button>
            : lsPreview.would_queue === 0 ? <Button small onClick={() => setLsPreview(null)}>OK</Button>
            : <Button small kind="primary" onClick={async () => { const r = await post("/api/comments/like-scan", { hours: lsHours }); setLsMsg(r.blocked ? r.blocked : `✓ ${r.queued} comments queued for a like · انضافوا للطابور`); setLsPreview(null); list.reload(); stats.reload(); }}>
                Like {lsPreview.would_queue} comments · سوي لايك
              </Button>}
          <span dir="auto">{lsPreview
            ? (lsPreview.would_queue === 0 ? "✓ Every comment in this period already has a like · كلهم عليهم لايك" : `${lsPreview.explain}. No limit on the count; the hourly pacing still applies.`)
            : lsMsg || "Scans the posts' comments (yours too) and likes every one that has no like. Spam and negative comments are skipped."}</span>
        </div>
      </Card>
      {stats.data && <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat label="Received 24h" value={stats.data.last_24h.received} /><Stat label="Liked 24h" value={stats.data.last_24h.liked} />
        <Stat label="Replied 24h" value={stats.data.last_24h.replied} /><Stat label="Queued" value={stats.data.queued} /><Stat label="Needs you" value={stats.data.needs_attention} accent />
      </div>}
      {stats.data?.queue && (
        <Card>
          <div className="flex flex-wrap items-center gap-3 text-sm" dir="auto">
            <span className="font-semibold">Waiting · ينتظر:</span>
            <Badge tone="accent">New (under 6 h) · جديد: {stats.data.queue.reply.new} replies · {stats.data.queue.like.new} likes</Badge>
            <Badge>Old · قديم: {stats.data.queue.reply.old} replies · {stats.data.queue.like.old} likes</Badge>
            {stats.data.queue.reply.old > 0 && stats.data.queue.old_replies_clear_hours != null &&
              <span className="text-xs text-muted">old replies done in about {stats.data.queue.old_replies_clear_hours} h · new comments always go first</span>}
            <span className="text-xs text-muted">limit {stats.data.limits?.replies_per_hour}/h · {stats.data.limits?.replies_per_day}/day</span>
            {stats.data.queue.reply.old > 0 && (
              // two presses instead of a confirm() box (desktop webviews may not show browser dialogs)
              <Button small kind="danger" onClick={async () => {
                if (!sure) { setSure(true); setTimeout(() => setSure(false), 6000); return; }
                setSure(false);
                await post("/api/comments/cancel-old", { older_than_hours: 24, keep_likes: true }); stats.reload(); list.reload();
              }}>{sure ? `Press again: cancel ${stats.data.queue.reply.old} old replies (likes stay) · اضغط مرة ثانية` : "Cancel old replies · ألغِ القديم"}</Button>
            )}
          </div>
        </Card>
      )}
      <Tabs tabs={FILTERS.map(([k, l]) => ({ key: k, label: <>{l}{stats.data?.counts?.[k] ? <span className="ms-1 text-[10px] opacity-70">{stats.data.counts[k]}</span> : null}</> }))} value={f} onChange={setF} />
      {list.loading ? <Loading /> : !list.data?.items?.length ? <Empty>No comments in this view.</Empty> : (
        <div className="space-y-2">
          {list.data.items.map((c: any) => (
            <button key={c.id} onClick={() => setSel(c.id)} className="card flex w-full gap-3 p-3 text-start hover:border-accent">
              <Thumb src={c.media?.thumb} className="h-14 w-9 shrink-0 rounded" />
              <div className="min-w-0 flex-1">
                <div className="flex items-center justify-between text-[11px] text-muted"><span>@{c.username || "—"} · {bh(c.timestamp || c.received_at)}{c.origin === "historical" && <span className="ms-1 rounded bg-surface2 px-1">old · learning only</span>}</span><span>{c.handled_at && `handled ${bh(c.handled_at, false)}`}</span></div>
                <div className="truncate text-sm" dir="auto">{c.text}</div>
                {c.ai_reply_text && <div className="truncate text-xs text-muted" dir="auto">↳ {c.ai_reply_text}</div>}
                <div className="mt-1 flex flex-wrap gap-1">
                  <Badge tone="accent">{c.intent || "…"}</Badge>{c.sentiment && <Badge tone={c.sentiment === "positive" ? "ok" : c.sentiment === "negative" ? "bad" : "muted"}>{c.sentiment}</Badge>}
                  {c.like_status !== "none" && <Badge tone={statusTone(c.like_status)}>♥ {c.like_status}</Badge>}{c.reply_status !== "none" && <Badge tone={statusTone(c.reply_status)}>reply {c.reply_status}</Badge>}
                  {c.needs_owner && <Badge tone="warn">needs you</Badge>}{c.confidence != null && <Badge>{Math.round(c.confidence * 100)}%</Badge>}
                </div>
              </div>
            </button>
          ))}
        </div>
      )}
      {sel && <CommentDrawer id={sel} onClose={() => setSel(null)} onChange={() => { list.reload(); stats.reload(); }} />}
    </Page>
  );
}
