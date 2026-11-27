import { useState } from "react";
import { bh, patch, useApi } from "../api";
import { Badge, Button, Card, Copy, Empty, Field, Loading, Page } from "../components/ui";
import { useI18n } from "../i18n";

export default function Captions() {
  const { t } = useI18n();
  const [q, setQ] = useState("");
  const { data, loading } = useApi<any>(`/api/captions/history${q ? `?q=${encodeURIComponent(q)}` : ""}`, [q]);
  const s = useApi<any>("/api/settings");
  const [form, setForm] = useState<any>(null);
  const st = form || s.data;
  return (
    <Page title={t("Caption Studio")} subtitle="Default format: one original English line · ما شاء الله · Camera/mount lines only when verified for that clip · exactly three final hashtags.">
      {st && (
        <Card title="Caption format settings">
          <div className="grid gap-3 md:grid-cols-4">
            <Field label="Camera handle"><input value={st["captions.camera_handle"]} onChange={(e) => setForm({ ...st, "captions.camera_handle": e.target.value })} /></Field>
            <Field label="Mount handle"><input value={st["captions.mount_handle"]} onChange={(e) => setForm({ ...st, "captions.mount_handle": e.target.value })} /></Field>
            <Field label="Fixed hashtags (2)" hint="Third hashtag is chosen per clip"><input value={(st["captions.fixed_hashtags"] || []).join(" ")} onChange={(e) => setForm({ ...st, "captions.fixed_hashtags": e.target.value.split(/\s+/).filter(Boolean) })} /></Field>
            <div className="flex items-end"><Button kind="primary" onClick={async () => { await patch("/api/settings", { "captions.camera_handle": st["captions.camera_handle"], "captions.mount_handle": st["captions.mount_handle"], "captions.fixed_hashtags": st["captions.fixed_hashtags"] }); setForm(null); s.reload(); }}>{t("Save")}</Button></div>
          </div>
        </Card>
      )}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Overused words (auto-avoided)">{data?.overused_words?.length ? <div className="flex flex-wrap gap-1">{data.overused_words.map((w: string) => <Badge key={w} tone="warn">{w}</Badge>)}</div> : <span className="text-xs text-muted">None detected.</span>}</Card>
        <Card title="Similar past openings" className="lg:col-span-2">{data?.similar_pairs?.length ? data.similar_pairs.slice(0, 8).map((p: string[], i: number) => <div key={i} className="text-xs text-muted">“{p[0]}” ≈ “{p[1]}”</div>) : <span className="text-xs text-muted">No near-duplicate captions.</span>}</Card>
      </div>
      <input placeholder="Search caption history" value={q} onChange={(e) => setQ(e.target.value)} />
      {loading ? <Loading /> : !data?.items?.length ? <Empty>No captions yet.</Empty> : (
        <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
          {data.items.map((c: any, i: number) => (
            <div key={i} className="card p-3">
              <div className="mb-1 flex items-center justify-between text-[11px] text-muted"><span><Badge tone={c.source === "published" ? "ok" : "accent"}>{c.source}</Badge> {c.style}</span>{bh(c.date)}</div>
              <pre className="whitespace-pre-wrap font-sans text-sm">{c.text}</pre>
              <div className="mt-2 flex items-center gap-2"><Copy text={c.text} />{c.flags?.map((f: string) => <Badge key={f} tone="warn">{f}</Badge>)}{c.permalink && <a className="text-xs text-accent2" href={c.permalink} target="_blank" rel="noreferrer">post</a>}</div>
            </div>
          ))}
        </div>
      )}
    </Page>
  );
}
