import { bh, fmt, useApi } from "../api";
import { Badge, Card, Empty, Loading, Page, statusTone, Table } from "../components/ui";
import { useI18n } from "../i18n";

export default function TrialReels() {
  const { t } = useI18n();
  const { data, loading } = useApi<any>("/api/trial-reels");
  if (loading) return <Loading />;
  return (
    <Page title={t("Trial Reels")} subtitle={<>Capability: <Badge tone={statusTone(data?.capability)}>{data?.capability}</Badge> · Trial publishing {data?.allowed ? "authorized" : "not authorized"} (Automation Settings)</>}>
      <Card title="Trials" pad={false}>
        <Table rows={data?.items || []} empty="No Trial Reels found in the synced media." cols={[
          { key: "c", label: "Trial", render: (r) => <div className="max-w-xs truncate">{r.caption?.split("\n")[0]}<div className="text-[11px] text-muted">{bh(r.timestamp)}</div></div> },
          { key: "v", label: "Views", render: (r) => fmt(r.metrics?.views?.value) },
          { key: "s", label: "Skip rate", render: (r) => r.metrics?.reels_skip_rate?.available ? `${r.metrics.reels_skip_rate.value}%` : "N/A" },
          { key: "sh", label: "Shares", render: (r) => fmt(r.metrics?.shares?.value) },
          { key: "st", label: "Stage", render: (r) => r.momentum?.stage || "—" },
        ]} />
      </Card>
      <Card title="Honest manual workflow">
        <ol className="list-decimal space-y-1 ps-5 text-sm text-muted">{data?.manual_workflow?.map((s: string) => <li key={s}>{s}</li>)}</ol>
      </Card>
      {!data?.items?.length && <Empty>When Trial Reels exist on the account, the app compares them and recommends which ones look promising for wider sharing — the decision stays yours.</Empty>}
    </Page>
  );
}
