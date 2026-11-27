import { useState } from "react";
import { useApi } from "../api";
import { Badge, Empty, Loading, Page, Thumb } from "../components/ui";
import { useI18n } from "../i18n";
import { AssetDetail } from "./Library";

export default function Editor() {
  const { t } = useI18n();
  const { data, loading } = useApi<any>("/api/assets?kind=video&status=analyzed&limit=200");
  const [sel, setSel] = useState<number | null>(null);
  return (
    <Page title={t("Video Editor")} subtitle="Non-destructive previews (stronger opening, short cut, loop, 9:16, slow-mo when the source fps allows, engine-sound cut, highlights). Originals are never overwritten; no sounds are added or events fabricated. Export as MP4 preview, FFmpeg command or OpenTimelineIO.">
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
