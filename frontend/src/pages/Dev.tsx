import { useState } from "react";
import { ago, bh, post, useApi } from "../api";
import { useI18n } from "../i18n";
import { Badge, Button, Card, ErrorBox, Page } from "../components/ui";

export default function Dev() {
  const st = useApi<any>("/api/dev/status", [], 4000);
  const { t } = useI18n();
  const here = st.data ? st.data.here !== false : !st.error;
  const on = !!st.data?.enabled;
  const files = useApi<any[]>(on && here ? "/api/dev/files" : null, [on, here]);
  const [sel, setSel] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [note, setNote] = useState("");
  const [q, setQ] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [prot, setProt] = useState(false);

  const open = async (p: string) => {
    setMsg(null);
    try {
      const r = await (await fetch(`/api/dev/file?path=${encodeURIComponent(p)}`, { credentials: "same-origin" })).json();
      setSel(p); setText(r.content ?? ""); setProt(!!r.protected);
    } catch (e: any) { setMsg(e.message); }
  };
  const run = async (fn: () => Promise<any>, ok: string) => {
    setMsg(null);
    try { await fn(); setMsg(ok); st.reload(); files.reload?.(); } catch (e: any) { setMsg(e.message); throw e; }
  };
  const list = (files.data || []).filter((f) => !q || f.path.includes(q));
  const folders: Record<string, any[]> = {};
  list.forEach((f) => { const d = f.path.split("/").slice(0, -1).join("/"); (folders[d] ||= []).push(f); });

  if (!st.data && st.error) return (
    <Page title={t("App updates")}><p className="max-w-[46ch] text-[16px] leading-[1.8]" dir="auto">{/not allowed yet|computer that runs/.test(st.error) ? t("This phone may not approve updates yet. On the computer, open App updates and press Allow next to this phone. Once is enough.") : st.error}</p></Page>
  );
  return (
    <Page title="Developer · المطوّر" subtitle={<>Version <b>{st.data?.version || "…"}</b>. Changes to the backend (Python) go through a proposal. Nothing runs until you press Approve; then the service restarts by itself. </>}>
      <Card title="Developer mode">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={on ? "warn" : "muted"}>{on ? "ON" : "OFF"}</Badge>
          {here && <Button kind={on ? "ghost" : "primary"} onClick={() => run(() => post("/api/dev/enable", { enabled: !on }), on ? "Developer mode off" : "Developer mode on")}>{on ? "Turn off" : "Turn on"}</Button>}
          <span className="text-[11px] text-muted">Protected and never editable here: policy, security, sign-in, config, this page. Direct Messages stay permanently excluded.</span>
          {st.data?.unconfirmed && <Badge tone="warn">new patch waiting to prove it starts well (45 s)</Badge>}
        </div>
        <div className="mt-2"><ErrorBox error={msg} /></div>
      </Card>

      {here && (st.data?.phones || []).length > 0 && (
        <Card title={t("Phones that may approve updates")}>
          <ul className="space-y-2">{(st.data.phones as any[]).map((d) => (
            <li key={d.id} className="flex flex-wrap items-center gap-3 text-[14px]"><span className="min-w-0 flex-1"><b>{d.name}</b> <span className="text-[12.5px] text-muted"><bdi>{/iPhone|iPad|Android|Mac|Windows/.exec(d.agent)?.[0]} {d.ip}</bdi> · {ago(d.last_seen)}</span></span>
              <Button kind={d.allowed ? "ghost" : "primary"} onClick={() => run(() => post("/api/dev/phones", { device_id: d.id, allowed: !d.allowed }), "")}>{d.allowed ? t("Take back") : t("Allow")}</Button></li>))}</ul>
        </Card>
      )}

      {on && (st.data?.pending || []).length > 0 && (
        <Card title="Waiting for your approval">
          {(st.data.pending as any[]).length > 1 && (
            <div className="mb-3">
              <Button kind="primary" onClick={() => run(() => post("/api/dev/approve-all"), "Approved all. The service is restarting - the page reconnects in a few seconds.")}>Approve all ({(st.data.pending as any[]).length}) & restart once</Button>
            </div>)}
          {(st.data.pending as any[]).map((p) => (
            <div key={p.id} className="mb-3 rounded border border-line p-2">
              <div className="mb-1 flex flex-wrap items-center gap-2">
                <b>{p.path}</b><Badge tone="muted">{p.author}</Badge><span className="text-[11px] text-muted">{bh(new Date(p.created * 1000).toISOString())}</span>
              </div>
              {p.note && <div className="mb-1 text-sm">{p.note}</div>}
              <pre className="max-h-72 overflow-auto rounded bg-black/30 p-2 text-[11px] leading-snug" dir="ltr">{p.diff.split("\n").map((l: string, i: number) => (
                <div key={i} style={{ color: l.startsWith("+") && !l.startsWith("+++") ? "#6ee7a0" : l.startsWith("-") && !l.startsWith("---") ? "#f58b8b" : undefined }}>{l || " "}</div>))}</pre>
              <div className="mt-2 flex gap-2">
                <Button kind="primary" onClick={() => run(() => post(`/api/dev/approve/${p.id}`), "Approved. The service is restarting - the page reconnects in a few seconds.")}>Approve & restart</Button>
                <Button kind="ghost" onClick={() => run(() => post(`/api/dev/reject/${p.id}`), "Rejected")}>Reject</Button>
              </div>
            </div>))}
        </Card>
      )}

      {on && (
        <Card title={`Active patches (${(st.data?.active || []).length})`}>
          {(st.data?.active || []).length === 0 ? <div className="text-sm text-muted">None - the app runs exactly as installed.</div> : (
            <div className="space-y-1">
              {(st.data.active as string[]).map((p) => (
                <div key={p} className="flex items-center gap-2 text-sm"><code>{p}</code>
                  <Button small kind="ghost" onClick={() => run(() => post("/api/dev/revert", { path: p }), "Reverted. Restarting.")}>Revert</Button></div>))}
              <Button small kind="ghost" onClick={() => run(() => post("/api/dev/revert", {}), "All patches removed. Restarting.")}>Revert all</Button>
            </div>)}
        </Card>
      )}

      {on && here && (
        <div className="grid gap-3 md:grid-cols-[260px_1fr]">
          <Card title="Backend files" pad={false}>
            <div className="p-2"><input placeholder="search" value={q} onChange={(e) => setQ(e.target.value)} /></div>
            <div className="max-h-[560px] overflow-auto px-2 pb-2 text-[12px]" dir="ltr">
              {Object.keys(folders).sort().map((d) => (
                <div key={d} className="mb-2"><div className="text-muted">{d}/</div>
                  {folders[d].map((f) => (
                    <div key={f.path} onClick={() => open(f.path)} className="cursor-pointer rounded px-1 py-0.5 hover:bg-white/5" style={{ fontWeight: sel === f.path ? 700 : 400 }}>
                      {f.path.split("/").pop()} {f.protected && <span title="protected">🔒</span>} {f.patched && <Badge tone="warn">patched</Badge>}
                    </div>))}
                </div>))}
            </div>
          </Card>
          <Card title={sel || "Pick a file"}>
            {sel && (<>
              <textarea dir="ltr" spellCheck={false} readOnly={prot} value={text} onChange={(e) => setText(e.target.value)}
                className="h-[420px] w-full font-mono text-[12px]" style={{ whiteSpace: "pre", tabSize: 4 }} />
              {prot ? <div className="mt-2 text-sm text-muted">🔒 Protected file: read only.</div> : (
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <input className="min-w-[240px] flex-1" placeholder="What does this change do? (shown at approval)" value={note} onChange={(e) => setNote(e.target.value)} />
                  <Button kind="primary" onClick={() => run(() => post("/api/dev/propose", { path: sel, content: text, note }), "Proposal saved - approve it above.")}>Propose change</Button>
                </div>)}
            </>)}
          </Card>
        </div>
      )}

      {on && (st.data?.history || []).length > 0 && (
        <Card title="History">
          <div className="space-y-0.5 text-[12px]">{[...(st.data.history as any[])].reverse().map((h, i) => (
            <div key={i}>{bh(new Date(h.ts * 1000).toISOString())} · {h.event} {h.path ? `· ${h.path}` : ""} {h.level ? `· level ${h.level}` : ""} {h.note ? `· ${h.note}` : ""}</div>))}</div>
        </Card>
      )}
    </Page>
  );
}
