import { post, useApi } from "../api";
import { Badge, Button, Card, Empty, Loading, Page, Table } from "../components/ui";
import { useI18n } from "../i18n";

const DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export default function Dna() {
  const { t } = useI18n();
  const { data, loading, reload } = useApi<any>("/api/dna");
  if (loading) return <Loading />;
  const dna = data?.dna || {};
  const pt = data?.posting_times || {};
  const heat: Record<string, any> = {};
  (pt.heatmap || []).forEach((c: any) => { heat[`${c.dow}-${c.hour}`] = c; });
  const run = async (k: string) => { await post("/api/jobs/run", { kind: k }); setTimeout(reload, 2500); };
  return (
    <Page title={t("Content DNA")} subtitle={dna.method || "Computed automatically from your measured posts."} actions={<><Button onClick={() => run("content_dna")}>Recompute DNA</Button><Button onClick={() => run("posting_times")}>Recompute posting times</Button></>}>
      <Card title={`Findings (${dna.posts_with_metrics ?? 0} measured posts)`} pad={false}>
        <Table rows={dna.findings || []} empty="Not enough measured posts yet (each group needs ≥3)." cols={[
          { key: "feature", label: "Feature", render: (r) => r.feature.replace(/_/g, " ") },
          { key: "metric", label: "Metric" },
          { key: "ratio", label: "Median ratio (with / without)", render: (r) => <span className="num">×{r.ratio}</span> },
          { key: "ci", label: "90% CI", render: (r) => <span className="num">{r.ci90[0]} – {r.ci90[1]}</span> },
          { key: "n", label: "n (with/without)", render: (r) => `${r.n_a}/${r.n_b}` },
          { key: "v", label: "Verdict", render: (r) => <Badge tone={r.verdict.startsWith("positive") ? "ok" : r.verdict.startsWith("negative") ? "bad" : "muted"}>{r.verdict}</Badge> },
        ]} />
        <div className="px-4 pb-3 text-[11px] text-muted">Correlation, not causation. Use Experiments to test a finding.</div>
      </Card>
      <Card title="Best posting times — your data, Bahrain time" right={<Badge>{pt.confidence || "insufficient"}</Badge>}>
        {pt.heatmap?.length ? (
          <div className="overflow-x-auto">
            <table className="text-[10px]"><thead><tr><th />{Array.from({ length: 24 }, (_, h) => <th key={h} className="px-0.5 font-normal text-muted">{h}</th>)}</tr></thead>
              <tbody>{DOW.map((d, di) => (
                <tr key={d}><td className="pe-2 text-muted">{d}</td>{Array.from({ length: 24 }, (_, h) => { const c = heat[`${di}-${h}`]; const v = c ? Math.min(2, c.relative_median) / 2 : 0;
                  return <td key={h} title={c ? `n=${c.n}, ×${c.relative_median} vs median` : "no posts"} className="h-5 w-5 rounded-sm" style={{ background: c ? `rgba(229,37,69,${0.15 + v * 0.85})` : "var(--surface2)" }} />; })}</tr>
              ))}</tbody></table>
          </div>
        ) : <Empty>{pt.note || "No measured posts yet."}</Empty>}
        <div className="mt-3 flex flex-wrap gap-2">{pt.windows?.map((w: any, i: number) => <Badge key={i} tone="accent">{DOW[w.dow]} {w.start_hour}:00–{w.end_hour}:00 · ×{w.relative_median} · n={w.n} · {w.confidence}</Badge>)}</div>
        <div className="mt-2 text-[11px] text-muted">{pt.basis}</div>
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Content fatigue">
          <div className="text-sm">{data?.fatigue?.note || "Not computed yet."}</div>
          <div className="mt-2 flex flex-wrap gap-1">{data?.fatigue?.signals?.map((s: any, i: number) => <Badge key={i} tone="warn">{s.type.replace(/_/g, " ")} {s.value || ""} {s.count || s.pairs || ""}</Badge>)}</div>
        </Card>
        <Card title="Follower conversion">
          <div className="text-xs text-muted">{data?.conversion?.note}</div>
          <div className="mt-2 text-sm">Median follows per 1k views: <b className="num">{data?.conversion?.median_follows_per_1k_views ?? "N/A"}</b></div>
          {data?.conversion?.weak_conversion_high_views?.map((w: any) => <div key={w.media_id} className="text-xs">High views, weak follows: {w.permalink ? <a className="text-accent2" href={w.permalink} target="_blank" rel="noreferrer">post #{w.media_id}</a> : `#${w.media_id}`} — {w.follows_per_1k_views}/1k</div>)}
        </Card>
      </div>
    </Page>
  );
}
