import { useState } from "react";
import { bh, patch, post, useApi } from "../api";
import { Badge, Button, Card, Empty, Loading, Page, statusTone } from "../components/ui";
import { useI18n } from "../i18n";

export function SourceEditor({ settingKey, title, hint }: { settingKey: string; title: string; hint: string }) {
  const s = useApi<any>("/api/settings");
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const list: any[] = s.data?.[settingKey] || [];
  const save = async (v: any[]) => { await patch("/api/settings", { [settingKey]: v }); s.reload(); };
  return (
    <Card title={title}>
      <div className="mb-2 text-[11px] text-muted">{hint}</div>
      {list.map((x, i) => <div key={i} className="flex justify-between py-1 text-xs"><span><b>{x.name}</b> <span className="text-muted">{x.url}</span></span><button className="text-muted" onClick={() => save(list.filter((_, j) => j !== i))}>remove</button></div>)}
      <div className="mt-2 flex flex-wrap gap-2"><input className="max-w-40" placeholder="Name" value={name} onChange={(e) => setName(e.target.value)} /><input placeholder="https://…" value={url} onChange={(e) => setUrl(e.target.value)} />
        <Button small onClick={() => { if (url) { save([...list, { name: name || url, url }]); setName(""); setUrl(""); } }}>Add</Button></div>
    </Card>
  );
}

export default function Trends() {
  const { t } = useI18n();
  const { data, loading, reload } = useApi<any>("/api/trends");
  return (
    <Page title={t("Trends")} subtitle="From sources you authorize (RSS/Atom) plus the official Instagram Audio API when your login supports it. Every item keeps its source and observation date."
      actions={<Button onClick={async () => { await post("/api/trends/refresh"); reload(); }}>Refresh now</Button>}>
      <SourceEditor settingKey="trends.sources" title="Trend sources" hint="Add automotive / motorsport / camera news feeds you trust. No scraping." />
      <div className="text-xs">Instagram Audio API: <Badge tone={statusTone(data?.audio_capability)}>{data?.audio_capability}</Badge> — audio is recommended with its licensing type and never attached automatically. Engine/exhaust original sound is often the better choice.</div>
      {loading ? <Loading /> : !data?.items?.length ? <Empty>No trend items yet.</Empty> : (
        <div className="grid gap-3 md:grid-cols-2">
          {data.items.map((x: any) => (
            <div key={x.id} className="card p-3 text-sm">
              <div className="flex items-center justify-between text-[11px] text-muted"><span><Badge tone={x.kind === "audio" ? "accent" : "muted"}>{x.kind}</Badge> {x.source}</span><span>observed {bh(x.observed_at)}</span></div>
              <div className="mt-1 font-medium">{x.url ? <a href={x.url} target="_blank" rel="noreferrer" className="hover:text-accent2">{x.title}</a> : x.title}</div>
              {x.summary && <div className="mt-1 line-clamp-3 text-xs text-muted">{x.summary}</div>}
              {x.data?.licensing && <div className="mt-1 text-[11px] text-warn">Licensing: {x.data.licensing}</div>}
            </div>
          ))}
        </div>
      )}
    </Page>
  );
}
