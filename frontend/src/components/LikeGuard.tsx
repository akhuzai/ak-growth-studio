import { useState } from "react";
import { ShieldAlert, ShieldCheck } from "lucide-react";
import { post } from "../api";
import { Button } from "./ui";
import { useI18n } from "../i18n";

const ago = (ts?: string | null) => {
  if (!ts) return null;
  const s = Math.max(0, Math.round((Date.now() - new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(ts) ? ts : ts + "Z").getTime()) / 1000));
  return s < 60 ? `${s}s` : s < 3600 ? `${Math.round(s / 60)}m` : `${Math.round(s / 3600)}h`;
};

/** Red banner when the like guard stopped likes, with a two-press Resume. */
export function LikeGuardBanner({ g, onChange }: { g: any; onChange?: () => void }) {
  const { t } = useI18n();
  const [sure, setSure] = useState(false);
  if (!g?.stopped) return null;
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-[10px] border border-bad/50 bg-bad/10 px-4 py-3">
      <ShieldAlert size={20} className="shrink-0 text-bad" />
      <div className="min-w-0 flex-1">
        <div className="text-[14px] font-semibold text-bad">{t("Likes stopped by the like guard")}</div>
        <div className="text-[12.5px] text-muted" dir="auto">{g.stopped.reason} - {ago(g.stopped.at)} {t("ago")}. {t("Queued likes are kept.")}</div>
      </div>
      <Button kind={sure ? "danger" : "default"} small onClick={async () => {
        if (!sure) { setSure(true); setTimeout(() => setSure(false), 6000); return; }
        setSure(false); await post("/api/comments/like-guard/resume"); onChange?.();
      }}>{sure ? t("Press again to resume likes") : t("Resume likes")}</Button>
    </div>
  );
}

/** One line for the like speed card: when the guard last confirmed likes land. */
export function LikeGuardLine({ g, onChange }: { g: any; onChange?: () => void }) {
  const { t } = useI18n();
  if (!g) return null;
  if (!g.enabled) return <div className="text-[12.5px] text-warn">{t("Like guard is off")}</div>;
  const last = g.last;
  const okTxt = g.stopped ? t("stopped - press Resume likes") : last?.ok === true ? t("likes are landing") : last?.ok === false ? t("likes are NOT landing") : last?.note ? t("checked, see note") : t("waiting for the first check");
  return (
    <div className="space-y-1 text-[12.5px]">
      <div className="flex items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 text-muted"><ShieldCheck size={13} className={g.stopped ? "text-bad" : last?.ok === true ? "text-ok" : "text-muted"} />{t("Like guard: every {n} likes").replace("{n}", String(g.every))}</span>
        <Button small kind="ghost" onClick={async () => { await post("/api/comments/like-guard/check-now"); onChange?.(); }}>{t("Check now")}</Button>
      </div>
      <div className={g.stopped || last?.ok === false ? "text-bad" : last?.ok === true ? "text-ok" : "text-muted"} dir="auto">
        {okTxt}{g.checked_at ? ` - ${ago(g.checked_at)} ${t("ago")}` : ""}{g.since_check != null ? ` - ${t("{n} since").replace("{n}", String(g.since_check))}` : ""}
      </div>
      {!g.stopped && last?.note && last?.ok !== true && <div className="text-[11.5px] text-muted" dir="auto">{last.note}</div>}
    </div>
  );
}
