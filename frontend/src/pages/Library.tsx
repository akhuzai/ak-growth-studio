import { useState } from "react";
import { FolderPlus, Search } from "lucide-react";
import { bh, del, fmt, post, useApi } from "../api";
import { Badge, Button, Card, Copy, Drawer, Empty, ErrorBox, Field, Loading, Page, ProgressBar, statusTone, Tabs, Thumb, Toggle } from "../components/ui";
import { useI18n } from "../i18n";

export function AssetDetail({ id, onClose }: { id: number; onClose: () => void }) {
  const { data: a, reload } = useApi<any>(`/api/assets/${id}`, [id], 8000);
  const [ck, setCk] = useState("car");
  const [cv, setCv] = useState("");
  if (!a) return <Drawer open onClose={onClose}><Loading /></Drawer>;
  const an = a.analysis || {};
  const rec = a.recognition || {};
  return (
    <Drawer open onClose={onClose} title={a.filename}>
      <div className="space-y-4 text-sm">
        <div className="flex flex-wrap gap-2"><Badge tone={statusTone(a.status)}>{a.status}</Badge><Badge>{a.resolution}</Badge><Badge>{a.duration ? `${a.duration.toFixed(1)}s` : a.kind}</Badge>
          {a.published_media_id ? <Badge tone="ok">published</Badge> : <Badge>unpublished</Badge>}{a.duplicate_of && <Badge tone="warn">duplicate of #{a.duplicate_of}</Badge>}</div>
        {a.status_note && <div className="text-xs text-warn">{a.status_note}</div>}
        <div className="text-[11px] text-muted break-all">{a.path} — original is never modified</div>
        <Card title="Vehicle recognition (with uncertainty)">
          <div className="space-y-1 text-xs">
            <div>Status: <Badge tone={rec.status === "verified" ? "ok" : rec.status === "likely" ? "accent" : "warn"}>{rec.status || "not run"}</Badge> <span className="text-muted">{rec.source}</span></div>
            {rec.vehicle && <div className="text-sm font-medium">{rec.vehicle}</div>}
            {rec.candidates?.map((c: any, i: number) => <div key={i} className="text-muted">{c.make} {c.model} {c.generation} — {Math.round(c.confidence * 100)}% · {c.visual_evidence}</div>)}
            {rec.note && <div className="text-muted">{rec.note}</div>}
          </div>
          <div className="mt-3 flex gap-2">
            <select value={ck} onChange={(e) => setCk(e.target.value)} className="max-w-32">{["car", "category", "scene", "camera", "mount", "location", "event", "color"].map((x) => <option key={x}>{x}</option>)}</select>
            <input value={cv} onChange={(e) => setCv(e.target.value)} placeholder="Correct value (becomes verified)" />
            <Button small kind="primary" onClick={async () => { if (cv) { await post(`/api/assets/${id}/correct`, { key: ck, value: cv }); setCv(""); reload(); } }}>Save</Button>
          </div>
          <div className="mt-2 flex flex-wrap gap-1">{a.facts?.map((f: any) => <Badge key={f.id} tone="ok">{f.key}: {f.value}</Badge>)}</div>
        </Card>
        {an.kind === "video" && (
          <Card title="Analysis (measured)">
            <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-3">
              <div>Quality score: <b>{a.scores?.quality}</b></div><div>Hook score: <b>{a.scores?.hook}</b></div><div>Motion: <b>{an.motion?.intensity}</b></div>
              <div>Rhythm: <b>{an.editing_rhythm}</b> · {an.cut_count} cuts</div><div>Shake: <b>{an.camera_shake?.assessment}</b></div><div>Loop: <b>{an.loop_potential}</b></div>
              <div>Exposure: {an.exposure?.mean_brightness} {an.exposure?.night_like && "(night)"}</div><div>Clipped highlights: {an.exposure?.clipped_highlights_pct}%</div>
              <div>Audio: {an.audio?.available ? `${an.audio.mean_dbfs} dBFS${an.audio.clipping ? " · CLIPPING" : ""}` : "none"}</div>
            </div>
            {an.audio?.heuristic_classes && <div className="mt-2 text-[11px] text-muted">Audio heuristics: engine/exhaust-like {an.audio.heuristic_classes.engine_or_exhaust_like} · speech-like {an.audio.heuristic_classes.speech_like} · music-like {an.audio.heuristic_classes.music_like} ({an.audio.method})</div>}
            <div className="mt-3 text-xs"><b>Hook:</b> {an.hook?.assessment?.join("; ")}</div>
            <div className="mt-1 text-xs"><b>Strongest moments:</b> {an.strongest_moments?.map((m: any) => `${m.t}s (${m.why})`).join(" · ")}</div>
            <ul className="mt-3 list-disc space-y-1 ps-4 text-xs text-muted">{an.recommendations?.map((r: any, i: number) => <li key={i}>{r.t != null && <b className="text-fg">{r.t}s </b>}{r.text}</li>)}</ul>
          </Card>
        )}
        {an.kind === "photo" && <Card title="Photo analysis"><div className="text-xs">Sharpness {an.sharpness} · brightness {an.mean_brightness} · clipped {an.clipped_highlights_pct}% · thirds distance {an.thirds_distance}</div><ul className="mt-2 list-disc ps-4 text-xs text-muted">{an.recommendations?.map((r: string) => <li key={r}>{r}</li>)}</ul></Card>}
        {!!a.covers?.length && (
          <Card title="Cover suggestions (ranked by documented visual criteria — not a view prediction)">
            <div className="space-y-3">
              {a.covers.map((c: any) => (
                <div key={c.rank} className="flex gap-2">
                  <div className="text-center"><img src={c.previews.reel_9x16} className="h-36 rounded" /><div className="text-[10px] text-muted">Reel 9:16</div></div>
                  <div className="text-center"><img src={c.previews.grid_3x4} className="h-28 rounded" /><div className="text-[10px] text-muted">Grid 3:4</div></div>
                  <div className="text-center"><img src={c.previews.feed_4x5} className="h-30 rounded" /><div className="text-[10px] text-muted">Feed 4:5</div></div>
                  <div className="text-[11px] text-muted">#{c.rank} @ {c.t}s<br />score {Number(c.metrics.score).toFixed(2)}<br />sharp {Math.round(c.metrics.sharpness)}<br />centre {Number(c.metrics.centre_detail).toFixed(2)}</div>
                </div>
              ))}
            </div>
          </Card>
        )}
        <Card title="Edit previews (non-destructive)" right={<Button small onClick={() => post(`/api/assets/${id}/previews`)}>Generate</Button>}>
          {a.previews?.length ? a.previews.map((p: any) => (
            <div key={p.id} className="mb-3 rounded-lg bg-surface2 p-2 text-xs">
              <div className="flex justify-between"><b>{p.variant.replace(/_/g, " ")}</b><Badge tone={statusTone(p.status)}>{p.status}</Badge></div>
              <div className="text-muted">{p.rationale}</div>
              {p.url && <video src={p.url} controls className="mt-2 max-h-64 rounded" />}
              <div className="mt-1 flex gap-2">{p.otio_url && <a className="text-accent2" href={p.otio_url}>OTIO timeline</a>}{p.ffmpeg_cmd && <Copy text={p.ffmpeg_cmd} />}</div>
              {p.error && <div className="text-bad">{p.error}</div>}
            </div>
          )) : <Empty>No previews yet.</Empty>}
        </Card>
        <Card title="Captions">
          {a.captions?.map((c: any) => <div key={c.id} className="mb-2 rounded-lg bg-surface2 p-2"><div className="mb-1 flex gap-1"><Badge>{c.style}</Badge>{c.flags?.map((f: string) => <Badge key={f} tone="warn">{f}</Badge>)}</div><pre className="whitespace-pre-wrap font-sans text-xs">{c.text}</pre><Copy text={c.text} /></div>)}
          <Button small onClick={async () => { await post("/api/captions/generate", { asset_id: id }); reload(); }}>Generate captions</Button>
        </Card>
        <div className="flex gap-2"><Toggle on={a.approved_for_publish} label="Approved for publishing" onChange={async (v) => { await post(`/api/assets/${id}/approve`, { approved: v }); reload(); }} /><Button small onClick={() => post(`/api/assets/${id}/reanalyze`)}>Re-analyse</Button>{a.kind === "video" && <Button small kind="primary" onClick={async () => { await post("/api/company/produce", { asset_id: id }); window.location.hash = "#/studio"; }}>Send to studio · ارسله للشركة</Button>}</div>
      </div>
    </Drawer>
  );
}

function Folders() {
  const { data, reload } = useApi<any[]>("/api/folders");
  const [path, setPath] = useState("");
  const [pub, setPub] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  return (
    <Card title="Authorized folders (only these are ever scanned)">
      <div className="space-y-2">
        {data?.filter((f) => f.enabled).map((f) => (
          <div key={f.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-surface2 px-3 py-2 text-sm">
            <div><b>{f.label}</b> <span className="text-xs text-muted">{f.path}</span> {!f.available && <Badge tone="warn">drive disconnected</Badge>}{f.is_publish_folder && <Badge tone="accent">autopilot publish folder</Badge>}</div>
            <div className="flex items-center gap-2 text-xs text-muted">{f.file_count} files · scanned {bh(f.last_scan_at)}<Button small onClick={() => post(`/api/folders/${f.id}/scan`)}>Rescan</Button><Button small kind="ghost" onClick={async () => { await del(`/api/folders/${f.id}`); reload(); }}>Stop watching</Button></div>
          </div>
        ))}
        <div className="flex flex-wrap items-end gap-2">
          <div className="min-w-64 flex-1"><Field label="Folder path on this computer" hint="e.g. D:\Footage\Insta360 Exports  or  /Volumes/T7/Exports — whole drives and your home folder are refused."><input value={path} onChange={(e) => setPath(e.target.value)} /></Field></div>
          <Toggle on={pub} onChange={setPub} label="Restricted-Autopilot publish folder" />
          <Button kind="primary" onClick={async () => { setErr(null); try { await post("/api/folders", { path, is_publish_folder: pub }); setPath(""); reload(); } catch (e: any) { setErr(e.message); } }}><FolderPlus size={14} /> Authorize</Button>
        </div>
        <ErrorBox error={err} />
      </div>
    </Card>
  );
}

export default function Library() {
  const { t } = useI18n();
  const [tab, setTab] = useState("all");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [sel, setSel] = useState<number | null>(null);
  const list = useApi<any>(`/api/assets?limit=200${tab === "unpublished" ? "&unpublished=true" : ""}${tab === "video" || tab === "photo" ? `&kind=${tab}` : ""}`, [tab], 5000);
  const search = useApi<any>(query ? `/api/search?q=${encodeURIComponent(query)}` : null, [query]);
  const items = query ? search.data?.results || [] : list.data?.items || [];
  return (
    <Page title={t("Media Library")} subtitle="New files in authorized folders are detected, analysed and ranked automatically.">
      <Folders />
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); setQuery(q); }}>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder='Try "white GT-R at night", "unpublished exhaust clips", "best drag race reels", "Insta360"' />
        <Button type="submit" kind="primary"><Search size={14} /> {t("Search")}</Button>{query && <Button onClick={() => { setQ(""); setQuery(""); }}>Clear</Button>}
      </form>
      {!query && <Tabs tabs={[{ key: "all", label: "All" }, { key: "unpublished", label: "Never posted" }, { key: "video", label: "Videos" }, { key: "photo", label: "Photos" }]} value={tab} onChange={setTab} />}
      {query && <div className="text-xs text-muted">{search.data?.method}</div>}
      {(query ? search.loading : list.loading) ? <Loading /> : !items.length ? <Empty>No media yet. Authorize a folder above.</Empty> : (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
          {items.map((a: any) => (
            <button key={`${a.type || "l"}${a.id}`} onClick={() => a.type === "published" ? null : setSel(a.id)} className="card overflow-hidden text-start hover:border-accent">
              <Thumb src={a.thumb} className="aspect-video w-full" />
              <div className="space-y-1 p-2">
                <div className="truncate text-xs">{a.filename || a.caption?.split("\n")[0]}</div>
                <div className="flex flex-wrap gap-1">
                  {a.type === "published" ? <Badge tone="ok">published</Badge> : <Badge tone={statusTone(a.status)}>{a.status}</Badge>}
                  {a.progress && <ProgressBar pct={a.progress.pct} step={a.progress.step} />}
                  {a.tags?.vehicle?.value && <Badge tone={a.tags.vehicle.verified ? "ok" : "muted"}>{a.tags.vehicle.value}</Badge>}
                  {a.tags?.night?.value && <Badge>night</Badge>}{a.tags?.engine_audio?.value && <Badge>engine audio</Badge>}
                </div>
                {a.scores?.quality != null && <div className="text-[10px] text-muted">quality {a.scores.quality} · hook {a.scores.hook ?? "—"} {a.duration ? `· ${fmt(a.duration, 1)}s` : ""}</div>}
              </div>
            </button>
          ))}
        </div>
      )}
      {sel && <AssetDetail id={sel} onClose={() => setSel(null)} />}
    </Page>
  );
}
