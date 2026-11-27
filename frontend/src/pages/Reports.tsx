import { bh, post, useApi } from "../api";
import { Badge, Button, Card, Empty, Loading, Page } from "../components/ui";
import { useI18n } from "../i18n";

export default function Reports() {
  const { t } = useI18n();
  const { data, loading, reload } = useApi<any[]>("/api/reports");
  const strat = useApi<any[]>("/api/strategy");
  return (
    <Page title={t("Reports")} actions={<><Button onClick={async () => { await post("/api/reports/monthly"); reload(); }}>Generate monthly report</Button><Button onClick={async () => { await post("/api/strategy/review"); strat.reload(); }}>Review strategy now</Button></>}>
      <Card title="Versioned strategy (draft updates never overwrite an approved version)">
        {strat.data?.length ? strat.data.map((v) => (
          <details key={v.id} className="border-b border-line py-2" open={v === strat.data![0]}>
            <summary className="cursor-pointer text-sm">v{v.version} · <Badge tone={v.status === "approved" ? "ok" : v.status === "draft" ? "accent" : "muted"}>{v.status}</Badge> · {bh(v.created_at)} · confidence {v.confidence}</summary>
            <div className="mt-2 space-y-1 text-xs">
              <div><b>Why changed:</b> {v.reason}</div><div><b>Expected outcome:</b> {v.expected_outcome}</div><div><b>Evaluate on:</b> {bh(v.evaluate_on)}</div>
              <ul className="list-disc ps-4">{v.content.pillars?.map((p: any, i: number) => <li key={i}>{p.pillar} <Badge>{p.epistemic}</Badge> <span className="text-muted">{p.evidence}</span></li>)}</ul>
              {v.status === "draft" && <Button small kind="primary" onClick={async () => { await post(`/api/strategy/${v.version}/approve`); strat.reload(); }}>Approve this version</Button>}
            </div>
          </details>
        )) : <Empty>No strategy versions yet.</Empty>}
      </Card>
      <Card title="Generated files">
        {loading ? <Loading /> : !data?.length ? <Empty>No reports generated yet.</Empty> : data.map((r) => <div key={r.name} className="flex justify-between border-b border-line/60 py-1.5 text-sm"><a className="text-accent2" href={r.url}>{r.name}</a><span className="text-xs text-muted">{bh(r.modified)}</span></div>)}
      </Card>
    </Page>
  );
}
