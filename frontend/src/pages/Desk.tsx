import { useEffect, useRef, useState } from "react";
import { ExternalLink, Plus, X } from "lucide-react";
import { fmt, post, useApi } from "../api";
import { ProposalCard } from "../components/Proposal";
import { Loading } from "../components/ui";
import { useI18n } from "../i18n";

const file = (id: string, plate?: any) => `/api/studio/recuts/${id}/file${plate?.state === "done" ? `?v=${encodeURIComponent(plate.at)}` : ""}`;
const BH = "Asia/Bahrain";
const names = (xs: any[]): string[] => (xs || []).map((x) => x.username);

function Poster({ id }: { id: string }) {
  return <video src={`${file(id)}#t=0.1`} preload="metadata" muted playsInline className="h-[64px] w-[36px] shrink-0 rounded-[8px] bg-surface2 object-cover" />;
}

/** Accounts as removable names, with a small field to add one. */
function People({ label, value, onChange, max }: { label: string; value: string[]; onChange: (v: string[]) => void; max: number }) {
  const { t } = useI18n();
  const [q, setQ] = useState("");
  const add = () => { const u = q.trim().replace(/^@/, ""); if (/^[\w.]{1,30}$/.test(u) && !value.includes(u) && value.length < max) { onChange([...value, u]); setQ(""); } };
  return (
    <div>
      <div className="mb-1.5 text-[13px] text-muted">{label}</div>
      <div className="flex flex-wrap items-center gap-1.5">
        {value.map((u) => (
          <span key={u} className="inline-flex items-center gap-1 rounded-full bg-surface2 py-1 pe-1 ps-3 text-[13px]"><bdi>@{u}</bdi>
            <button onClick={() => onChange(value.filter((x) => x !== u))} aria-label={`${t("Remove")} ${u}`} className="rounded-full p-1 text-muted hover:text-fg"><X size={13} /></button></span>
        ))}
        {value.length < max && (
          <span className="inline-flex items-center">
            <input dir="ltr" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } }} onBlur={add}
              placeholder="@" aria-label={`${t("Add")}: ${label}`} className="!w-[120px] !rounded-full !py-1 !text-[13px]" />
            <button onClick={add} aria-label={t("Add")} className="p-1.5 text-muted hover:text-fg"><Plus size={15} /></button>
          </span>
        )}
      </div>
    </div>
  );
}

/** Hide the number plate all through the video, before he decides. The buttons below wait until it is done. */
function Plate({ p, s, busy, onHide, onUndo }: { p: any; s: (ar: string, en: string) => string; busy: boolean; onHide: () => void; onUndo: () => void }) {
  const st = p?.state;
  const clock = (x: number) => `${Math.floor(x / 60)}:${String(Math.floor(x % 60)).padStart(2, "0")}`;
  if (st === "queued" || st === "working") return (
    <div className="mt-7 w-full max-w-[430px]" role="status">
      <div className="flex items-baseline justify-between text-[14px]"><span>{s("نغطي اللوحة، انتظر شوي", "Hiding the plate, one moment")}</span><b className="num">{p.pct || 0}%</b></div>
      <div className="mt-2 h-[8px] overflow-hidden rounded-full bg-surface2"><div className="heat h-full rounded-full transition-[width] duration-700" style={{ width: `${Math.max(3, p.pct || 0)}%` }} /></div>
    </div>
  );
  if (st === "done") return (
    <div className="mt-7 w-full max-w-[430px]">
      <div className="flex min-h-[52px] items-center justify-between gap-3 rounded-[18px] bg-ok/12 px-4 text-[15px] text-ok">
        <span>{s("اللوحة مغطاة", "The plate is hidden")}</span>
        <button disabled={busy} onClick={onUndo} className="h-11 rounded-full px-2 text-[14px] text-fg underline underline-offset-4 disabled:opacity-60">{s("رجّع اللوحة", "Show the plate")}</button>
      </div>
      {!!p.open?.length && <p className="mt-2 text-[13px] text-muted">{s("ما لقيت لوحة في هالثواني، شوفها: ", "No plate was found in these seconds, have a look: ")}<bdi className="num">{p.open.slice(0, 5).map(([a, b]: number[]) => `${clock(a)}-${clock(b)}`).join(", ")}</bdi></p>}
    </div>
  );
  return (
    <div className="mt-7 w-full max-w-[430px]">
      <button disabled={busy} onClick={onHide} className="h-[52px] w-full rounded-[18px] bg-surface2 text-[16px] font-semibold hover:brightness-110 disabled:opacity-60">{s("غطّ لوحة السيارة", "Hide the number plate")}</button>
      {st === "none" && <p className="mt-2 text-[13px] text-warn">{s("ما لقيت لوحة سيارة في هالفيديو.", "No number plate was found in this video.")}</p>}
      {st === "failed" && <p className="mt-2 text-[13px] text-bad" dir="auto">{s("ما ضبطت. جرب مرة ثانية.", "It did not work. Try again.")} {p.why}</p>}
    </div>
  );
}

/** One question on the page: does today's video go on Instagram, with these words and these people?
    His footage fills it. YouTube runs by itself underneath. */
export default function Desk() {
  const { t, lang } = useI18n();
  const { data, loading, error, reload } = useApi<any>("/api/studio/desk", [], 20000);
  const box = useApi<any>("/api/office/inbox", [], 20000);
  const props: any[] = (box.data?.items || []).filter((x: any) => x.reviews);
  const links: any[] = (box.data?.items || []).filter((x: any) => x.kind === "link");
  const [sel, setSel] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [arm, setArm] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState(false);
  const s = (ar: string, en: string) => (lang === "ar" ? ar : en);
  const [cap, setCap] = useState("");
  const [collab, setCollab] = useState<string[]>([]);
  const [tags, setTags] = useState<string[]>([]);
  const words = useRef<HTMLTextAreaElement>(null);
  const daily: any[] = data?.daily || [];
  const list: any[] = [...daily, ...(data?.waiting || [])];
  const cur = list.find((s) => s.id === sel) || list[0];
  const ig = cur?.target === "instagram";
  const working = ["queued", "working"].includes(cur?.plate?.state);
  useEffect(() => { if (!working) return; const i = setInterval(reload, 3000); return () => clearInterval(i); }, [working, reload]);
  // each field follows the server (new Collab names arrive while the page is open) until he changes that field himself
  const mine = useRef<Record<string, boolean>>({});
  useEffect(() => { setArm(null); setErr(null); mine.current = {}; }, [cur?.id]);
  const server = cur ? JSON.stringify([cur.id, cur.caption, cur.collaborators, cur.user_tags]) : "";
  useEffect(() => {
    if (!cur) return;
    if (!mine.current.cap) setCap(cur.caption || "");
    if (!mine.current.collab) setCollab(names(cur.collaborators));
    if (!mine.current.tags) setTags(names(cur.user_tags));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [server]);
  useEffect(() => { const e = words.current; if (e) { e.style.height = "auto"; e.style.height = `${e.scrollHeight + 2}px`; } }, [cap, cur?.id]);

  // the server sends UTC without a zone
  const when = (iso: string) => {
    const d = new Date(/Z|[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`);
    const loc = lang === "ar" ? "ar-BH-u-nu-latn" : "en-GB";
    const day = (x: Date) => x.toLocaleDateString("en-CA", { timeZone: BH });
    const a = d.toLocaleTimeString(loc, { timeZone: BH, hour: "numeric", minute: "2-digit" });
    if (day(d) === day(new Date())) return t("today at {a}").replace("{a}", a);
    if (day(d) === day(new Date(Date.now() + 864e5))) return t("tomorrow at {a}").replace("{a}", a);
    return t("{d} at {a}").replace("{d}", d.toLocaleDateString(loc, { timeZone: BH, weekday: "long" })).replace("{a}", a);
  };
  const call = async (path: string, body: any, next?: string) => {
    setBusy(true); setErr(null);
    try {
      await post(`/api/studio/${path}`, body);
      if (next) { const k = list.findIndex((s) => s.id === next); setSel((list[k + 1] || list[0])?.id ?? null); }
      await reload();
    } catch (e: any) { setErr(e?.message || String(e)); } finally { setBusy(false); setArm(null); }
  };
  const approve = () => (ig ? call(`daily/${cur.id}/approve`, { caption: cap, collaborators: collab, user_tags: tags }, cur.id) : call(`recuts/${cur.id}/approve`, {}, cur.id));
  const discard = (id: string, next?: string) => (arm === id ? call(`recuts/${id}/discard`, {}, next) : setArm(id));
  const reject = (id: string, body: any, next?: string) => call(`recuts/${id}/discard`, body, next).then(() => setNote(true));
  const WHY: [string, string][] = [["clip", "The clip"], ["caption", "The caption"], ["car", "The car"], ["duplicate", "Repeated"], ["quality", "The quality"]];

  if (loading && !data) return <Loading />;
  if (!data) return <div className="p-8 text-center text-muted">{error}</div>;
  const row = (s: any, time: string, end: any) => (
    <li key={s.id} className="flex items-center gap-3.5">
      <Poster id={s.id} />
      <div className="min-w-0 flex-1"><div className="truncate font-medium"><bdi>{s.title}</bdi></div><div className="text-[12.5px] text-muted">{time}</div></div>
      {end}
    </li>
  );
  const round = "shrink-0 rounded-full p-2 text-muted hover:bg-surface2 hover:text-fg";

  return (
    <div className="mx-auto w-full max-w-[1180px] px-4 pb-10 pt-1 md:px-7">
      {cur ? (
        <section className="grid items-start gap-6 md:grid-cols-[minmax(0,min(40vw,calc((100vh-110px)*9/16)))_minmax(0,1fr)] md:gap-12">
          <video key={`${cur.id}${cur.plate?.state === "done"}`} src={file(cur.id, cur.plate)} controls autoPlay muted loop playsInline
            className="mx-auto aspect-[9/16] max-h-[56vh] w-auto max-w-full rounded-[26px] bg-black md:sticky md:top-0 md:max-h-none md:w-full" />
          <div className="min-w-0 md:pt-4">
            <h1 className="text-[24px] font-semibold tracking-[-0.02em] md:text-[34px]">{ig ? t("Today's Reel") : t("New video for YouTube")}</h1>
            <p className="mt-1 text-[13.5px] text-muted">
              {ig ? t("Goes to Instagram {a}").replace("{a}", when(data.daily_next)) : t("Goes to YouTube {a}").replace("{a}", when(data.next_free))}
              {" · "}{t("{n} s").replace("{n}", String(Math.round(cur.duration || 0)))}
            </p>
            {ig ? (
              <div className="mt-5 space-y-5">
                <textarea ref={words} dir="ltr" value={cap} onChange={(e) => { mine.current.cap = true; setCap(e.target.value); }} aria-label={t("Caption")} rows={8}
                  className="!rounded-[18px] !border-transparent !bg-surface !p-4 !text-[14.5px] leading-[1.7]" />
                <People label={t("Collab invites")} value={collab} onChange={(v) => { mine.current.collab = true; setCollab(v); }} max={5} />
                <People label={t("Tagged in the video")} value={tags} onChange={(v) => { mine.current.tags = true; setTags(v); }} max={20} />
              </div>
            ) : <p className="mt-5 text-[20px] font-medium"><bdi>{cur.title}</bdi></p>}
            <Plate p={cur.plate} s={s} busy={busy} onHide={() => call(`recuts/${cur.id}/plate`, {})} onUndo={() => call(`recuts/${cur.id}/plate/undo`, {})} />
            <div className="mt-4 flex w-full max-w-[430px] gap-3">
              <button disabled={busy || working} onClick={approve} className="approve h-[60px] flex-[2] rounded-[20px] text-[19px] font-bold disabled:opacity-60">{t("Approve")}</button>
              <button disabled={busy} onClick={() => { setNote(false); setArm(arm === cur.id ? null : cur.id); }} aria-expanded={arm === cur.id}
                className="h-[60px] flex-1 rounded-[20px] bg-bad/15 text-[17px] font-bold text-bad hover:bg-bad/25 disabled:opacity-60">{t("Reject")}</button>
            </div>
            {note && !err && <p role="status" className="mt-3 text-[13.5px] text-good">{t("Rejected. It never comes back. The next one is being made.")}</p>}
            {ig && collab.length > 0 && <p className="mt-2 text-[12.5px] text-muted">{t("The Collab invites go out when it is posted.")}</p>}
            <div className="mt-4 flex flex-wrap items-center gap-x-6 gap-y-2 text-[14px]">
              {arm === cur.id ? (
                <div className="flex w-full flex-wrap items-center gap-2" role="group" aria-label={t("What is wrong with it?")}>
                  <span className="w-full text-[13px] text-muted">{t("What is wrong with it? The editors learn from your answer.")}</span>
                  {WHY.map(([k, l]) => <button key={k} disabled={busy} onClick={() => reject(cur.id, { reason: k }, cur.id)} className="h-10 rounded-full bg-surface2 px-4 text-[13.5px]">{t(l)}</button>)}
                  <button disabled={busy} onClick={() => reject(cur.id, {}, cur.id)} className="h-10 rounded-full bg-bad/15 px-4 text-[13.5px] font-semibold text-bad">{t("Just reject it")}</button>
                  <button onClick={() => setArm(null)} className="h-10 px-3 text-[13.5px] text-muted hover:text-fg">{t("Back")}</button>
                </div>
              ) : null}
              {cur.original?.permalink && (
                <a href={cur.original.permalink} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 text-muted hover:text-fg">
                  {t("Made from a Reel with {n} views").replace("{n}", fmt(cur.original.instagram_views))}<ExternalLink size={14} /></a>
              )}
            </div>
            {err && <p className="mt-3 text-[13px] text-bad" dir="auto">{err}</p>}
            {cur.error && <p className="mt-3 text-[13px] text-warn" dir="auto">{cur.error}</p>}
            {list.length > 1 && (
              <div className="noscroll -mx-1 mt-7 flex gap-2.5 overflow-x-auto p-1.5">
                {list.map((s) => (
                  <button key={s.id} onClick={() => setSel(s.id)} aria-label={s.title} aria-pressed={s.id === cur.id}
                    className={`shrink-0 overflow-hidden rounded-[13px] transition-opacity ${s.id === cur.id ? "ring-2 ring-fg ring-offset-2 ring-offset-bg" : "opacity-55 hover:opacity-100"}`}>
                    <video src={`${file(s.id)}#t=0.1`} preload="metadata" muted playsInline className="h-[104px] w-[58px] bg-surface2 object-cover" />
                  </button>
                ))}
              </div>
            )}
          </div>
        </section>
      ) : (
        <section className="flex min-h-[40vh] flex-col justify-center">
          <h1 className="text-[32px] font-semibold tracking-[-0.02em] md:text-[46px]">{props.length ? t("No video waits for you") : t("Nothing waits for you")}</h1>
          <p className="mt-3 text-[15px] text-muted">{t("The next edits are being made from your Reels.")}</p>
        </section>
      )}

      {(props.length > 0 || links.length > 0) && (
        <section className="mt-12">
          <h2 className="mb-3 text-[17px] font-semibold">{t("Other decisions")}</h2>
          <div className="grid items-start gap-4 md:grid-cols-2">{props.map((p) => <ProposalCard key={p.id} p={p} onDone={box.reload} />)}</div>
          {links.length > 0 && <ul className="mt-4 space-y-2 text-[14px]">{links.map((l) => <li key={l.id} dir="auto"><a href={`#${l.to}`} className="underline underline-offset-4">{l.title}</a></li>)}</ul>}
        </section>
      )}

      {!data.autopilot && <p className="mt-8 rounded-[14px] bg-warn/12 px-4 py-3 text-[13.5px] text-warn">{t("Autopilot is off: approved edits wait.")}</p>}

      {!!data.daily_line.length && (
        <section className="mt-12">
          <h2 className="mb-3 text-[17px] font-semibold">{t("Approved for Instagram")}</h2>
          <ul className="grid gap-x-10 gap-y-3 md:grid-cols-2">
            {data.daily_line.map((s: any) => row(s, when(s.goes_up_at), <span className="flex shrink-0 items-center gap-1">
              <button disabled={busy} onClick={() => call(`daily/${s.id}/unapprove`, {})} className="h-10 rounded-full px-3 text-[13px] text-muted hover:text-fg">{t("Take back")}</button>
              <button disabled={busy} onClick={() => (arm === s.id ? reject(s.id, {}) : setArm(s.id))} className={`h-10 rounded-full px-3.5 text-[13px] font-semibold ${arm === s.id ? "bg-bad text-white" : "bg-bad/15 text-bad"}`}>{arm === s.id ? t("Sure?") : t("Reject")}</button></span>))}
          </ul>
        </section>
      )}

      <section className="mt-12 grid gap-10 md:grid-cols-2">
        <div>
          <h2 className="text-[17px] font-semibold">{t("In line for YouTube")}</h2>
          <p className="mb-3 text-[12.5px] text-muted">{data.auto ? t("These go up by themselves.") : t("Approve something and it shows here with its time.")}</p>
          <ul className="space-y-3">
            {data.line.map((s: any) => row(s, when(s.goes_up_at), s.status !== "ready" ? null : s.approved_at && !data.auto
              ? <button disabled={busy} onClick={() => call(`recuts/${s.id}/unapprove`, {})} title={t("Take back")} aria-label={t("Take back")} className={round}><X size={16} /></button>
              : <button disabled={busy} onClick={() => discard(s.id)} className={`shrink-0 text-[12.5px] ${arm === s.id ? "text-bad" : "text-muted hover:text-fg"}`}>{arm === s.id ? t("Press again to delete this edit") : t("Not this one")}</button>))}
          </ul>
        </div>
        <div>
          <h2 className="mb-3 text-[17px] font-semibold">{t("Published")}</h2>
          <ul className="space-y-3">
            {data.published.slice(0, 5).map((s: any) => row(s, `${s.target === "instagram" ? t("Instagram") : t("YouTube")} · ${when(s.published_at)}`,
              s.url && <a href={s.url} target="_blank" rel="noreferrer" aria-label={s.title} className={round}><ExternalLink size={15} /></a>))}
          </ul>
        </div>
      </section>

      <section className="mt-12 border-t border-line/60 pt-6">
        <div className="flex flex-wrap items-baseline justify-between gap-3 text-[13.5px]">
          <span>{t("Reels studied")} <b className="num"><bdi>{t("{n} of {a}").replace("{n}", data.analyzed).replace("{a}", data.total)}</bdi></b></span>
          <span className="text-muted">{t("Same footage found")} <b className="num text-fg">{data.same_footage}</b></span>
          <span className="text-muted">{t("Uploads in 24 hours")} <b className="num text-fg"><bdi>{t("{n} of {a}").replace("{n}", data.uploads_24h).replace("{a}", data.uploads_max)}</bdi></b></span>
        </div>
        <div className="mt-3 h-[6px] overflow-hidden rounded-full bg-surface2"><div className="heat h-full rounded-full transition-[width] duration-700" style={{ width: `${data.total ? (100 * data.analyzed) / data.total : 0}%` }} /></div>
      </section>
    </div>
  );
}
