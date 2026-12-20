import { useEffect, useMemo, useState } from "react";
import { NavLink, useSearchParams } from "react-router-dom";
import { Brain, ExternalLink, Heart, HeartOff, Search, Send, SlidersHorizontal } from "lucide-react";
import { bh, patch, post, useApi } from "../api";
import { Badge, Button, Card, Drawer, Empty, ErrorBox, Flag, JsonView, Loading, Meter, Page, Stat, statusTone, Tabs, Thumb, Toggle } from "../components/ui";
import { useI18n } from "../i18n";
import { LikeGuardBanner } from "../components/LikeGuard";

const FILTERS: [string, string][] = [["all", "All"], ["new", "New"], ["attention", "Needs me"], ["questions", "Questions"], ["business", "Business"],
  ["replied", "Auto-replied"], ["liked", "Auto-liked"], ["drafted", "Drafts"], ["positive", "Positive"], ["negative", "Negative"], ["spam", "Spam"],
  ["failed", "Failed"], ["historical", "Old (learning only)"]];
const TIER_TONE: Record<string, string> = { first_time: "muted", returning: "accent", regular: "ok", superfan: "best" };
const sentFlag = (s?: string) => (s === "positive" ? "go" : s === "negative" ? "stop" : s === "mixed" ? "wait" : "off") as "go" | "stop" | "wait" | "off";

function Initial({ name }: { name?: string }) {
  const ch = (name || "?").replace(/^[._\d]+/, "").charAt(0).toUpperCase() || "?";
  return <span className="num flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-surface2 text-[14px] font-semibold text-muted">{ch}</span>;
}

function CommentDetail({ id, onChange }: { id: number; onChange: () => void }) {
  const { t } = useI18n();
  const { data: c, reload } = useApi<any>(`/api/comments/${id}`, [id]);
  const b = useApi<any>(`/api/brain/comment/${id}`, [id]);
  const [text, setText] = useState("");
  const [better, setBetter] = useState("");
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { setText(c?.ai_reply_text || ""); }, [c?.id, c?.ai_reply_text]);
  if (!c) return <Loading />;
  const act = async (fn: () => Promise<any>) => { setErr(null); try { await fn(); reload(); b.reload(); onChange(); } catch (e: any) { setErr(e.message); } };
  const u = c.understanding || {};
  const tr = u.brain;
  const who = b.data?.dossier?.who;
  const postNow = b.data?.dossier?.this_post_now;
  const mood = postNow?.mood || {};
  const sc = u.self_check;
  return (
    <div className="space-y-4">
      <div className="flex gap-3">
        <Initial name={c.username} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2 text-[13px]">
            <b className="font-semibold"><bdi>@{c.username || t("unknown")}</bdi></b>
            {who?.tier && <Badge tone={TIER_TONE[who.tier] || "muted"}>{t(who.tier.replace("_", " "))}</Badge>}
            <span className="text-muted">{bh(c.timestamp || c.received_at)}</span>
          </div>
          <p className="mt-1 text-[16px] leading-relaxed" dir="auto">{c.text || <span className="text-muted">GIF / sticker</span>}</p>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {c.intent && <Badge tone="accent">{c.intent.replaceAll("_", " ")}</Badge>}
            {c.sentiment && <Badge tone={c.sentiment === "positive" ? "ok" : c.sentiment === "negative" ? "bad" : "muted"}>{t(c.sentiment)}</Badge>}
            {c.language && <Badge>{c.language}{c.dialect ? ` ${c.dialect}` : ""}</Badge>}
            {c.risk && c.risk !== "low" && <Badge tone="warn">{t("risk")} {c.risk}</Badge>}
            {c.confidence != null && <Badge>{Math.round(c.confidence * 100)}%</Badge>}
          </div>
        </div>
      </div>

      <div className="flex gap-3 rounded-[10px] border border-line p-2.5">
        <Thumb src={c.media?.thumb} className="h-16 w-11 shrink-0 rounded" />
        <div className="min-w-0 text-[12.5px]">
          <div className="text-muted">{t("On the post")}</div>
          <div className="line-clamp-2" dir="auto">{c.media?.caption || "–"}</div>
          {c.permalink && <a href={c.permalink} target="_blank" rel="noreferrer" className="mt-0.5 inline-flex items-center gap-1 text-muted hover:text-fg">{t("Open on Instagram")} <ExternalLink size={11} /></a>}
        </div>
      </div>

      <Card title={<span className="inline-flex items-center gap-2"><Brain size={15} /> {t("How the brain read it")}</span>}
        right={sc?.verdict ? <Badge tone={sc.verdict === "post" ? "ok" : sc.verdict === "rewrite" ? "warn" : "muted"}>{t("Self-check")}: {t(sc.verdict === "like_only" ? "like only" : sc.verdict)}{sc.rewritten ? ` (${t("rewritten")})` : ""}</Badge> : null}>
        {u.meaning && <p className="mb-2 text-[13.5px]" dir="auto">{u.meaning}</p>}
        {tr?.steps?.length ? (
          <ol className="space-y-1.5 border-s border-line ps-3">
            {tr.steps.map((s: string, i: number) => <li key={i} className="relative text-[13px] text-muted" dir="auto"><span className="absolute -start-[17px] top-[7px] h-2 w-2 rounded-full border border-line bg-bg" />{s}</li>)}
          </ol>
        ) : <p className="text-[13px] text-muted">{t("This comment was handled before the brain existed. New comments show every step here.")}</p>}
        <div className="mt-3 border-t border-line pt-2.5 text-[13px]">
          <b>{(c.decision || "–").replaceAll("_", " ")}</b> <span className="text-muted" dir="auto">{c.decision_reason}</span>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            <Badge tone={statusTone(c.like_status)}>{t("like")}: {c.like_status}</Badge>
            <Badge tone={statusTone(c.reply_status)}>{t("reply")}: {c.reply_status}</Badge>
            {c.needs_owner && <Badge tone="warn">{t("needs you")}</Badge>}
          </div>
          {c.escalation_reason && <div className="mt-1 text-warn" dir="auto">{c.escalation_reason}</div>}
        </div>
      </Card>

      {(who || postNow) && (
        <div className="grid gap-3 sm:grid-cols-2">
          {who && (
            <Card title={t("Who is this")} right={c.username ? <NavLink to={`/brain?person=${encodeURIComponent(c.username)}`} className="text-[12px] text-muted hover:text-fg">{t("Profile")}</NavLink> : null}>
              <div className="space-y-1 text-[13px]">
                <div className="flex justify-between"><span className="text-muted">{t("Earlier comments")}</span><b className="num">{who.earlier_comments ?? 0}</b></div>
                {who.posts_commented != null && <div className="flex justify-between"><span className="text-muted">{t("On posts")}</span><b className="num">{who.posts_commented}</b></div>}
                {who.first_seen && <div className="flex justify-between"><span className="text-muted">{t("First seen")}</span><span className="num">{bh(who.first_seen)}</span></div>}
                {!!who.replies_they_got?.length && (
                  <div className="pt-1">
                    <div className="text-[12px] text-muted">{t("Replies they already got")}</div>
                    {who.replies_they_got.slice(0, 3).map((r: any, i: number) => <div key={i} className="truncate" dir="auto">↳ {r.text}</div>)}
                  </div>
                )}
              </div>
            </Card>
          )}
          {postNow && (
            <Card title={t("This post right now")}>
              <div className="space-y-2 text-[13px]">
                <div className="flex justify-between"><span className="text-muted">{t("Comments")}</span><b className="num">{postNow.comments_total}</b></div>
                <Meter parts={[{ value: mood.positive || 0, tone: "ok" }, { value: (mood.neutral || 0) + (mood.mixed || 0), tone: "muted" }, { value: mood.negative || 0, tone: "bad" }]} />
                {!!postNow.questions?.length && (
                  <div>
                    <div className="text-[12px] text-muted">{t("People keep asking about")}</div>
                    {postNow.questions.slice(0, 3).map((q: any) => <div key={q.about} className="flex justify-between"><span>{t(q.about)}</span><span className="num text-muted">{q.asked} ({q.still_open} {t("open")})</span></div>)}
                  </div>
                )}
                {postNow.replies_paused_until && <Badge tone="warn">{t("replies paused on this post")}</Badge>}
              </div>
            </Card>
          )}
        </div>
      )}

      <Card title={t("Reply in public")}>
        <textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} dir="auto" placeholder={t("Write a public reply…")} />
        <div className="mt-2 flex flex-wrap gap-2">
          <Button kind="primary" small onClick={() => act(() => post(`/api/comments/${id}/reply`, { text }))}><Send size={13} /> {t("Post reply")}</Button>
          <Button small onClick={() => act(() => post(`/api/comments/${id}/like`))}><Heart size={13} /> {t("Like")}</Button>
          <Button small onClick={() => act(() => post(`/api/comments/${id}/unlike`))}><HeartOff size={13} /> {t("Unlike")}</Button>
          <Button small onClick={() => act(() => post(`/api/comments/${id}/cancel`))}>{t("Cancel pending")}</Button>
          {c.needs_owner && <Button small onClick={() => act(() => post(`/api/comments/${id}/dismiss`))}>{t("Mark handled")}</Button>}
        </div>
        <p className="mt-1.5 text-[12px] text-muted">{t("Editing the draft and posting it teaches your style. Private messages are not possible in this app.")}</p>
        <ErrorBox error={err} />
      </Card>

      {c.ai_reply_text && (
        <Card title={t("Teach a better reply")}>
          <div className="space-y-2">
            <input placeholder={t("How you would say it")} value={better} onChange={(e) => setBetter(e.target.value)} dir="auto" />
            <input placeholder={t("Optional note, e.g. never say bro to brands")} value={note} onChange={(e) => setNote(e.target.value)} dir="auto" />
            <Button small onClick={() => act(async () => { await post(`/api/comments/${id}/correct`, { better_reply: better || null, note: note || null }); setBetter(""); setNote(""); })}>{t("Save correction")}</Button>
          </div>
        </Card>
      )}

      <Card title={t("What happened")}>
        {c.actions?.length ? c.actions.map((a: any) => (
          <div key={a.id} className="flex items-start justify-between gap-2 border-b border-line/50 py-1.5 text-[12.5px] last:border-0">
            <span dir="auto">{a.action} {a.payload?.text && <i className="text-muted">"{a.payload.text}"</i>} <span className="text-muted">({a.initiated_by})</span></span>
            <span className="text-end"><Badge tone={statusTone(a.status)}>{a.status}</Badge> <span className="text-muted">{a.cancel_reason || a.error}</span></span>
          </div>
        )) : <span className="text-[12.5px] text-muted">{t("No actions yet")}</span>}
        {c.replies?.map((r: any) => <div key={r.ig_comment_id} className="mt-1 text-[12.5px]" dir="auto">{t("Reply on Instagram")}: "{r.text}" <Badge>{r.provenance}</Badge></div>)}
      </Card>
      <details><summary className="cursor-pointer text-[12px] text-muted">{t("Raw evidence")}</summary><JsonView value={u} /></details>
    </div>
  );
}

function Controls({ onQueued }: { onQueued: () => void }) {
  const { t } = useI18n();
  const s = useApi<any>("/api/settings");
  const stats = useApi<any>("/api/comments/stats", [], 20000);
  const [cuHours, setCuHours] = useState(48);
  const [cuPreview, setCuPreview] = useState<any>(null);
  const [catchUp, setCatchUp] = useState("");
  const [lsHours, setLsHours] = useState(48);
  const [lsPreview, setLsPreview] = useState<any>(null);
  const [lsMsg, setLsMsg] = useState("");
  const [sure, setSure] = useState(false);
  const st = s.data || {};
  const toggle = async (k: string, v: any) => { await patch("/api/settings", { [k]: v }); s.reload(); };
  const q = stats.data?.queue;
  return (
    <Card>
      <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
        <Toggle big on={!!st["comments.autonomous"]} onChange={(v) => toggle("comments.autonomous", v)} label={<b className="font-semibold">{t("Autonomous comments")}</b>} />
        <Toggle on={!!st["comments.auto_like"]} onChange={(v) => toggle("comments.auto_like", v)} label={t("Automatic likes")} />
        <Toggle on={!!st["comments.auto_reply"]} onChange={(v) => toggle("comments.auto_reply", v)} label={t("Automatic replies")} />
        <Toggle on={st["comments.reply_mode"] === "all"} onChange={(v) => toggle("comments.reply_mode", v ? "all" : "selective")} label={t("Reply to every comment")} />
        <Toggle on={!!st["comments.follow_up_replies"]} onChange={(v) => toggle("comments.follow_up_replies", v)} label={t("Follow-up replies")} />
        <Toggle on={!!st["comments.moderation"]} onChange={(v) => toggle("comments.moderation", v)} label={t("Hide obvious spam")} />
        <Toggle on={!!st["comments.reply_to_emoji"]} onChange={(v) => toggle("comments.reply_to_emoji", v)} label={t("Reply to emoji comments")} />
        <Toggle on={!!st["comments.reply_to_gif"]} onChange={(v) => toggle("comments.reply_to_gif", v)} label={t("Reply to GIF comments")} />
        <Toggle on={!!st["comments.reply_to_spam"]} onChange={(v) => toggle("comments.reply_to_spam", v)} label={t("Reply to spam (never scams)")} />
        {s.data && !st["autopilot.enabled"] && <Badge tone="warn">{t("Autopilot is off: nothing is sent")}</Badge>}
      </div>
      <div className="mt-3 grid gap-3 border-t border-line pt-3 md:grid-cols-2">
        <div className="space-y-1.5">
          <div className="text-[13px] font-semibold">{t("Catch up on old comments")}</div>
          <div className="flex flex-wrap items-center gap-2">
            <select className="!w-auto" value={cuHours} onChange={(e) => { setCuHours(Number(e.target.value)); setCuPreview(null); }}>
              <option value={48}>{t("Last 48 hours")}</option><option value={168}>{t("Last 7 days")}</option>
              <option value={720}>{t("Last 30 days")}</option><option value={0}>{t("All old posts")}</option>
            </select>
            {!cuPreview
              ? <Button small onClick={async () => setCuPreview(await post("/api/comments/catch-up", { hours: cuHours, dry_run: true }))}>{t("Check how many")}</Button>
              : cuPreview.would_queue === 0 ? <Button small onClick={() => setCuPreview(null)}>OK</Button>
              : <Button small kind="primary" onClick={async () => { const r = await post("/api/comments/catch-up", { hours: cuHours }); setCatchUp(`✓ ${t("{n} comments queued").replace("{n}", String(r.queued))}`); setCuPreview(null); onQueued(); }}>
                  {t("Start: like and reply to {n}").replace("{n}", String(cuPreview.would_queue))}</Button>}
          </div>
          <p className="text-[12px] text-muted" dir="auto">{cuPreview
            ? (cuPreview.would_queue === 0 ? `✓ ${t("Nothing left: every comment was already liked, replied to or decided on")}` : `${cuPreview.explain || cuPreview.would_queue} - ~$${cuPreview.estimated_cost_usd} AI. ${t("Hourly and daily limits still apply.")}`)
            : catchUp || t("Likes and replies to comments that got none. Comments you already answered are skipped.")}</p>
        </div>
        <div className="space-y-1.5">
          <div className="text-[13px] font-semibold">{t("Like scan")}</div>
          <div className="flex flex-wrap items-center gap-2">
            <select className="!w-auto" value={lsHours} onChange={(e) => { setLsHours(Number(e.target.value)); setLsPreview(null); setLsMsg(""); }}>
              <option value={48}>{t("Last 2 days")}</option><option value={720}>{t("Last month")}</option><option value={0}>{t("All posts")}</option>
            </select>
            {!lsPreview
              ? <Button small onClick={async () => { setLsMsg(""); setLsPreview(await post("/api/comments/like-scan", { hours: lsHours, dry_run: true })); }}>{t("Scan posts")}</Button>
              : lsPreview.would_queue === 0 ? <Button small onClick={() => setLsPreview(null)}>OK</Button>
              : <Button small kind="primary" onClick={async () => { const r = await post("/api/comments/like-scan", { hours: lsHours }); setLsMsg(r.blocked ? r.blocked : `✓ ${t("{n} comments queued").replace("{n}", String(r.queued))}`); setLsPreview(null); onQueued(); }}>
                  {t("Like {n} comments").replace("{n}", String(lsPreview.would_queue))}</Button>}
          </div>
          <p className="text-[12px] text-muted" dir="auto">{lsPreview
            ? (lsPreview.would_queue === 0 ? `✓ ${t("Every comment in this period already has a like")}` : `${lsPreview.explain}. ${t("Smart pacing spreads the likes over the hour.")}`)
            : lsMsg || t("Likes every comment of the period that has no like yet. Spam and negative comments are skipped.")}</p>
        </div>
      </div>
      {q && (
        <div className="mt-3 flex flex-wrap items-center gap-3 border-t border-line pt-3 text-[12.5px]">
          <span className="font-semibold">{t("Waiting")}</span>
          <Flag state="go" label={`${t("new")}: ${q.reply.new} ${t("replies")}, ${q.like.new} ${t("likes")}`} />
          <Flag state="wait" label={`${t("old")}: ${q.reply.old} ${t("replies")}, ${q.like.old} ${t("likes")}`} />
          <span className="text-muted">{t("limit")} {stats.data.limits?.replies_per_hour}/h, {stats.data.limits?.replies_per_day}/{t("day")}</span>
          {q.reply.old > 0 && (
            <Button small kind="danger" onClick={async () => {
              if (!sure) { setSure(true); setTimeout(() => setSure(false), 6000); return; }
              setSure(false);
              await post("/api/comments/cancel-old", { older_than_hours: 24, keep_likes: true }); stats.reload(); onQueued();
            }}>{sure ? t("Press again: cancel {n} old replies (likes stay)").replace("{n}", String(q.reply.old)) : t("Cancel old replies")}</Button>
          )}
        </div>
      )}
    </Card>
  );
}

export default function Comments() {
  const { t } = useI18n();
  const [sp, setSp] = useSearchParams();
  const [f, setF] = useState(sp.get("f") || "all");
  const [sel, setSel] = useState<number | null>(sp.get("c") ? Number(sp.get("c")) : null);
  const [q, setQ] = useState("");
  const [showControls, setShowControls] = useState(() => { try { return localStorage.getItem("akgs.inbox.controls") !== "0"; } catch { return true; } });
  const [wide, setWide] = useState(() => window.matchMedia("(min-width: 1280px)").matches);
  useEffect(() => {
    const mq = window.matchMedia("(min-width: 1280px)");
    const on = () => setWide(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  // "All" includes older comments the app only learns from (it never likes/replies to those automatically)
  const list = useApi<any>(`/api/comments?limit=100${f !== "all" ? `&filter=${f}` : "&live_only=false"}`, [f], 20000);
  const stats = useApi<any>("/api/comments/stats", [], 20000);
  const guard = useApi<any>("/api/comments/like-guard", [], 15000);
  const items = useMemo(() => {
    const s = q.trim().toLowerCase();
    const all = list.data?.items || [];
    return s ? all.filter((c: any) => `${c.text} ${c.username} ${c.ai_reply_text || ""}`.toLowerCase().includes(s)) : all;
  }, [list.data, q]);
  useEffect(() => { if (wide && !sel && items.length) setSel(items[0].id); }, [wide, items, sel]);
  const pick = (id: number) => { setSel(id); const n = new URLSearchParams(sp); n.set("c", String(id)); setSp(n, { replace: true }); };
  const changed = () => { list.reload(); stats.reload(); };
  return (
    <Page title={t("Inbox")} subtitle={t("Public comments only. Direct Messages are never read, sent or stored.")}
      actions={<Button small kind="ghost" onClick={() => { setShowControls(!showControls); try { localStorage.setItem("akgs.inbox.controls", showControls ? "0" : "1"); } catch { /* */ } }}>
        <SlidersHorizontal size={14} /> {showControls ? t("Hide controls") : t("Show controls")}</Button>}>
      {stats.data && <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat label={t("Received 24h")} value={stats.data.last_24h.received} /><Stat label={t("Liked 24h")} value={stats.data.last_24h.liked} />
        <Stat label={t("Replied 24h")} value={stats.data.last_24h.replied} /><Stat label={t("Queued")} value={stats.data.queued} />
        <Stat label={t("Needs you")} value={stats.data.needs_attention} accent={!!stats.data.needs_attention} />
      </div>}
      <LikeGuardBanner g={guard.data} onChange={guard.reload} />
      {showControls && <Controls onQueued={changed} />}
      <Tabs tabs={FILTERS.map(([k, l]) => ({ key: k, label: <>{t(l)}{stats.data?.counts?.[k] ? <span className="num ms-1.5 text-[11px] opacity-60">{stats.data.counts[k]}</span> : null}</> }))} value={f} onChange={(k) => { setF(k); setSel(null); }} />
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
        <div className="min-w-0 space-y-2">
          <div className="relative">
            <Search size={15} className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-muted" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("Search these comments")} className="!ps-9" dir="auto" />
          </div>
          {list.loading ? <Loading /> : !items.length ? <Empty>{t("No comments in this view.")}</Empty> : (
            <div className="card divide-y divide-line/60 overflow-hidden">
              {items.map((c: any) => (
                <button key={c.id} onClick={() => pick(c.id)}
                  className={`flex w-full gap-3 px-3 py-2.5 text-start transition-colors ${sel === c.id ? "bg-surface2" : "hover:bg-surface2/50"}`}>
                  <Thumb src={c.media?.thumb} className="h-12 w-8 shrink-0 rounded" />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-2 text-[12px] text-muted">
                      <span className="truncate"><bdi>@{c.username || "–"}</bdi> - {bh(c.timestamp || c.received_at)}{c.origin === "historical" && ` - ${t("old, learning only")}`}</span>
                      <Flag state={sentFlag(c.sentiment)} />
                    </div>
                    <div className="truncate text-[13.5px]" dir="auto">{c.text || "GIF"}</div>
                    {c.ai_reply_text && <div className="truncate text-[12.5px] text-muted" dir="auto">↳ {c.ai_reply_text}</div>}
                    <div className="mt-1 flex flex-wrap gap-1">
                      {c.intent && <Badge>{c.intent.replaceAll("_", " ")}</Badge>}
                      {c.like_status !== "none" && <Badge tone={statusTone(c.like_status)}>♥ {c.like_status}</Badge>}
                      {c.reply_status !== "none" && <Badge tone={statusTone(c.reply_status)}>{t("reply")} {c.reply_status}</Badge>}
                      {c.needs_owner && <Badge tone="warn">{t("needs you")}</Badge>}
                    </div>
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>
        {wide ? (
          <div className="min-w-0">
            <div className="sticky top-4">{sel ? <div className="card max-h-[calc(100vh-150px)] overflow-y-auto p-4"><CommentDetail id={sel} onChange={changed} /></div> : <Empty>{t("Pick a comment to see how the brain read it.")}</Empty>}</div>
          </div>
        ) : sel ? (
          <Drawer open wide onClose={() => setSel(null)} title={t("Public comment")}><CommentDetail id={sel} onChange={changed} /></Drawer>
        ) : null}
      </div>
    </Page>
  );
}
