import { post, useApi } from "../api";
import { Badge, Button, Card, Copy, Loading, Page, Toggle } from "../components/ui";
import { useI18n } from "../i18n";

export default function NetworkPage() {
  const { t } = useI18n();
  const { data, loading, reload } = useApi<any>("/api/network");
  const sys = useApi<any>("/api/system", [], 15000);
  if (loading) return <Loading />;
  const fw = data?.firewall?.[data.firewall.current] || data?.firewall?.Windows;
  return (
    <Page title={t("Network Access")} subtitle="One database on this computer, reachable from your phone on the same Wi-Fi. Never exposed to the internet by default.">
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Open on your phone" className="lg:col-span-1">
          {data?.qr_svg ? <div className="mx-auto w-48 rounded-xl bg-white p-2" dangerouslySetInnerHTML={{ __html: data.qr_svg }} /> : <div className="text-sm text-muted">No LAN address detected.</div>}
          <div className="mt-3 space-y-1">{data?.urls?.map((u: string) => <div key={u} className="flex items-center justify-between gap-2 text-sm"><code>{u}</code><Copy text={u} /></div>)}</div>
        </Card>
        <Card title="Server" className="lg:col-span-2">
          <div className="space-y-3 text-sm">
            <div>Status: <Badge tone={sys.data?.scheduler_running ? "ok" : "bad"}>{sys.data?.scheduler_running ? "running" : "stopped"}</Badge> · port {data?.port} · bound to {data?.bind} · uptime {sys.data?.uptime_s ? `${Math.round(sys.data.uptime_s / 60)} min` : "—"}</div>
            <div className="flex flex-wrap gap-4">
              <Toggle on={data?.https} onChange={async (v) => { await post("/api/network", { https_enabled: v }); reload(); alert("Saved. Restart the service (tray > Restart) to apply."); }} label="HTTPS (self-signed LAN certificate)" />
              <Toggle on={data?.mdns} onChange={async (v) => { await post("/api/network", { mdns_enabled: v }); reload(); }} label="mDNS name akgrowth.local" />
            </div>
            {data?.https && <a className="text-xs text-accent2" href="/api/network/cert">Download the LAN certificate to trust on iPhone/Android</a>}
            <ul className="list-disc space-y-1 ps-4 text-xs text-muted">{data?.notes?.map((n: string) => <li key={n}>{n}</li>)}</ul>
          </div>
        </Card>
      </div>
      <Card title={`Firewall setup (${data?.firewall?.current})`}>
        <ol className="list-decimal space-y-1 ps-5 text-sm">{fw?.steps?.map((s: string) => <li key={s}>{s}</li>)}</ol>
        {fw?.auto && <div className="mt-2 flex items-center gap-2 text-xs"><code className="rounded bg-surface2 px-2 py-1">{fw.auto}</code><Copy text={fw.auto} /></div>}
        <div className="mt-2 text-xs text-warn">{data?.firewall?.never}</div>
      </Card>
      <Button onClick={reload}>Re-detect</Button>
    </Page>
  );
}
