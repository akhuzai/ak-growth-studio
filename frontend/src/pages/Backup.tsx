import { useState } from "react";
import { bh, fmt, post, useApi } from "../api";
import { Badge, Button, Card, ErrorBox, Field, Page, Table } from "../components/ui";
import { useI18n } from "../i18n";

export default function Backup() {
  const { t } = useI18n();
  const { data, reload } = useApi<any[]>("/api/backups");
  const sys = useApi<any>("/api/system");
  const [pass, setPass] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  return (
    <Page title={t("Backup")} subtitle="Automatic verified daily backups (SQLite online backup + integrity check). Restore always verifies first and saves a safety copy of the current database." actions={<Button kind="primary" onClick={async () => { const r = await post("/api/backups"); setMsg(`Backup ${r.name} created, verified=${r.verify}`); reload(); }}>Back up now</Button>}>
      <ErrorBox error={msg} />
      <Card title="Backups" pad={false}>
        <Table rows={data || []} cols={[{ key: "name", label: "File" }, { key: "size", label: "Size", render: (b) => `${fmt(b.size / 1024 / 1024, 1)} MB` }, { key: "modified", label: "Created", render: (b) => bh(b.modified) },
          { key: "a", label: "", render: (b) => <div className="flex gap-1">
            <Button small onClick={async () => { const r = await (await fetch(`/api/backups/${b.name}/verify`)).json(); alert(`integrity=${r.verify.integrity}, sha256 match=${r.verify.sha256_match}, schema=${r.verify.schema_revision}`); }}>Verify</Button>
            <a className="rounded-lg bg-surface2 px-2.5 py-1 text-xs" href={`/api/backups/${b.name}/download`}>Download</a>
            <Button small kind="danger" onClick={async () => { if (confirm(`Restore ${b.name}? The current database is backed up first.`)) { try { await post(`/api/backups/${b.name}/restore`); alert("Restored. Reloading."); location.reload(); } catch (e: any) { setMsg(e.message); } } }}>Restore</Button></div> }]} />
      </Card>
      <Card title="Move to another computer (Windows ⇄ macOS)">
        <div className="text-xs text-muted">Creates a bundle containing the database and the encryption key, the key itself encrypted with your passphrase. On the new computer: install the app, then run <code>akgs restore</code> or use Import on first run.</div>
        <div className="mt-2 flex flex-wrap items-end gap-2"><Field label="Passphrase (10+ chars)"><input type="password" value={pass} onChange={(e) => setPass(e.target.value)} /></Field>
          <Button onClick={async () => { try { const r = await post("/api/migration/export", { passphrase: pass }); setPass(""); window.location.href = r.url; reload(); } catch (e: any) { setMsg(e.message); } }}>Create migration bundle</Button></div>
      </Card>
      <Card title="Storage">
        <div className="grid grid-cols-2 gap-2 text-xs md:grid-cols-4">{Object.entries(sys.data?.disk || {}).map(([k, v]: any) => <div key={k} className="rounded-lg bg-surface2 p-2"><div className="text-muted">{k.replace(/_/g, " ")}</div><div className="num">{fmt(v / 1024 / 1024, 1)} MB</div></div>)}</div>
        <div className="mt-2 text-[11px] text-muted">Data folder: {sys.data?.data_dir} · Mode: <Badge>{sys.data?.mode}</Badge></div>
      </Card>
    </Page>
  );
}
