import { useEffect, useState } from "react";
import { post, useApi } from "../api";
import { Badge, Button, Card, Copy, ErrorBox, Loading, Page, Toggle } from "../components/ui";
import { useI18n } from "../i18n";

// One-time QR that signs a phone in without typing the password (valid 10 minutes, works once).
function PhoneSignInQr() {
  const [pair, setPair] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [left, setLeft] = useState(0);
  const make = async () => {
    setErr(null);
    try { const p = await post("/api/auth/pair"); setPair(p); setLeft(p.expires_in); } catch (e: any) { setErr(e.message); }
  };
  useEffect(() => { make(); }, []);
  useEffect(() => {
    if (left <= 0) return;
    const id = setTimeout(() => setLeft(left - 1), 1000);
    return () => clearTimeout(id);
  }, [left]);
  const expired = !!pair && left <= 0;
  return (
    <div className="space-y-3 text-center">
      {pair?.qr_svg && !expired ? <div className="mx-auto w-52 rounded-xl bg-white p-2" dangerouslySetInnerHTML={{ __html: pair.qr_svg }} />
        : pair && !pair.qr_svg ? <div className="text-sm text-muted">No Wi-Fi/LAN address detected on this computer. Connect it to Wi-Fi and press "New code".</div>
        : expired ? <div className="text-sm text-muted">This code expired. · انتهت صلاحية الباركود.</div> : null}
      <ErrorBox error={err} />
      <div className="text-sm">Scan with the phone camera to sign in. No password needed.<br /><span className="text-muted" dir="rtl">امسح الباركود بكاميرا التلفون، ويدخلك مباشرة بدون كلمة السر.</span></div>
      {pair && !expired && <div className="text-xs text-muted">Works once · expires in {Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")}</div>}
      <Button onClick={make}>New code · باركود جديد</Button>
      <ul className="list-disc space-y-1 ps-4 text-start text-xs text-muted">
        <li>The phone must be on the same Wi-Fi as this computer. · التلفون لازم يكون على نفس الواي فاي.</li>
        <li>Mac: if the phone can't open it, go to System Settings → Network → Firewall → Options and allow “AK Growth Studio” / “akgs-server”.</li>
        <li>Windows: allow AK Growth Studio on “Private networks” when Windows asks.</li>
      </ul>
    </div>
  );
}

export default function NetworkPage() {
  const { t } = useI18n();
  const { data, loading, reload } = useApi<any>("/api/network");
  const sys = useApi<any>("/api/system", [], 15000);
  if (loading) return <Loading />;
  const fw = data?.firewall?.[data.firewall.current] || data?.firewall?.Windows;
  return (
    <Page title={t("Network Access")} subtitle="One database on this computer, reachable from your phone on the same Wi-Fi. Never exposed to the internet by default.">
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Open on your phone · افتح من التلفون" className="lg:col-span-1">
          <PhoneSignInQr />
          <div className="mt-4 space-y-1 border-t border-line pt-3">
            <div className="text-xs text-muted">Or type this address on the phone (then sign in with the app password):</div>
            {data?.urls?.map((u: string) => <div key={u} className="flex items-center justify-between gap-2 text-sm"><code>{u}</code><Copy text={u} /></div>)}
          </div>
        </Card>
        <Card title="Server" className="lg:col-span-2">
          <div className="space-y-3 text-sm">
            <div>Status: {sys.data ? <Badge tone={sys.data.scheduler_running ? "ok" : "bad"}>{sys.data.scheduler_running ? "running" : "stopped"}</Badge> : "…"} · port {data?.port} · bound to {data?.bind} · uptime {sys.data?.uptime_s ? `${Math.round(sys.data.uptime_s / 60)} min` : "—"}</div>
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
