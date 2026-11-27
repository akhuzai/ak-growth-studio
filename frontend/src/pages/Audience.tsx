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
    </Page>
  );
}
