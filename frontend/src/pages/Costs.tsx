import { useState } from "react";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { patch, post, put, useApi } from "../api";
import { Badge, Button, Card, ErrorBox, Field, Loading, Page, Stat, Table, Toggle } from "../components/ui";
import { useI18n } from "../i18n";

const MODELS: Record<string, string> = { anthropic: "claude-opus-5-5", openai: "", gemini: "", ollama: "llama3.2-vision" };

export default function Costs() {
  const { t } = useI18n();
  const prov = useApi<any>("/api/ai/providers");
  const costs = useApi<any>("/api/ai/costs", [], 30000);
  const s = useApi<any>("/api/settings");
  const [keys, setKeys] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState<string | null>(null);
  if (prov.loading || costs.loading || !s.data) return <Loading />;
  if (!costs.data || !prov.data) return <Page title={t("AI Costs")}><ErrorBox error={costs.error || prov.error || "Could not load costs"} /></Page>;
  const b = costs.data.budget;
  const routing = s.data["ai.routing"] || {};
  return (
    <Page title={t("AI Costs")} subtitle={prov.data.note}>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Spent today" value={`$${b.spent_today.toFixed(4)}`} sub={`budget $${b.daily_budget}`} accent={b.daily_exhausted} />
        <Stat label="Spent this month" value={`$${b.spent_month.toFixed(4)}`} sub={`budget $${b.monthly_budget}`} />
        <Stat label="AI errors (30d)" value={costs.data.errors} />
        <Stat label="Status" value={b.daily_exhausted || b.monthly_exhausted ? "Paused" : "Within budget"} sub="Deterministic work continues at the limit" />
      </div>
      <Card title="Budgets">
        <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
          <Field label="Daily limit (USD) · 0 = AI off"><input type="number" step="0.5" defaultValue={s.data["ai.daily_budget_usd"]} onBlur={(e) => patch("/api/settings", { "ai.daily_budget_usd": Number(e.target.value) }).then(costs.reload)} /></Field>
          <Field label="Monthly limit (USD) · 0 = AI off"><input type="number" step="1" defaultValue={s.data["ai.monthly_budget_usd"]} onBlur={(e) => patch("/api/settings", { "ai.monthly_budget_usd": Number(e.target.value) }).then(costs.reload)} /></Field>
          <div className="col-span-2 space-y-2 pt-4">
            <Toggle on={!!s.data["ai.allow_cloud_text"]} onChange={(v) => patch("/api/settings", { "ai.allow_cloud_text": v }).then(s.reload)} label="Allow cloud AI for text (comments, captions, strategy)" />
            <Toggle on={!!s.data["ai.allow_cloud_media"]} onChange={(v) => patch("/api/settings", { "ai.allow_cloud_media": v }).then(s.reload)} label="Allow sending video frames / thumbnails to cloud AI (vehicle recognition)" />
          </div>
        </div>
      </Card>
      <Card title="Providers (keys are stored encrypted on this computer)">
        <ErrorBox error={msg} />
        <div className="space-y-3">
          {prov.data.providers.map((p: any) => (
            <div key={p.name} className="flex flex-wrap items-end gap-3 rounded-lg bg-surface2 p-3">
              <div className="w-28"><b className="capitalize">{p.name}</b><div className="text-[11px] text-muted">{p.local ? "local" : "cloud"} · {p.has_key ? "key saved" : p.local ? "no key needed" : "no key"}</div></div>
              <Toggle on={p.enabled} onChange={async (v) => { if (v && !p.local && !confirm(`Enable ${p.name}? Comment text (and frames, if allowed) will be sent to ${p.name}.`)) return; await put(`/api/ai/providers/${p.name}`, { enabled: v }); prov.reload(); }} label="Enabled" />
              {!p.local ? <div className="min-w-56 flex-1"><Field label="API key"><input type="password" placeholder={p.has_key ? "•••••• (saved)" : "paste key"} value={keys[p.name] || ""} onChange={(e) => setKeys({ ...keys, [p.name]: e.target.value })} /></Field></div>
                : <div className="min-w-56 flex-1"><Field label="Ollama URL"><input defaultValue={p.options?.base_url} onBlur={(e) => put(`/api/ai/providers/${p.name}`, { enabled: p.enabled, base_url: e.target.value })} /></Field></div>}
              {!p.local && <Button small onClick={async () => { await put(`/api/ai/providers/${p.name}`, { enabled: p.enabled, api_key: keys[p.name] }); setKeys({ ...keys, [p.name]: "" }); prov.reload(); }}>Save key</Button>}
            </div>
          ))}
        </div>
      </Card>
      <Card title="Model routing per task (provider:model)">
        <div className="grid gap-2 md:grid-cols-2">
          {Object.entries(routing).map(([k, v]: any) => (
            <Field key={k} label={k.replace(/_/g, " ")}><input defaultValue={v} onBlur={(e) => patch("/api/settings", { "ai.routing": { ...routing, [k]: e.target.value } }).then(s.reload)} /></Field>
          ))}
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted">Defaults: lightweight Haiku for comment classification/replies, Opus for strategy, captions and vision. Example Ollama route: <code>ollama:{MODELS.ollama}</code>
          <Button small onClick={async () => { const r = await post("/api/ai/test/comment_reply"); setMsg(r.ok ? null : r.error); alert(r.ok ? `OK: ${r.provider}:${r.model}` : r.error); }}>Test comment route</Button></div>
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Spend by day (30d)">
          <ResponsiveContainer width="100%" height={180}><BarChart data={costs.data.by_day}><XAxis dataKey="day" tick={{ fill: "var(--muted)", fontSize: 10 }} /><YAxis tick={{ fill: "var(--muted)", fontSize: 10 }} /><Tooltip contentStyle={{ background: "var(--surface)" }} /><Bar dataKey="cost_usd" fill="#E52545" radius={[4, 4, 0, 0]} /></BarChart></ResponsiveContainer>
        </Card>
        <Card title="Per agent (today vs budget)">
          {Object.entries(b.per_agent).map(([k, v]: any) => <div key={k} className="flex justify-between text-xs"><span>{k}</span><span className="num">${v.spent_today} / ${v.budget}</span></div>)}
        </Card>
      </div>
      <Card title="By model (30d)" pad={false}>
        <Table rows={costs.data.by_model} cols={[{ key: "provider", label: "Provider" }, { key: "model", label: "Model" }, { key: "calls", label: "Calls" }, { key: "cache_hits", label: "Cache hits", render: (r) => <Badge tone="ok">{r.cache_hits}</Badge> }, { key: "input_tokens", label: "In tokens" }, { key: "output_tokens", label: "Out tokens" }, { key: "cost_usd", label: "Cost", render: (r) => `$${r.cost_usd}` }]} />
      </Card>
    </Page>
  );
}
