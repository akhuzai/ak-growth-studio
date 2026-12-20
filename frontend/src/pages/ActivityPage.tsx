import { useEffect, useRef, useState } from "react";
import { api, bh, useApi } from "../api";
import { Badge, Card, Drawer, JsonView, Loading, Page, statusTone, Tabs, Toggle } from "../components/ui";
import { useI18n } from "../i18n";

export default function ActivityPage() {
  const { t } = useI18n();
  const [status, setStatus] = useState("");
  const [ext, setExt] = useState(false);
  const [sel, setSel] = useState<any>(null);
  const { data, loading, reload } = useApi<any>(`/api/activity?limit=200${status ? `&status=${status}` : ""}${ext ? "&external_only=true" : ""}`, [status, ext]);
  const reloadRef = useRef(reload);
  reloadRef.current = reload;
  // Live updates: the stream starts at the newest entry and a burst of new lines causes ONE reload (at most every
  // 2 s). Before: every streamed line reloaded 200 rows, and with a filter on, old lines were streamed again
  // (149 requests in 10 s, seen 2026-12-20).
  useEffect(() => {
    let es: EventSource | null = null, timer: ReturnType<typeof setTimeout> | null = null, stop = false;
    (async () => {
      let after = 0;
      try { after = (await api<any>("/api/activity?limit=1"))?.items?.[0]?.id || 0; } catch { /* stream from the start */ }
      if (stop) return;
      es = new EventSource("/api/activity/stream?after=" + after);
      es.onmessage = () => { if (!timer) timer = setTimeout(() => { timer = null; reloadRef.current(); }, 2000); };
    })();
    return () => { stop = true; es?.close(); if (timer) clearTimeout(timer); };
  }, []);
  return (
    <Page title={t("Autonomous Activity")} subtitle="Every line is a recorded operation — nothing simulated. Live via Server-Sent Events.">
      <div className="flex flex-wrap items-center gap-3"><Tabs tabs={[["", "All"], ["ok", "OK"], ["failed", "Failed"], ["warn", "Retrying"], ["blocked", "Paused"], ["info", "Info"]].map(([k, l]) => ({ key: k, label: l }))} value={status} onChange={setStatus} />
        <Toggle on={ext} onChange={setExt} label="External writes only (likes/replies/publishing)" /></div>
      {loading ? <Loading /> : (
        <Card pad={false}>
          <div className="divide-y divide-line/60 font-mono text-xs">
            {data?.items?.map((a: any) => (
              <button key={a.id} onClick={() => setSel(a)} className="flex w-full items-start gap-3 px-4 py-1.5 text-start hover:bg-surface2">
                <span className="shrink-0 text-muted">[{bh(a.ts)}]</span>
                <Badge tone={statusTone(a.status)}>{a.status}</Badge>
                <span className="flex-1">{a.task}{a.result && <span className="text-muted"> — {a.result}</span>}{a.error && <span className="text-bad"> — {a.error}</span>}</span>
                <span className="hidden shrink-0 text-muted md:inline">{a.agent}{a.duration_ms != null && ` · ${a.duration_ms}ms`}{a.cost_usd > 0 && ` · $${a.cost_usd.toFixed(4)}`}</span>
              </button>
            ))}
            {!data?.items?.length && <div className="p-4 text-muted">No operations recorded.</div>}
          </div>
        </Card>
      )}
      <Drawer open={!!sel} onClose={() => setSel(null)} title="Operation detail">
        {sel && <div className="space-y-2 text-sm"><div><b>{sel.task}</b></div><div className="text-xs text-muted">{bh(sel.ts)} · agent {sel.agent} · source {sel.source || "—"} · job #{sel.job_id ?? "—"} · {sel.retry || ""}</div>
          {sel.error && <div className="text-bad">{sel.error}</div>}<div className="text-xs">Evidence behind this decision:</div><JsonView value={sel.evidence || {}} /></div>}
      </Drawer>
    </Page>
  );
}
