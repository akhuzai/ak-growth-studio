import { useState } from "react";
import { bh, patch, post, useApi } from "../api";
import { Badge, Button, Card, Loading, Page, statusTone, Table, Tabs } from "../components/ui";
import { useI18n } from "../i18n";

export default function Agents() {
  const { t } = useI18n();
  const [tab, setTab] = useState("agents");
  const ag = useApi<any[]>("/api/agents", [], 15000);
  const jobs = useApi<any[]>("/api/jobs?limit=150", [], 10000);
  const sch = useApi<any[]>("/api/schedules");
  return (
    <Page title={t("Agent Management")} subtitle={`${ag.data?.length ?? ""} specialised agents. Each owns allowlisted tools (job kinds) and policy actions enforced by the backend; routine work is deterministic, AI only where reasoning is needed.`}>
      <Tabs tabs={[{ key: "agents", label: "Agents" }, { key: "jobs", label: "Job queue" }, { key: "schedules", label: "Schedules" }]} value={tab} onChange={setTab} />
      {tab === "agents" && (ag.loading ? <Loading /> : (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {ag.data?.map((a) => (
            <Card key={a.key} title={a.title} right={a.uses_ai ? <Badge tone="accent">AI · ${a.daily_budget_usd}/day</Badge> : <Badge>deterministic</Badge>}>
              <div className="space-y-2 text-xs">
                <div className="text-muted">{a.responsibilities}</div>
                <div><b>Tools:</b> {a.tools.join(", ")}</div>
                <div><b>Allowed actions:</b> {a.allowed_actions.join(", ") || "none (read/compute only)"}</div>
                <div className="flex flex-wrap gap-1"><Badge>{a.jobs_24h} jobs 24h</Badge><Badge>${a.cost_24h} 24h</Badge>{a.queued > 0 && <Badge tone="accent">{a.queued} queued</Badge>}{a.running > 0 && <Badge tone="accent">{a.running} running</Badge>}{a.failed > 0 && <Badge tone="bad">{a.failed} failed 24h</Badge>}</div>
                {a.last_activity && <div className="text-muted">Last: {a.last_activity.task} · {bh(a.last_activity.ts)}</div>}
              </div>
            </Card>
          ))}
        </div>
      ))}
      {tab === "jobs" && <Card pad={false}><Table rows={jobs.data || []} cols={[
        { key: "id", label: "#" }, { key: "kind", label: "Job" }, { key: "agent", label: "Agent" }, { key: "priority", label: "Prio" },
        { key: "status", label: "Status", render: (j) => <Badge tone={statusTone(j.status)}>{j.status}</Badge> },
        { key: "att", label: "Attempts", render: (j) => `${j.attempts}/${j.max_attempts}` }, { key: "trigger", label: "Trigger" },
        { key: "t", label: "Created", render: (j) => bh(j.created_at) }, { key: "e", label: "Error", render: (j) => <span className="text-xs text-muted">{j.error?.slice(0, 80)}</span> },
        { key: "x", label: "", render: (j) => ["queued", "running", "blocked"].includes(j.status) ? <Button small kind="ghost" onClick={async () => { await post(`/api/jobs/${j.id}/cancel`); jobs.reload(); }}>Cancel</Button> : null },
      ]} /></Card>}
      {tab === "schedules" && <Card pad={false}><Table rows={sch.data || []} cols={[
        { key: "name", label: "Schedule" }, { key: "job_kind", label: "Job" },
        { key: "i", label: "Interval", render: (s) => s.interval_seconds >= 86400 ? `${s.interval_seconds / 86400}d` : s.interval_seconds >= 3600 ? `${s.interval_seconds / 3600}h` : `${s.interval_seconds / 60}m` },
        { key: "n", label: "Next run", render: (s) => bh(s.next_run_at) },
        { key: "run", label: "", render: (s) => <Button small onClick={() => post("/api/jobs/run", { kind: s.job_kind }).catch((e) => alert(e.message))}>Run now</Button> },
        { key: "e", label: "Enabled", render: (s) => <input type="checkbox" checked={s.enabled} onChange={async (e) => { await patch(`/api/schedules/${s.id}`, { enabled: e.target.checked }); sch.reload(); }} /> },
      ]} /></Card>}
    </Page>
  );
}
