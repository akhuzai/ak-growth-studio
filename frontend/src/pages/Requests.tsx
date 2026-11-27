import { bh, post, useApi } from "../api";
import { Badge, Button, Card, Empty, Loading, Page } from "../components/ui";
import { useI18n } from "../i18n";

export default function Requests() {
  const { t } = useI18n();
  const { data, loading, reload } = useApi<any[]>("/api/audience/requests");
  return (
    <Page title={t("Audience Requests")} subtitle="Recurring requests clustered from public comments. 'Genuine demand' needs at least 3 different commenters; these become content ideas automatically."
      actions={<Button onClick={async () => { await post("/api/audience/requests/refresh"); reload(); }}>Recluster now</Button>}>
      {loading ? <Loading /> : !data?.length ? <Empty>No recurring requests detected yet.</Empty> : (
        <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
          {data.map((r) => (
            <Card key={r.key} title={<span className="capitalize">{r.label}</span>} right={r.genuine ? <Badge tone="ok">genuine demand</Badge> : <Badge>isolated</Badge>}>
              <div className="text-sm"><b className="num">{r.distinct_commenters}</b> people · {r.mentions} mentions</div>
              <div className="text-[11px] text-muted">first {bh(r.first_seen)} · last {bh(r.last_seen)}</div>
              <ul className="mt-2 space-y-1 text-xs text-muted">{r.examples?.slice(0, 4).map((e: string, i: number) => <li key={i} dir="auto">“{e}”</li>)}</ul>
            </Card>
          ))}
        </div>
      )}
    </Page>
  );
}
