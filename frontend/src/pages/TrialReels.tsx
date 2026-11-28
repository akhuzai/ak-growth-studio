import { bh, fmt, post, useApi } from "../api";
import { Badge, Button, Card, Empty, Loading, Page, statusTone, Table } from "../components/ui";
import { useI18n } from "../i18n";

export default function TrialReels() {
  const { t } = useI18n();
  const { data, loading, reload } = useApi<any>("/api/trial-reels");
  const mark = async (id: number, is_trial: boolean) => { await post(`/api/media/${id}/trial`, { is_trial }); reload(); };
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
          { key: "x", label: "", render: (r) => <Button small onClick={() => mark(r.id, false)}>Not a trial</Button> },
        ]} />
      </Card>
      <div className="text-xs text-muted">{data?.how_detected}</div>
      {!!data?.candidates?.length && (
        <Card title={`Possible Trial Reels (${data.candidates.length}) — please confirm`} pad={false}>
          <Table rows={data.candidates} cols={[
            { key: "c", label: "Reel", render: (r) => <div className="max-w-xs truncate">{r.caption?.split("\n")[0] || "—"}<div className="text-[11px] text-muted">{bh(r.timestamp)}</div></div> },
            { key: "v", label: "Views", render: (r) => fmt(r.views_latest) },
            { key: "l", label: "Likes", render: (r) => fmt(r.like_count) },
            { key: "a", label: "", render: (r) => <div className="flex gap-1"><Button small kind="primary" onClick={() => mark(r.id, true)}>Yes, trial</Button><Button small onClick={() => mark(r.id, false)}>No</Button></div> },
          ]} />
        </Card>
      )}
      <Card title="Honest manual workflow">
        <ol className="list-decimal space-y-1 ps-5 text-sm text-muted">{data?.manual_workflow?.map((s: string) => <li key={s}>{s}</li>)}</ol>
      </Card>
      {!data?.items?.length && <Empty>When Trial Reels exist on the account, the app compares them and recommends which ones look promising for wider sharing — the decision stays yours.</Empty>}
    </Page>
  );
}
