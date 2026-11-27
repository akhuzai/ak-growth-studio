import { bh, fmt, post, useApi } from "../api";
import { Badge, Button, Card, Empty, Loading, Page, Table, Thumb } from "../components/ui";
import { useI18n } from "../i18n";

const tone = (s: string) => (["early_breakout", "accelerating", "second_wave", "sustained_momentum"].includes(s) ? "accent" : s === "below_baseline" ? "warn" : "muted");

export default function Viral() {
  const { t } = useI18n();
  const { data, loading, reload } = useApi<any>("/api/viral", [], 60000);
  if (loading) return <Loading />;
  const items = (data?.items || []).sort((a: any, b: any) => (b.z ?? -99) - (a.z ?? -99));
  return (
    <Page title={t("Viral Radar")} subtitle={data?.method} actions={<Button onClick={async () => { await post("/api/jobs/run", { kind: "viral_radar" }); setTimeout(reload, 3000); }}>Run now</Button>}>
      <Card title="Reels by momentum" pad={false}>
        <Table rows={items} empty="Momentum is computed once posts have at least two insight snapshots." cols={[
          { key: "thumb", label: "", render: (r) => <Thumb src={r.thumb} className="h-14 w-9 rounded" /> },
          { key: "caption", label: "Post", render: (r) => <div className="max-w-xs"><div className="truncate">{r.caption || "—"}</div><div className="text-[11px] text-muted">{bh(r.timestamp)} {r.permalink && <a className="text-accent2" href={r.permalink} target="_blank" rel="noreferrer">open</a>}</div></div> },
          { key: "stage", label: "Stage", render: (r) => <Badge tone={tone(r.stage)}>{r.stage.replace(/_/g, " ")}</Badge> },
          { key: "z", label: "Robust z vs same-age posts", render: (r) => <span className="num">{r.z ?? "n/a"} <span className="text-[10px] text-muted">(n={r.baseline_n})</span></span> },
          { key: "v", label: "Views/hour", render: (r) => <span className="num">{fmt(r.velocity_vph)}</span> },
          { key: "a", label: "Acceleration", render: (r) => <span className="num">{r.acceleration ?? "n/a"}</span> },
          { key: "s", label: "Share velocity", render: (r) => <span className="num">{r.share_velocity ?? "N/A"}</span> },
          { key: "age", label: "At age", render: (r) => `${r.at_age_h}h` },
        ]} />
      </Card>
      <Card title="Follow-up ideas generated from momentum (incl. second waves)">
        {data?.ideas?.length ? <ul className="space-y-2 text-sm">{data.ideas.map((i: any) => <li key={i.id} className="rounded-lg bg-surface2 p-3"><div className="font-medium">{i.title}</div><div className="text-xs text-muted">{i.description}</div></li>)}</ul> : <Empty>No momentum-driven ideas yet.</Empty>}
      </Card>
    </Page>
  );
}
