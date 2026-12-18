import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useApi } from "../api";
import { Card, Empty, Loading, Page, Stat } from "../components/ui";
import { useI18n } from "../i18n";

const toRows = (o: Record<string, number>) => Object.entries(o || {}).map(([k, v]) => ({ k, v }));

export default function Audience() {
  const { t } = useI18n();
  const { data, loading } = useApi<any>("/api/audience");
  if (loading) return <Loading />;
  if (!data?.total) return <Page title={t("Audience Intelligence")}><Empty>No public comments analysed yet.</Empty></Page>;
  return (
    <Page title={t("Audience Intelligence")} subtitle={data.note}>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label={`Comments (${data.window_days}d)`} value={data.total} />
        {toRows(data.sentiment).slice(0, 3).map((r) => <Stat key={r.k} label={`Sentiment: ${r.k}`} value={r.v} />)}
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Languages">
          <ResponsiveContainer width="100%" height={200}><BarChart data={toRows(data.languages)}><XAxis dataKey="k" tick={{ fill: "var(--muted)", fontSize: 11 }} /><YAxis tick={{ fill: "var(--muted)", fontSize: 10 }} /><Tooltip contentStyle={{ background: "var(--surface)" }} /><Bar dataKey="v" fill="#E52545" radius={[6, 6, 0, 0]} /></BarChart></ResponsiveContainer>
        </Card>
        <Card title="What people comment about (intent)">
          <ResponsiveContainer width="100%" height={260}><BarChart layout="vertical" data={(data.intents || []).map(([k, v]: any) => ({ k, v }))}><XAxis type="number" tick={{ fill: "var(--muted)", fontSize: 10 }} /><YAxis type="category" dataKey="k" width={150} tick={{ fill: "var(--muted)", fontSize: 10 }} /><Tooltip contentStyle={{ background: "var(--surface)" }} /><Bar dataKey="v" fill="#E52545" radius={[0, 6, 6, 0]} /></BarChart></ResponsiveContainer>
        </Card>
      </div>
      <Tagged />
    </Page>
  );
}

// posts by other accounts that tagged @akhuzai (official /tags edge; read-only - the app never acts on others' posts)
function Tagged() {
  const { data } = useApi<any>("/api/tagged");
  return (
    <Card title="Posts that tag you · البوستات اللي تاقّتك">
      {data?.items?.length ? (
        <div className="space-y-1 text-sm">
          {data.items.slice(0, 40).map((r: any) => (
            <div key={r.id} className="flex flex-wrap items-center gap-2 border-b border-line/60 pb-1" dir="auto">
              <b>@{r.username || "?"}</b><span className="text-xs text-muted">{r.type} · {(r.timestamp || "").slice(0, 10)} · ♥ {r.likes ?? "N/A"} · 💬 {r.comments ?? "N/A"}</span>
              <span className="min-w-0 flex-1 truncate text-xs">{r.caption}</span>
              {r.permalink && <a className="text-xs text-accent2" href={r.permalink} target="_blank" rel="noreferrer">open</a>}
            </div>
          ))}
        </div>
      ) : data === undefined || data === null ? <div className="p-3 text-sm text-muted">Loading… (Instagram can take a while)</div>
        : <Empty>{data?.note || "No posts tag you yet."}</Empty>}
    </Card>
  );
}
