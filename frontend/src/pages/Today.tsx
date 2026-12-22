import { Link } from "react-router-dom";
import { AlertTriangle, CheckCircle2, Clock, Eye, Lightbulb, Radar, Sparkles } from "lucide-react";
import { bh, fmt, useApi } from "../api";
import { Badge, Card, Copy, Empty, ErrorBox, Loading, Page, Stat, Thumb } from "../components/ui";
import { useI18n } from "../i18n";

export default function Today() {
  const { t } = useI18n();
  const { data: d, error, loading } = useApi<any>("/api/today", [], 60000);
  const act = useApi<any>("/api/activity?limit=12", [], 15000);
  const wk = useApi<any>("/api/doctor/week", [], 300000);
  if (loading) return <Loading />;
  if (error || !d) return <Page title={t("Daily Command Center")}><ErrorBox error={error} /></Page>;
  const s = d.summary;
  const rec = d.recommendation;
  return (
    <Page title={t("What should I do today?")} subtitle={<>Bahrain {d.day} · brief generated {bh(d.generated_at, false)} · {d.connected ? "account connected" : "Instagram not connected yet"}</>}>
      {!d.connected && <Card><div className="flex flex-wrap items-center justify-between gap-3 text-sm"><span>Connect your Instagram professional account to start the historical audit and comment monitoring.</span><Link to="/setup" className="rounded-lg bg-accent px-3 py-2 text-white">Open setup</Link></div></Card>}
      {wk.data?.best && (
        <Card title="This week's videos · فيديوهات هالأسبوع" right={<Link to="/doctor" className="text-xs text-accent2">Video Doctor →</Link>}>
          <div className="grid gap-3 text-sm md:grid-cols-2" dir="rtl">
            <div className="rounded-lg bg-ok/10 p-3"><div className="font-medium">🔥 الأقوى: {wk.data.best.x}x عادتك</div><div className="truncate text-xs text-muted" dir="auto">{wk.data.best.caption}</div><div className="mt-1">✅ {wk.data.best.why}</div><div className="font-medium">👉 {wk.data.best.do}</div></div>
            {wk.data.worst && <div className="rounded-lg bg-bad/10 p-3"><div className="font-medium">الأضعف: {wk.data.worst.x}x عادتك</div><div className="truncate text-xs text-muted" dir="auto">{wk.data.worst.caption}</div><div className="mt-1">❌ {wk.data.worst.why || "ما في سبب واضح من الأرقام"}</div><div className="font-medium">👉 {wk.data.worst.do}</div></div>}
          </div>
        </Card>
      )}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2" title={<span className="flex items-center gap-2"><Sparkles size={15} className="text-accent" /> Recommended to post</span>} right={<Link to="/next" className="text-xs text-accent2">All ranked →</Link>}>
          {rec ? (
            <div className="flex flex-col gap-4 sm:flex-row">
              <Thumb src={`/api/files/asset/${rec.asset_id}`} className="h-48 w-28 shrink-0 rounded-lg" />
              <div className="min-w-0 flex-1 space-y-2 text-sm">
                <div className="font-medium">{rec.filename}</div>
                <div className="flex flex-wrap gap-2 text-xs text-muted">
                  <span className="flex items-center gap-1"><Clock size={12} /> {rec.window ? `${["Mon","Tue","Wed","Thu","Fri","Sat","Sun"][rec.window.dow]} ${rec.window.start_hour}:00–${rec.window.end_hour}:00 (n=${rec.window.n}, ${rec.window.confidence})` : "no data-backed posting window yet"}</span>
                  {rec.cover_t != null && <span>cover frame @ {rec.cover_t}s</span>}
                </div>
                <ul className="list-disc space-y-0.5 ps-4 text-muted">{rec.reasons?.map((r: string) => <li key={r}>{r}</li>)}</ul>
                {rec.caption && <div className="rounded-lg bg-surface2 p-3"><pre className="whitespace-pre-wrap font-sans text-sm">{rec.caption}</pre><div className="mt-2"><Copy text={rec.caption} /></div></div>}
                {!!rec.editing?.length && <div className="text-xs text-muted"><b className="text-fg">Edit first:</b> {rec.editing.join(" · ")}</div>}
              </div>
            </div>
          ) : <Empty>No analysed unpublished video yet. Authorize a footage folder in <Link className="text-accent2" to="/library">Media Library</Link> and the agents will analyse it automatically.</Empty>}
        </Card>
        <Card title={<span className="flex items-center gap-2"><AlertTriangle size={15} className="text-warn" /> {t("Needs you")}</span>}>
          <div className="space-y-2 text-sm">
            <Link to="/comments?f=attention" className="flex justify-between rounded-lg bg-surface2 px-3 py-2"><span>Escalated public comments</span><b>{s.needs_you.escalated_comments}</b></Link>
            {s.needs_you.decisions.length ? s.needs_you.decisions.map((n: any, i: number) => <Link key={i} to="/notifications" className="block rounded-lg bg-surface2 px-3 py-2 text-xs">{n.title}</Link>) : <div className="text-xs text-muted">Nothing else needs your decision.</div>}
          </div>
        </Card>
      </div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Followers" value={d.followers} sub={d.followers_delta_24h == null ? "24h change: N/A (needs 2 snapshots)" : `${d.followers_delta_24h >= 0 ? "+" : ""}${fmt(d.followers_delta_24h)} in ~24h`} accent def="IG User followers_count snapshots recorded by this app" />
        <Stat label="New live comments (24h)" value={s.discovered.new_live_comments} sub={`${s.completed.likes} liked · ${s.completed.replies} replied`} />
        <Stat label="New posts detected (24h)" value={s.discovered.new_published_posts} sub={`${s.discovered.new_local_files} new local files`} />
        <Stat label="Operations (24h)" value={s.completed.operations_ok} sub={`${s.completed.failed_operations} failed`} />
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="AI summary — from recorded operations">
          <dl className="space-y-3 text-sm">
            <div><dt className="text-xs text-muted">Discovered</dt><dd>{s.discovered.new_published_posts} new post(s), {s.discovered.new_local_files} new local file(s), {s.discovered.new_live_comments} new comment(s)</dd></div>
            <div><dt className="text-xs text-muted">Completed</dt><dd>{s.completed.operations_ok} operations OK · {s.completed.likes} likes · {s.completed.replies} public replies</dd></div>
            <div><dt className="text-xs text-muted">Learned</dt><dd>{s.learned.owner_reply_examples} new examples from your own replies · {s.learned.lessons} lesson(s)</dd></div>
            <div><dt className="text-xs text-muted">Next</dt><dd className="text-xs text-muted">{s.next.map((n: any) => `${n.job} ${bh(n.at, false)}`).join(" · ")}</dd></div>
          </dl>
        </Card>
        <Card title={<span className="flex items-center gap-2"><Radar size={15} className="text-accent" /> Momentum alerts</span>} right={<Link to="/viral" className="text-xs text-accent2">Radar →</Link>}>
          {d.viral_alerts.length ? d.viral_alerts.map((v: any) => <div key={v.media_id} className="flex items-center justify-between py-1 text-sm"><span>{v.permalink ? <a href={v.permalink} target="_blank" rel="noreferrer" className="text-accent2">Post #{v.media_id}</a> : `Post #${v.media_id}`}</span><Badge tone="accent">{v.stage?.replace(/_/g, " ")}</Badge></div>)
            : <div className="text-sm text-muted">No unusual momentum right now.</div>}
          <div className="mt-4 border-t border-line pt-3">
            <div className="mb-1 flex items-center gap-1 text-xs text-muted"><Lightbulb size={12} /> Audience is asking for</div>
            {d.audience_requests.length ? d.audience_requests.map((r: any) => <Badge key={r.topic} tone="accent">{r.topic.replace(/_/g, " ")} · {r.people}</Badge>) : <div className="text-xs text-muted">No recurring request (≥3 people) yet.</div>}
          </div>
        </Card>
        <Card title="Today & upcoming">
          <div className="space-y-2 text-sm">
            {d.tasks_today.map((x: any, i: number) => <div key={i} className="flex justify-between gap-2"><span className="min-w-0 truncate" title={x.title}>{x.title}</span><Badge>{x.stage}</Badge></div>)}
            {d.upcoming_events.map((e: any, i: number) => <div key={i} className="flex justify-between text-xs"><span>📍 {e.title}</span><span className="text-muted">{bh(e.start)}</span></div>)}
            {d.sponsor_deadlines.map((e: any, i: number) => <div key={i} className="flex justify-between text-xs"><span>💼 {e.brand}</span><span className="text-warn">{bh(e.deadline)}</span></div>)}
            {!d.tasks_today.length && !d.upcoming_events.length && !d.sponsor_deadlines.length && <div className="text-xs text-muted">No tasks, events or deadlines scheduled. <Link to="/calendar" className="text-accent2">Plan the week →</Link></div>}
          </div>
        </Card>
      </div>
      <Card title="Live activity" right={<Link to="/activity" className="text-xs text-accent2">Full log →</Link>} pad={false}>
        <div className="divide-y divide-line/60 font-mono text-xs">
          {act.data?.items?.map((a: any) => (
            <div key={a.id} className="flex items-start gap-3 px-4 py-1.5">
              <span className="shrink-0 text-muted">[{bh(a.ts, false)}]</span>
              {a.status === "ok" ? <CheckCircle2 size={13} className="mt-0.5 shrink-0 text-ok" /> : <Eye size={13} className={`mt-0.5 shrink-0 ${a.status === "failed" ? "text-bad" : "text-warn"}`} />}
              <span className="flex-1">{a.task}{a.result ? <span className="text-muted"> — {a.result}</span> : null}</span>
              <span className="hidden shrink-0 text-muted sm:inline">{a.agent}</span>
            </div>
          ))}
          {!act.data?.items?.length && <div className="p-4 text-muted">No recorded operations yet.</div>}
        </div>
      </Card>
    </Page>
  );
}
