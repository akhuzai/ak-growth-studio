import { useState } from "react";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { bh, fmt, useApi } from "../api";
import { Badge, Card, Empty, ErrorBox, Loading, Page, Stat, Table, Tabs, Thumb } from "../components/ui";
import { useI18n } from "../i18n";
import { KindBadge } from "./Reels";

const RANGES = ["today", "yesterday", "7d", "14d", "30d", "90d", "all", "custom"];

export function RedArea({ data, x = "t", y = "v", height = 220 }: { data: any[]; x?: string; y?: string; height?: number }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <AreaChart data={data} margin={{ left: 0, right: 8, top: 8 }}>
        <defs><linearGradient id="rg" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#E52545" stopOpacity={0.55} /><stop offset="100%" stopColor="#E52545" stopOpacity={0} /></linearGradient></defs>
        <CartesianGrid stroke="var(--line)" vertical={false} />
        <XAxis dataKey={x} tickFormatter={(v) => bh(v).split(",")[0]} tick={{ fill: "var(--muted)", fontSize: 10 }} minTickGap={30} />
        <YAxis tick={{ fill: "var(--muted)", fontSize: 10 }} width={44} tickFormatter={(v) => fmt(v)} domain={["auto", "auto"]} />
        <Tooltip contentStyle={{ background: "var(--surface)", border: "1px solid var(--line)", borderRadius: 8 }} labelFormatter={(v: any) => bh(String(v))} formatter={(v: any) => fmt(v)} />
        <Area type="monotone" dataKey={y} stroke="#E52545" strokeWidth={2} fill="url(#rg)" />
      </AreaChart>
    </ResponsiveContainer>
  );
}

export default function Analytics() {
  const { t } = useI18n();
  const [range, setRange] = useState("30d");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const q = range === "custom" && from && to ? `range=custom&start=${from}&end=${to}` : `range=${range}`;
  const { data: d, error, loading } = useApi<any>(`/api/analytics?${q}`, [q]);
  return (
    <Page title={t("Account Analytics")} subtitle="Instagram-only metrics from the official Graph API. Unavailable values show N/A — never zero.">
      <div className="flex flex-wrap items-center gap-2">
        <Tabs tabs={RANGES.map((r) => ({ key: r, label: r === "all" ? "All data" : r }))} value={range} onChange={setRange} />
        {range === "custom" && <div className="flex gap-2"><input type="date" value={from} onChange={(e) => setFrom(e.target.value)} /><input type="date" value={to} onChange={(e) => setTo(e.target.value)} /></div>}
      </div>
      {loading ? <Loading /> : error ? <ErrorBox error={error} /> : !d?.connected ? <Empty>Connect Instagram to see analytics.</Empty> : (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Stat label="Followers" value={d.followers.value} accent def={d.followers.definition} sub={d.followers.change_in_range != null ? `${d.followers.change_in_range >= 0 ? "+" : ""}${fmt(d.followers.change_in_range)} in range` : "range change N/A"} />
            {["views", "reach", "accounts_engaged"].map((k) => { const m = d.daily[k]; return <Stat key={k} label={m?.label || k} def={m?.definition} value={m?.total_in_range ?? (m?.available ? "see chart" : null)} sub={m?.note || (m?.last_capture ? `last capture ${bh(m.last_capture)}` : "not provided")} />; })}
          </div>
          <Card title="Followers (snapshots recorded by this app)" right={<span className="text-[11px] text-muted">Source: IG User followers_count · history starts when the app started recording</span>}>
            {d.followers_series.length > 1 ? <RedArea data={d.followers_series} /> : <Empty>Need at least two snapshots — taken automatically every 6 hours.</Empty>}
          </Card>
          <div className="grid gap-4 lg:grid-cols-2">
            {Object.entries(d.daily).map(([k, m]: any) => (
              <Card key={k} title={m.label} right={<Badge title={m.definition}>{m.period}</Badge>}>
                {m.series.length ? <RedArea data={m.series} height={160} /> : m.total_in_range != null
                  ? <div className="py-6 text-center text-sm"><div className="text-2xl font-semibold">{fmt(m.total_in_range)}</div><div className="mt-1 text-xs text-muted">Total for the range. Instagram gives this metric only as a period total, not as a daily chart.</div></div>
                  : <Empty>N/A — Instagram did not return this metric for the range.</Empty>}
                <div className="mt-2 text-[11px] text-muted">{m.definition} · {m.source}</div>
              </Card>
            ))}
          </div>
          <Card title="By content category (median views at equal post age)">
            {d.by_category.length ? (
              <ResponsiveContainer width="100%" height={200}>
                <BarChart data={d.by_category}><CartesianGrid stroke="var(--line)" vertical={false} /><XAxis dataKey="category" tick={{ fill: "var(--muted)", fontSize: 11 }} /><YAxis tick={{ fill: "var(--muted)", fontSize: 10 }} tickFormatter={(v) => fmt(v)} /><Tooltip contentStyle={{ background: "var(--surface)", border: "1px solid var(--line)" }} /><Bar dataKey="median_views" fill="#E52545" radius={[6, 6, 0, 0]} /></BarChart>
              </ResponsiveContainer>
            ) : <Empty>No measured posts in this range.</Empty>}
          </Card>
          <Card title={`Posts in range (${d.posts_summary.count}, ${d.posts_summary.measured} measured)`} pad={false}>
            <Table rows={d.posts} cols={[
              { key: "thumb", label: "", render: (r) => <Thumb src={r.thumb} className="h-14 w-9 rounded" /> },
              { key: "caption", label: "Post", render: (r) => <div className="max-w-xs truncate">{r.caption?.split("\n")[0] || "—"}<div className="text-[11px] text-muted">{bh(r.timestamp)} · {r.media_product_type} <KindBadge kind={r.reel_kind} /></div></div> },
              { key: "views", label: "Views @ equal age", render: (r) => <span className="num">{fmt(r.views_index.value)}<span className="text-[10px] text-muted"> {r.views_index.at_age_h ? `@${r.views_index.at_age_h}h` : ""}</span></span> },
              { key: "latest", label: "Views (latest)", render: (r) => <span className="num">{fmt(r.views_latest)}</span> },
              { key: "likes", label: "Likes", render: (r) => <span className="num">{fmt(r.like_count)}</span> },
              { key: "comments", label: "Comments", render: (r) => <span className="num">{fmt(r.comments_count)}</span> },
              { key: "stage", label: "Momentum", render: (r) => r.momentum?.stage ? <Badge tone={r.momentum.hot ? "accent" : "muted"}>{r.momentum.stage.replace(/_/g, " ")}</Badge> : "—" },
              { key: "level", label: "Analysis", render: (r) => <Badge tone={r.analysis_level === "full" ? "ok" : "warn"}>{r.analysis_level}</Badge> },
            ]} />
          </Card>
        </>
      )}
    </Page>
  );
}
