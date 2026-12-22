import { useState } from "react";
import { post, useApi } from "../api";
import { Badge, Button, Card, Empty, Loading, Page, Thumb } from "../components/ui";
import { useI18n } from "../i18n";
import { AssetDetail } from "./Library";

function Drafts() {
  const { t } = useI18n();
  const { data, reload } = useApi<any>("/api/studio/recuts");
  const res = useApi<any>("/api/studio/rescue?limit=1");
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const act = async (id: string, what: "publish" | "discard") => {
    setBusy(id); setErr(null);
    try { await post(`/api/studio/recuts/${id}/${what}`); reload(); } catch (e: any) { setErr(e?.message || String(e)); } finally { setBusy(null); }
  };
  const items = (data?.items || []).filter((s: any) => s.status !== "discarded");
  return (
    <Card title={t("New edits waiting for you")}>
      <p className="mb-3 text-xs text-muted">{t("Strong Reels whose YouTube copy got almost no views")}: <b><bdi>{res.data?.total ?? "…"}</bdi></b>. {t("Each gets a different edit, at most two a day. Nothing goes up until you press Publish.")}</p>
      {err && <div className="mb-2 text-xs text-bad">{err}</div>}
      {!items.length ? <Empty>{t("No edits yet.")}</Empty> : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {items.map((s: any) => (
            <div key={s.id} className="space-y-2">
              <video src={`/api/studio/recuts/${s.id}/file`} controls preload="metadata" playsInline className="aspect-[9/16] w-full rounded-[8px] bg-black" />
              <div className="text-[13px] font-medium" dir="auto">{s.title}</div>
              <div className="flex flex-wrap gap-1"><Badge tone={s.status === "ready" || s.status === "published" ? "ok" : "warn"}>{t(s.status)}</Badge><Badge>{Math.round(s.duration || 0)}s</Badge></div>
              {s.original && <div className="text-xs text-muted">{t("Instagram")}: <bdi>{Number(s.original.instagram_views).toLocaleString()}</bdi> · {t("first Short")}: <bdi>{s.original.views}</bdi></div>}
              {!!s.qc?.reasons?.length && <div className="text-xs text-muted">{s.qc.reasons.slice(0, 2).join(" · ")}</div>}
              {s.status === "published" ? <a className="text-xs underline" href={s.url} target="_blank" rel="noreferrer">YouTube</a> : (
                <div className="flex gap-2">
                  <Button small kind="primary" disabled={s.status !== "ready" || busy === s.id} onClick={() => act(s.id, "publish")}>{t("Publish")}</Button>
                  <Button small disabled={busy === s.id} onClick={() => act(s.id, "discard")}>{t("Discard")}</Button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

export default function Editor() {
  const { t } = useI18n();
  const { data, loading } = useApi<any>("/api/assets?kind=video&status=analyzed&limit=200");
  const [sel, setSel] = useState<number | null>(null);
  return (
    <Page title={t("Video Editor")} subtitle="Non-destructive previews (stronger opening, short cut, loop, 9:16, slow-mo when the source fps allows, engine-sound cut, highlights). Originals are never overwritten; no sounds are added or events fabricated. Export as MP4 preview, FFmpeg command or OpenTimelineIO.">
      <div className="mb-5"><Drafts /></div>
      {loading ? <Loading /> : !data?.items?.length ? <Empty>No analysed videos yet.</Empty> : (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
          {data.items.map((a: any) => (
            <button key={a.id} onClick={() => setSel(a.id)} className="card overflow-hidden text-start hover:border-accent">
              <Thumb src={a.thumb} className="aspect-video w-full" />
              <div className="p-2 text-xs"><div className="truncate">{a.filename}</div><Badge>hook {a.scores?.hook ?? "—"}</Badge></div>
            </button>
          ))}
        </div>
      )}
      {sel && <AssetDetail id={sel} onClose={() => setSel(null)} />}
    </Page>
  );
}
