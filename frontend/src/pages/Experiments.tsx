import { useState } from "react";
import { bh, patch, post, useApi } from "../api";
import { Badge, Button, Card, Empty, Field, Loading, Page } from "../components/ui";
import { useI18n } from "../i18n";

export default function Experiments() {
  const { t } = useI18n();
  const { data, loading, reload } = useApi<any[]>("/api/experiments");
  const media = useApi<any>("/api/media?limit=30");
  const [f, setF] = useState({ title: "", hypothesis: "", variable: "opening_hook", target_metric: "views", design: "observational", window_days: 7 });
  return (
    <Page title={t("Experiments")} subtitle="Hypothesis → target metric → baseline → window → result → limitations → conclusion. Controlled tests and observational comparisons are labelled separately; no causal claims without a controlled design.">
      <Card title="New experiment">
        <div className="grid gap-2 md:grid-cols-3">
          <Field label="Title"><input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
          <Field label="Variable"><select value={f.variable} onChange={(e) => setF({ ...f, variable: e.target.value })}>{["opening_hook", "cover", "duration", "editing_pace", "original_sound_vs_music", "caption_style", "posting_time", "vehicle_category", "structure"].map((v) => <option key={v}>{v}</option>)}</select></Field>
          <Field label="Target metric"><select value={f.target_metric} onChange={(e) => setF({ ...f, target_metric: e.target.value })}>{["views", "shares", "saved", "reach", "follows"].map((v) => <option key={v}>{v}</option>)}</select></Field>
          <div className="md:col-span-2"><Field label="Hypothesis"><input value={f.hypothesis} onChange={(e) => setF({ ...f, hypothesis: e.target.value })} /></Field></div>
          <Field label="Design"><select value={f.design} onChange={(e) => setF({ ...f, design: e.target.value })}><option>observational</option><option>controlled</option></select></Field>
        </div>
        <div className="mt-2"><Button kind="primary" onClick={async () => { if (f.title && f.hypothesis) { await post("/api/experiments", f); reload(); } }}>Create</Button></div>
      </Card>
      {loading ? <Loading /> : !data?.length ? <Empty>No experiments yet. The Experimentation Agent proposes some from Content DNA findings.</Empty> : data.map((e) => (
        <Card key={e.id} title={e.title} right={<div className="flex gap-1"><Badge tone={e.design === "controlled" ? "ok" : "muted"}>{e.design}</Badge><Badge tone={e.status === "completed" ? "ok" : e.status === "running" ? "accent" : "muted"}>{e.status}</Badge></div>}>
          <div className="space-y-1 text-sm">
            <div className="text-muted">{e.hypothesis}</div>
            <div className="text-xs">Variable <b>{e.variable}</b> · target <b>{e.target_metric}</b> · window {e.window_days}d · baseline {JSON.stringify(e.baseline)}</div>
            {e.conclusion && <div className="rounded-lg bg-surface2 p-2 text-xs"><b>Conclusion:</b> {e.conclusion}<div className="text-muted">Limitations: {e.limitations}</div></div>}
            {e.status === "proposed" && (
              <div className="flex flex-wrap items-center gap-2 pt-1">
                <select multiple className="h-20 max-w-md text-xs" onChange={(ev) => (e._sel = Array.from(ev.target.selectedOptions).map((o) => Number(o.value)))}>
                  {media.data?.items?.map((m: any) => <option key={m.id} value={m.id}>{bh(m.timestamp)} · {m.caption?.slice(0, 40)}</option>)}
                </select>
                <Button small onClick={async () => { await patch(`/api/experiments/${e.id}`, { ...e, media_ids: e._sel || [], status: "running" }); reload(); }}>Start with selected posts</Button>
              </div>
            )}
          </div>
        </Card>
      ))}
    </Page>
  );
}
