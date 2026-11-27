import { useState } from "react";
import { bh, del, post, useApi } from "../api";
import { Badge, Button, Card, ErrorBox, Field, Page, Table } from "../components/ui";
import { useI18n } from "../i18n";

export default function Security() {
  const { t } = useI18n();
  const dev = useApi<any[]>("/api/devices");
  const ev = useApi<any[]>("/api/security/events");
  const sys = useApi<any>("/api/system");
  const [cur, setCur] = useState("");
  const [nw, setNw] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  return (
    <Page title={t("Security")} subtitle={<>Credentials encrypted with a master key stored in: <b>{sys.data?.secret_backend === "os_keychain" ? "your OS keychain" : "a protected key file"}</b>. Comments, captions, files and AI output are treated as untrusted input.</>}>
      <Card title="Authorized devices" pad={false}>
        <Table rows={dev.data || []} cols={[
          { key: "name", label: "Device", render: (d) => <>{d.name} {d.current && <Badge tone="accent">this device</Badge>}{d.revoked && <Badge tone="bad">revoked</Badge>}</> },
          { key: "last_ip", label: "Last IP" }, { key: "last_seen", label: "Last seen", render: (d) => bh(d.last_seen) }, { key: "ua", label: "Browser", render: (d) => <span className="text-[11px] text-muted">{d.user_agent?.slice(0, 60)}</span> },
          { key: "x", label: "", render: (d) => !d.revoked && !d.current && <Button small kind="ghost" onClick={async () => { await del(`/api/devices/${d.id}`); dev.reload(); }}>Revoke</Button> },
        ]} />
      </Card>
      <Card title="Change app password">
        <div className="flex flex-wrap items-end gap-2">
          <Field label="Current"><input type="password" value={cur} onChange={(e) => setCur(e.target.value)} /></Field>
          <Field label="New (10+ chars)"><input type="password" value={nw} onChange={(e) => setNw(e.target.value)} /></Field>
          <Button kind="primary" onClick={async () => { setMsg(null); try { await post("/api/auth/password", { current: cur, new: nw }); setCur(""); setNw(""); setMsg("Password changed. Other devices were signed out."); } catch (e: any) { setMsg(e.message); } }}>Change</Button>
        </div>
        <div className="mt-2"><ErrorBox error={msg} /></div>
      </Card>
      <Card title="Security events" pad={false}>
        <Table rows={ev.data || []} cols={[{ key: "ts", label: "Time", render: (e) => bh(e.ts) }, { key: "kind", label: "Event" }, { key: "severity", label: "Severity", render: (e) => <Badge tone={e.severity === "info" ? "muted" : e.severity === "warning" ? "warn" : "bad"}>{e.severity}</Badge> }, { key: "ip", label: "IP" }]} />
      </Card>
    </Page>
  );
}
