import { useState } from "react";
import { bh, fmt, post, useApi } from "../api";
import { Badge, Button, Card, Drawer, Empty, Field, JsonView, Loading, Page, Tabs, Thumb } from "../components/ui";
import { useI18n } from "../i18n";

// Instagram reports watch time in milliseconds and skip rate as a percent.
export function metricText(x: any): string {
  if (!x?.available || x.value == null) return "N/A";
  if (x.unit === "ms") return x.value >= 3_600_000 ? `${fmt(Math.round(x.value / 3_600_000))} h` : `${(x.value / 1000).toFixed(1)} s`;
  if (x.unit === "pct") return `${x.value}%`;
  return fmt(x.value);
}

const KIND_LABEL: Record<string, string> = { reel: "Regular reel", trial: "Trial Reel", possible_trial: "Possible Trial Reel (not in your profile feed)", post: "Feed post", story: "Story" };

export function KindBadge({ kind }: { kind: string }) {
  if (kind === "trial") return <Badge tone="accent">Trial</Badge>;
  if (kind === "possible_trial") return <Badge tone="warn">Trial?</Badge>;
  return null;
}

export function MediaDetail({ id, onClose }: { id: number; onClose: () => void }) {
  const { data: m, reload } = useApi<any>(`/api/media/${id}`, [id]);
  const [k, setK] = useState("camera");
  const [v, setV] = useState("");
  if (!m) return <Drawer open onClose={onClose}><Loading /></Drawer>;
  const video = m.features?.video;
  return (
    <Drawer open onClose={onClose} title="Post intelligence">
      <div className="space-y-4">
        <div className="flex gap-4">
          <Thumb src={m.thumb} className="h-44 w-26 shrink-0 rounded-lg" />
          <div className="min-w-0 space-y-1 text-sm">
            <pre className="whitespace-pre-wrap font-sans">{m.caption || "(no caption)"}</pre>
            <div className="text-xs text-muted">{bh(m.timestamp)} · {KIND_LABEL[m.reel_kind] || m.media_product_type} · {m.origin}</div>
            <div className="text-xs">♥ <span className="num">{fmt(m.like_count)}</span> · 💬 <span className="num">{fmt(m.comments_count)}</span> <span className="text-muted">(Instagram counts)</span></div>
            {m.media_product_type === "REELS" && (
              <div className="flex flex-wrap items-center gap-2 pt-1">
                {m.reel_kind !== "trial" && <Button small onClick={async () => { await post(`/api/media/${id}/trial`, { is_trial: true }); reload(); }}>This is a Trial Reel</Button>}
                {(m.reel_kind === "trial" || m.reel_kind === "possible_trial") && <Button small onClick={async () => { await post(`/api/media/${id}/trial`, { is_trial: false }); reload(); }}>Regular reel, not a trial</Button>}
              </div>
            )}
            {m.permalink && <a href={m.permalink} target="_blank" rel="noreferrer" className="text-xs text-accent2">Open on Instagram</a>}
            <div><Badge tone={m.analysis_level === "full" ? "ok" : "warn"}>analysis: {m.analysis_level}</Badge> {m.analysis_note && <span className="text-[11px] text-warn">{m.analysis_note}</span>}</div>
          </div>
        </div>
        <Card title="Metrics (latest snapshot)">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {Object.entries(m.metrics || {}).map(([key, x]: any) => (
              <div key={key} className="rounded-lg bg-surface2 p-2" title={`${x.definition}\nSource: ${x.source}${x.error ? `\n${x.error}` : ""}`}>
                <div className="text-[11px] text-muted">{x.label}{x.cross_platform && " (IG+FB)"}</div>
                <div className={`num text-lg ${x.available ? "" : "text-muted"}`}>{metricText(x)}</div>
                <div className="text-[10px] text-muted">{x.age_hours != null ? `@${x.age_hours}h · ` : ""}{x.captured_at ? bh(x.captured_at) : "never returned"}</div>
              </div>
            ))}
          </div>
        </Card>
        <Card title="Checkpoints (views)">
          {m.checkpoints?.length ? <div className="flex flex-wrap gap-2">{m.checkpoints.map((c: any, i: number) => <Badge key={i}>{c.checkpoint}: {fmt(c.value)}</Badge>)}</div> : <Empty>No checkpoint snapshots yet (1h/3h/6h/12h/24h/48h/72h/7d/30d as they occur).</Empty>}
        </Card>
        {video && (
          <Card title="Video analysis (measured from the file)">
            <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-3">
              <div>Motion: <b>{video.motion?.intensity}</b></div><div>Rhythm: <b>{video.editing_rhythm}</b> ({video.cut_count} cuts)</div>
              <div>Shake: <b>{video.camera_shake?.assessment}</b></div><div>Night-like: <b>{String(video.exposure?.night_like)}</b></div>
              <div>Loop: <b>{video.loop_potential}</b></div><div>Strongest: <b>{video.strongest_moments?.[0]?.t ?? "—"}s</b></div>
            </div>
            <ul className="mt-3 list-disc space-y-1 ps-4 text-xs text-muted">{video.recommendations?.map((r: any, i: number) => <li key={i}>{r.t != null && <b className="text-fg">{r.t}s </b>}{r.text}</li>)}</ul>
          </Card>
        )}
        <Card title="Verified facts for THIS post (used for replies & captions)">
          <div className="mb-2 flex flex-wrap gap-2">{m.facts?.map((f: any) => <Badge key={f.id} tone="ok">{f.key}: {f.value}</Badge>)}{!m.facts?.length && <span className="text-xs text-muted">None yet — the AI will not state camera/location/car for this post until you verify them.</span>}</div>
          <div className="flex gap-2">
            <select value={k} onChange={(e) => setK(e.target.value)} className="max-w-32">{["camera", "mount", "location", "car", "event", "race"].map((x) => <option key={x}>{x}</option>)}</select>
            <input value={v} onChange={(e) => setV(e.target.value)} placeholder="e.g. Insta360 X5" />
            <Button small kind="primary" onClick={async () => { if (v) { await post(`/api/media/${id}/facts`, { key: k, value: v }); setV(""); reload(); } }}>Verify</Button>
          </div>
        </Card>
        <details><summary className="cursor-pointer text-xs text-muted">Tags & momentum (raw)</summary><JsonView value={{ tags: m.tags, momentum: m.momentum }} /></details>
      </div>
    </Drawer>
  );
}

export default function Reels() {
  const { t } = useI18n();
  const [kind, setKind] = useState("reels");
  const [q, setQ] = useState("");
  const [sel, setSel] = useState<number | null>(null);
  const { data, loading } = useApi<any>(`/api/media?kind=${kind}&limit=120${q ? `&q=${encodeURIComponent(q)}` : ""}`, [kind, q]);
  return (
    <Page title={t("Reels Intelligence")} subtitle="Every post discovered automatically through the official API — historical audit plus new posts.">
      <div className="flex flex-wrap gap-2"><Tabs tabs={[{ key: "reels", label: "Reels" }, { key: "trials", label: "Trial Reels" }, { key: "posts", label: "Photos & carousels" }, { key: "stories", label: "Stories" }, { key: "", label: "All" }]} value={kind} onChange={setKind} />
        <div className="w-56"><Field label=""><input placeholder="Search captions" value={q} onChange={(e) => setQ(e.target.value)} /></Field></div></div>
      {loading ? <Loading /> : !data?.items?.length ? <Empty>No posts synced yet.</Empty> : (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
          {data.items.map((m: any) => (
            <button key={m.id} onClick={() => setSel(m.id)} className="card overflow-hidden text-start hover:border-accent">
              <Thumb src={m.thumb} className="aspect-[9/16] w-full" />
              <div className="space-y-1 p-2">
                <div className="truncate text-xs">{m.caption?.split("\n")[0] || "—"}</div>
                <div className="flex items-center justify-between text-[11px] text-muted"><span className="num">{fmt(m.views_latest)} views</span><span>{bh(m.timestamp).split(",")[0]}</span></div>
                <div className="text-[11px] text-muted">♥ <span className="num">{fmt(m.like_count)}</span> · 💬 <span className="num">{fmt(m.comments_count)}</span></div>
                <div className="flex flex-wrap gap-1"><KindBadge kind={m.reel_kind} />{m.momentum?.hot && <Badge tone="accent">{m.momentum.stage?.replace(/_/g, " ")}</Badge>}{m.analysis_level !== "full" && <Badge tone="warn">{m.analysis_level}</Badge>}</div>
              </div>
            </button>
          ))}
        </div>
      )}
      {sel && <MediaDetail id={sel} onClose={() => setSel(null)} />}
    </Page>
  );
}
