import { useState } from "react";
import { bh, post, useApi } from "../api";
import { Badge, Button, Card, Loading, Page, statusTone, Table } from "../components/ui";
import { useI18n } from "../i18n";

export default function Health() {
  const { t } = useI18n();
  const { data, loading, reload } = useApi<any>("/api/health", [], 30000);
  if (loading) return <Loading />;
  return (
    <Page title={t("Account Health")} subtitle={data?.shadowban_note} actions={<Button onClick={async () => { await post("/api/jobs/run", { kind: "health_check" }); setTimeout(reload, 2000); }}>Check now</Button>}>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Verified problems">{data?.verified_problems?.length ? data.verified_problems.map((p: string) => <div key={p} className="text-sm text-bad">• {p}</div>) : <div className="text-sm text-ok">None detected{data?.checked && ` (checked ${bh(data.checked)})`}.</div>}</Card>
        <Card title="Inferred concerns (not verified)">{data?.inferred_concerns?.length ? data.inferred_concerns.map((p: string) => <div key={p} className="text-sm text-warn">• {p}</div>) : <div className="text-sm text-muted">None.</div>}</Card>
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Authorization">{data?.token ? <div className="space-y-1 text-sm"><div>Status <Badge tone={statusTone(data.token.status)}>{data.token.status}</Badge></div><div>Login: {data.token.login_type}</div><div>Token expiry: {data.token.expires_at ? bh(data.token.expires_at) : "non-expiring Page token"}</div></div> : <div className="text-sm text-muted">Not connected.</div>}</Card>
        <Card title="Meta API usage"><div className="text-sm">Peak usage: <b className="num">{Math.round(data?.api_usage?.max_pct || 0)}%</b> {data?.api_usage?.throttled && <Badge tone="warn">throttled</Badge>}</div><div className="text-xs text-muted">{data?.api_usage?.calls} calls since start. Polling slows automatically as usage rises.</div></Card>
        <Card title="Circuit breakers">{Object.entries(data?.breakers || {}).map(([k, v]: any) => <div key={k} className="text-sm">{k}: {v && new Date(v + "Z") > new Date() ? <Badge tone="warn">paused until {bh(v + "Z")}</Badge> : <Badge tone="ok">closed</Badge>}</div>)}</Card>
      </div>
      <LogCard />
      <Card title="Live capability matrix" right={<Button small onClick={async () => { await post("/api/capabilities/refresh"); reload(); }}>Re-check</Button>} pad={false}>
        <Table rows={data?.capabilities || []} cols={[{ key: "label", label: "Capability" }, { key: "status", label: "Status", render: (c) => <Badge tone={statusTone(c.status)}>{c.status.replace(/_/g, " ")}</Badge> }, { key: "detail", label: "Detail", render: (c) => <span className="text-xs text-muted">{c.detail}</span> }, { key: "t", label: "Checked", render: (c) => bh(c.checked_at) }]} />
      </Card>
    </Page>
  );
}

function LogCard() {
  const { data, reload } = useApi<any>("/api/system/logs?lines=200");
  const [open, setOpen] = useState(false);
  const [showOld, setShowOld] = useState(false);
  return (
    <Card title="Recent problems & server log" right={<Button small onClick={reload}>Refresh</Button>}>
      {(() => { const old = (data?.recent_problems || []).filter((p: any) => p.before_restart).length;
        return old ? <div className="mb-2 flex items-center gap-2 text-xs text-muted" dir="auto">
          {old} older problem(s) from before version {data?.version} started (most are fixed by the update) · مشاكل قديمة قبل التحديث
          <button className="text-accent2" onClick={() => setShowOld(!showOld)}>{showOld ? "Hide · اخفها" : "Show · اعرضها"}</button></div> : null; })()}
      {(data?.recent_problems || []).filter((p: any) => showOld || !p.before_restart).length ? (
        <div className="max-h-64 space-y-1 overflow-y-auto text-xs">
          {(data.recent_problems || []).filter((p: any) => showOld || !p.before_restart).slice(0, 25).map((p: any, i: number) => (
            <div key={i} className={`border-b border-line/60 pb-1 ${p.before_restart ? "opacity-50" : ""}`}><span className="text-muted">{bh(p.ts)}</span> <Badge tone={p.status === "failed" ? "bad" : "warn"}>{p.status}</Badge> <b>{p.task}</b> <span className="text-muted">({p.agent})</span>{p.error && <div className="font-mono text-[11px] text-muted" dir="ltr">{p.error.slice(0, 300)}</div>}</div>
          ))}
        </div>
      ) : <div className="text-sm text-ok">No problems since this version started · ما في مشاكل من بعد التحديث ✓</div>}
      <button className="mt-2 text-xs text-accent2" onClick={() => setOpen(!open)}>{open ? "Hide" : "Show"} server log ({data?.lines?.length ?? 0} lines)</button>
      {open && <pre className="mt-2 max-h-80 overflow-auto rounded bg-surface2 p-2 text-[10px] leading-4" dir="ltr">{(data?.lines || []).join("\n") || "(empty)"}</pre>}
      <div className="mt-1 text-[10px] text-muted">{data?.log_file} · passwords, tokens and keys are hidden.</div>
    </Card>
  );
}
