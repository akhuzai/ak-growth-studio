import { useState } from "react";
import { bh, fmt, post, useApi } from "../api";
import { Badge, Button, Card, Copy, Empty, ErrorBox, Field, Loading, Page, Thumb } from "../components/ui";
import { useI18n } from "../i18n";
import { AssetDetail } from "./Library";

const LABEL: Record<string, string> = { publish_first: "Publish First", publish_second: "Publish Second", publish_third: "Publish Third", save_for_later: "Save for Later", needs_editing: "Needs Editing" };
const DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export default function PublishNext() {
  const { t } = useI18n();
  const { data, loading, reload } = useApi<any>("/api/publish-next");
  const queue = useApi<any>("/api/publish-queue");
  const [sel, setSel] = useState<number | null>(null);
  const [sched, setSched] = useState<Record<number, string>>({});
  const [err, setErr] = useState<string | null>(null);
  if (loading) return <Loading />;
  const groups = Object.keys(LABEL).map((k) => ({ k, items: (data?.items || []).filter((i: any) => i.bucket === k) }));
  return (
    <Page title={t("Publish Next")} subtitle={data?.note} actions={<Button onClick={async () => { await post("/api/publish-next/refresh"); reload(); }}>Re-rank now</Button>}>
      <ErrorBox error={err} />
      <div className="text-xs text-muted">Publishing mode: <Badge tone="accent">{queue.data?.mode}</Badge> {queue.data?.mode === "prepare_only" && "— the app prepares everything; you post manually (change in Automation Settings)."}</div>
      {!data?.items?.length && <Empty>No analysed unpublished videos yet.</Empty>}
      {groups.filter((g) => g.items.length).map((g) => (
        <Card key={g.k} title={LABEL[g.k]}>
          <div className="space-y-3">
            {g.items.map((r: any) => (
              <div key={r.asset_id} className="flex flex-col gap-3 rounded-xl bg-surface2 p-3 sm:flex-row">
                <button onClick={() => setSel(r.asset_id)}><Thumb src={`/api/files/asset/${r.asset_id}`} className="h-40 w-24 rounded-lg" /></button>
                <div className="min-w-0 flex-1 space-y-1.5 text-sm">
                  <div className="flex flex-wrap items-center gap-2"><b>{r.filename}</b><Badge tone="accent" title="internal ranking, not a probability">score {r.opportunity_score}</Badge><Badge>confidence {r.confidence}</Badge></div>
                  <ul className="list-disc ps-4 text-xs text-muted">{r.reasons.map((x: string) => <li key={x}>{x}</li>)}</ul>
                  <div className="text-xs">Window: {r.window ? `${DOW[r.window.dow]} ${r.window.start_hour}:00–${r.window.end_hour}:00 Bahrain (n=${r.window.n})` : "not enough data yet"}{r.cover != null && ` · cover @ ${r.cover}s`}</div>
                  {r.estimate && <div className="text-xs">Estimate ({r.estimate.metric}): <span className="num">{fmt(r.estimate.conservative)} / {fmt(r.estimate.typical)} / {fmt(r.estimate.optimistic)}</span> <span className="text-muted">conservative / typical / optimistic — {r.estimate.basis}</span></div>}
                  {!!r.editing?.length && <div className="text-xs text-warn">Editing: {r.editing.join(" · ")}</div>}
                  {r.caption && <div className="rounded-lg bg-bg p-2"><pre className="whitespace-pre-wrap font-sans text-xs">{r.caption}</pre><Copy text={r.caption} /></div>}
                  {queue.data?.mode !== "prepare_only" && r.caption && (
                    <div className="flex flex-wrap items-end gap-2">
                      <Field label="Schedule (Bahrain time)"><input type="datetime-local" value={sched[r.asset_id] || ""} onChange={(e) => setSched({ ...sched, [r.asset_id]: e.target.value })} /></Field>
                      <Button small kind="primary" onClick={async () => { setErr(null); try { await post("/api/publish-queue", { asset_id: r.asset_id, caption: r.caption, scheduled_for: sched[r.asset_id] || null }); queue.reload(); } catch (e: any) { setErr(e.message); } }}>Approve & queue</Button>
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        </Card>
      ))}
      {!!queue.data?.items?.length && (
        <Card title="Publishing queue (owner-approved)">
          {queue.data.items.map((p: any) => <div key={p.id} className="flex justify-between border-b border-line py-1.5 text-xs"><span>Asset #{p.asset_id} · {p.trial ? "Trial Reel · " : ""}{bh(p.scheduled_for)}</span><span><Badge>{p.status}</Badge> {p.error && <span className="text-bad">{p.error}</span>}</span></div>)}
        </Card>
      )}
      {sel && <AssetDetail id={sel} onClose={() => setSel(null)} />}
    </Page>
  );
}
