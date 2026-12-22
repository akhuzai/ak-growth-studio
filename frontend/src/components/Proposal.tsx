import { useState } from "react";
import { post } from "../api";
import { useI18n } from "../i18n";
import { Copy } from "./ui";

export const KIND: Record<string, string> = { idea: "Idea to film", collab: "Business offer", setting: "Change a setting", hire: "New employee", rule: "New rule", edit: "Edit", replies: "Local AI replies", languages: "YouTube languages", trials: "Trial Reels test" };

/** One decision: what, why, who checked it. Approve carries it out now; the reason of a "no" is what the company learns from. */
export function ProposalCard({ p, onDone }: { p: any; onDone: () => void }) {
  const { t } = useI18n();
  const [mode, setMode] = useState<"" | "edit" | "no">("");
  const [title, setTitle] = useState(p.title);
  const [body, setBody] = useState(p.body);
  const [why, setWhy] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [res, setRes] = useState<any>(null);
  const cur = res || p;
  const versions: any[] = p.kind === "trials" ? p.payload?.versions || [] : [];
  const [off, setOff] = useState<string[]>([]);
  const few = versions.length > 0 && versions.length - off.length < 2;
  const send = async (verdict: string) => {
    setBusy(true); setErr(null);
    try {
      setRes(await post(`/api/office/proposals/${p.id}`, { verdict, note: why.trim() || null, ...(mode === "edit" ? { title, body } : {}), ...(versions.length && verdict === "approved" ? { keep: versions.map((v) => v.rid).filter((r) => !off.includes(r)) } : {}) }));
      setMode(""); setTimeout(onDone, 2500);
    } catch (e: any) { setErr(e?.message || String(e)); } finally { setBusy(false); }
  };
  const quiet = "h-11 rounded-[14px] px-4 text-[14px] text-muted hover:text-fg";
  return (
    <article className="rounded-[20px] bg-surface p-5" dir="auto">
      <div className="text-[12.5px] text-muted">{t(KIND[p.kind] || p.kind)}</div>
      {mode === "edit" ? (
        <div className="mt-2 space-y-2">
          <input value={title} onChange={(e) => setTitle(e.target.value)} aria-label={t("Title")} dir="auto" />
          <textarea value={body} onChange={(e) => setBody(e.target.value)} rows={8} aria-label={t("Text")} dir="auto" />
        </div>
      ) : (
        <>
          <h3 className="mt-0.5 text-[17px] font-semibold leading-snug"><bdi>{cur.title}</bdi></h3>
          <p className="mt-2 whitespace-pre-wrap break-words text-[14px] leading-[1.75]" dir="auto">{cur.body}</p>
        </>
      )}
      {p.kind === "trials" && (
        <>
          <div className="mt-4 flex gap-3 overflow-x-auto pb-1">
            {versions.map((v: any, i: number) => (
              <figure key={v.rid} className="w-[132px] shrink-0">
                <video src={`/api/studio/recuts/${v.rid}/file#t=0.1`} controls muted playsInline preload="metadata" className="aspect-[9/16] w-full rounded-[12px] bg-surface2 object-cover" />
                <figcaption className="mt-1 text-[13px]">
                  {cur.status === "pending" ? (
                    <label className="flex h-11 items-center gap-2"><input type="checkbox" className="h-5 w-5" checked={!off.includes(v.rid)} onChange={() => setOff(off.includes(v.rid) ? off.filter((r) => r !== v.rid) : [...off, v.rid])} />{t("Version")} {i + 1}</label>
                  ) : <>{t("Version")} {i + 1}</>}
                </figcaption>
              </figure>
            ))}
          </div>
          {few && <p className="mt-2 text-[13px] text-bad">{t("Leave at least two versions ticked, to compare.")}</p>}
          <p className="mt-2 text-[13px] text-muted">{t("Same video and caption, different openings. They go up as Trial Reels, one an hour, only for people who don't follow you. Collab names are not possible on trials.")}</p>
        </>
      )}
      {!!p.reviews?.length && <p className="mt-3 text-[12.5px] text-muted">{t("Checked by two employees")}: {p.reviews.map((r: any) => r.note).join("، ")}</p>}
      {cur.status === "pending" ? (
        mode === "no" ? (
          <form className="mt-4 flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); send("rejected"); }}>
            <input value={why} onChange={(e) => setWhy(e.target.value)} placeholder={t("Why not? (optional, I learn from it)")} dir="auto" className="min-w-[200px] flex-1" autoFocus />
            <button disabled={busy} className="h-11 rounded-[14px] bg-ink px-5 text-[14px] font-medium text-on-ink">{t("Reject")}</button>
            <button type="button" className={quiet} onClick={() => setMode("")}>{t("Back")}</button>
          </form>
        ) : (
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <button disabled={busy || few} onClick={() => send("approved")} className="h-11 rounded-[14px] bg-ink px-6 text-[14.5px] font-semibold text-on-ink disabled:opacity-60">{t("Approve")}</button>
            <button disabled={busy} className={quiet} onClick={() => setMode(mode === "edit" ? "" : "edit")}>{mode === "edit" ? t("Back") : t("Edit")}</button>
            <button disabled={busy} className={quiet} onClick={() => setMode("no")}>{t("Reject")}</button>
            {p.kind === "collab" && <Copy text={body} />}
          </div>
        )
      ) : (
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <p className={`text-[13.5px] ${cur.status === "failed" ? "text-bad" : cur.status === "done" ? "text-ok" : "text-muted"}`}>{cur.result || t(cur.status === "rejected" ? "Rejected" : cur.status)}</p>
          {p.kind === "collab" && cur.status === "done" && <Copy text={cur.body} />}
        </div>
      )}
      {err && <p className="mt-2 text-[13px] text-bad" dir="auto">{err}</p>}
    </article>
  );
}
