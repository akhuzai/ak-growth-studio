import { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, ExternalLink, X } from "lucide-react";
import { post, useApi } from "../api";
import { Loading, ProgressBar } from "../components/ui";
import { useI18n } from "../i18n";

type L = [string, string];                                                 // Arabic, English
const BH = "Asia/Bahrain";
const pic = (p: any, n: number, small = false) => `/api/photos/${p.id}/${n}?r=${p.rev}${small ? "&small=true" : ""}`;
const utc = (iso: string) => new Date(/Z|[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`);
/** What a time field shows: Bahrain time, whatever the device is set to. */
const field = (iso: string) => utc(iso).toLocaleString("sv-SE", { timeZone: BH }).slice(0, 16).replace(" ", "T");

/** His own photographs, ready as posts. What is on the screen, in this order, is what goes up after Approve. */
export default function Photos() {
  const { lang } = useI18n();
  const s = (v: L) => v[lang === "ar" ? 0 : 1];
  const { data, loading, error, reload } = useApi<any>("/api/photos", [], 15000);
  const [sel, setSel] = useState<string | null>(null);
  const [order, setOrder] = useState<number[]>([]);
  const [at, setAt] = useState(0);
  const [cap, setCap] = useState("");
  const [time, setTime] = useState("");
  const [why, setWhy] = useState<string | null>(null);                      // null = the reject box is closed
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [said, setSaid] = useState<string | null>(null);
  const words = useRef<HTMLTextAreaElement>(null);
  const strip = useRef<HTMLDivElement>(null);
  const all: any[] = data?.posts || [];
  const waiting = all.filter((p) => p.status === "waiting");
  const line = all.filter((p) => p.status === "approved");
  const back = all.filter((p) => p.status === "rejected");
  const done = all.filter((p) => p.status === "published");
  const cur = waiting.find((p) => p.id === sel) || waiting[0];
  const key = cur ? `${cur.id}:${cur.rev}` : "";
  useEffect(() => {
    if (!cur) return;
    setOrder(cur.order); setCap(cur.caption); setTime(field(data.free)); setAt(0); setWhy(null); setErr(null);
    strip.current?.scrollTo({ left: 0 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  useEffect(() => { const e = words.current; if (e) { e.style.height = "auto"; e.style.height = `${e.scrollHeight + 2}px`; } }, [cap, key]);

  const when = (iso: string) => utc(iso).toLocaleString(lang === "ar" ? "ar-BH-u-nu-latn" : "en-GB", { timeZone: BH, weekday: "long", day: "numeric", month: "long", hour: "numeric", minute: "2-digit" });
  const call = async (p: any, path: string, body: any, ok: L) => {
    setBusy(true); setErr(null); setSaid(null);
    try { await post(`/api/photos/${p.id}/${path}`, body); setSaid(s(ok)); setSel(null); await reload(); window.dispatchEvent(new Event("akgs:refresh")); } catch (e: any) { setErr(e?.message || String(e)); } finally { setBusy(false); }
  };
  const show = (i: number) => { const b = strip.current; const c = b?.children[i] as HTMLElement | undefined; if (b && c) b.scrollTo({ left: c.offsetLeft - (b.clientWidth - c.clientWidth) / 2, behavior: "smooth" }); };
  const onScroll = () => {
    const b = strip.current; if (!b) return;
    const mid = b.scrollLeft + b.clientWidth / 2;
    let best = 0, d = Infinity;
    Array.from(b.children).forEach((c, i) => { const e = c as HTMLElement; const x = Math.abs(e.offsetLeft + e.clientWidth / 2 - mid); if (x < d) { d = x; best = i; } });
    setAt(best);
  };
  const move = (i: number, by: number) => { const o = [...order]; const [x] = o.splice(i, 1); o.splice(i + by, 0, x); setOrder(o); setTimeout(() => show(i + by), 30); };
  const drop = (i: number) => { const o = order.filter((_, k) => k !== i); setOrder(o); setAt(Math.min(i, o.length - 1)); };

  if (loading && !data) return <Loading />;
  if (!data) return <div className="p-8 text-center text-muted">{error}</div>;
  const tool = "flex h-11 w-11 items-center justify-center rounded-full bg-surface2 text-fg disabled:opacity-30";
  const small = (p: any, text: string, end?: any) => (
    <li key={p.id} className="flex items-center gap-3.5">
      <img src={pic(p, p.order[0], true)} alt="" loading="lazy" className="h-[70px] w-[56px] shrink-0 rounded-[10px] bg-surface2 object-cover" />
      <div className="min-w-0 flex-1"><div className="truncate font-medium"><bdi>{p.title}</bdi></div><div className="text-[13px] text-muted" dir="auto">{text}</div>
        {p.uploading && <ProgressBar pct={p.uploading.pct} step={p.uploading.step} />}{p.error && <div className="text-[13px] text-warn" dir="auto">{p.error}</div>}</div>
      {end}
    </li>
  );
  const later = time && time !== field(data.free);

  return (
    <div className="mx-auto w-full max-w-[1180px] px-4 pb-10 pt-1 md:px-7">
      {said && <p role="status" className="mb-4 rounded-[14px] bg-ok/12 px-4 py-3 text-[14px] text-ok">{said}</p>}
      {cur ? (
        <section className="grid items-start gap-6 md:grid-cols-[minmax(0,min(46vw,calc((100vh-210px)*4/5)))_minmax(0,1fr)] md:gap-12">
          <div className="min-w-0" dir="ltr">
            <div ref={strip} onScroll={onScroll} className="noscroll relative flex snap-x snap-mandatory gap-2 overflow-x-auto rounded-[22px]">
              {order.map((n, i) => (
                <img key={n} src={pic(cur, n)} alt={`${cur.title} ${i + 1}`} loading={i < 2 ? "eager" : "lazy"} style={{ aspectRatio: `${cur.sizes[n][0]} / ${cur.sizes[n][1]}` }}
                  className="w-full shrink-0 snap-center rounded-[22px] bg-surface2 object-cover" />
              ))}
            </div>
            <div className="mt-3 flex items-center justify-between gap-2">
              <div className="flex gap-2">
                <button className={tool} disabled={at === 0} onClick={() => move(at, -1)} title={s(["قدّم الصورة", "Move earlier"])} aria-label={s(["قدّم الصورة", "Move earlier"])}><ChevronLeft size={20} /></button>
                <button className={tool} disabled={at >= order.length - 1} onClick={() => move(at, 1)} title={s(["أخّر الصورة", "Move later"])} aria-label={s(["أخّر الصورة", "Move later"])}><ChevronRight size={20} /></button>
              </div>
              <span className="num text-[14px] text-muted">{at + 1} / {order.length}</span>
              <button disabled={order.length < 2} onClick={() => drop(at)} className="h-11 rounded-full bg-surface2 px-4 text-[14px] disabled:opacity-30" dir="auto">{s(["شيل هالصورة", "Remove this photo"])}</button>
            </div>
            <div className="noscroll mt-3 flex gap-2 overflow-x-auto p-1">
              {order.map((n, i) => (
                <button key={n} onClick={() => show(i)} aria-label={`${i + 1}`} aria-pressed={i === at} className={`shrink-0 overflow-hidden rounded-[11px] ${i === at ? "ring-2 ring-fg ring-offset-2 ring-offset-bg" : "opacity-60 hover:opacity-100"}`}>
                  <img src={pic(cur, n, true)} alt="" className="h-[70px] w-[56px] object-cover" />
                </button>
              ))}
            </div>
            {order.length < cur.order.length && <button onClick={() => { setOrder(cur.order); setAt(0); show(0); }} className="mt-2 h-10 px-1 text-[13.5px] text-muted underline underline-offset-4">{s(["رجّع كل الصور", "Bring all photos back"])}</button>}
          </div>
          <div className="min-w-0 md:pt-2">
            <h1 className="text-[24px] font-semibold tracking-[-0.02em] md:text-[34px]"><bdi>{cur.title}</bdi></h1>
            <p className="mt-1 text-[14px] text-muted">{s([`بوست صور للإنستغرام، ${order.length} صور`, `Instagram photo post, ${order.length} photos`])}{cur.place && <> · <bdi>{cur.place}</bdi></>}</p>
            <label className="mt-5 block text-[13.5px] text-muted">{s(["الكابشن", "Caption"])}
              <textarea ref={words} dir="auto" value={cap} onChange={(e) => setCap(e.target.value)} rows={6} className="mt-1.5 !rounded-[18px] !border-transparent !bg-surface !p-4 !text-[15px] leading-[1.7] text-fg" /></label>
            <label className="mt-4 block text-[13.5px] text-muted">{s(["ينزل", "Goes up"])}
              <input type="datetime-local" dir="ltr" value={time} onChange={(e) => setTime(e.target.value)} className="mt-1.5 !h-12 !rounded-[14px] !border-transparent !bg-surface !text-[15px] text-fg" /></label>
            <p className="mt-1.5 text-[13px] text-muted">{later ? s(["وقت اخترته إنت، بتوقيت البحرين.", "Your own time, in Bahrain."]) : s(["أول يوم ما ينزل فيه شي ثاني.", "The first day with nothing else going up."])}</p>
            {why === null ? (
              <div className="mt-6 flex w-full max-w-[430px] gap-3">
                <button disabled={busy || !order.length} onClick={() => call(cur, "approve", { caption: cap, order, at: later ? time : null }, ["تمت الموافقة. تلقاه تحت مع وقته.", "Approved. It is below with its time."])} className="approve h-[60px] flex-[2] rounded-[20px] text-[19px] font-bold disabled:opacity-60">{s(["وافق", "Approve"])}</button>
                <button disabled={busy} onClick={() => setWhy("")} className="h-[60px] flex-1 rounded-[20px] bg-bad/15 text-[17px] font-bold text-bad hover:bg-bad/25 disabled:opacity-60">{s(["ارفض", "Reject"])}</button>
              </div>
            ) : (
              <div className="mt-6 max-w-[430px]">
                <label className="block text-[13.5px] text-muted">{s(["شنو تبي أعدل؟ (اختياري)", "What should change? (optional)"])}
                  <textarea autoFocus dir="auto" value={why} onChange={(e) => setWhy(e.target.value)} rows={3} maxLength={500} className="mt-1.5 !rounded-[18px] !border-transparent !bg-surface !p-4 !text-[15px] text-fg" /></label>
                <div className="mt-3 flex gap-3">
                  <button disabled={busy} onClick={() => call(cur, "reject", { note: why || null }, ["انرفض وانحفظت ملاحظتك.", "Rejected, and your note is saved."])} className="h-12 flex-1 rounded-[16px] bg-bad/15 text-[15.5px] font-bold text-bad">{s(["ارفض البوست", "Reject the post"])}</button>
                  <button onClick={() => setWhy(null)} className="h-12 px-4 text-[15px] text-muted hover:text-fg">{s(["رجوع", "Back"])}</button>
                </div>
              </div>
            )}
            {err && <p role="alert" className="mt-3 text-[14px] text-bad" dir="auto">{err}</p>}
            {cur.error && <p className="mt-3 text-[14px] text-warn" dir="auto">{cur.error}</p>}
            {waiting.length > 1 && (
              <div className="mt-8"><h2 className="mb-2 text-[15px] font-semibold">{s([`${waiting.length} بوستات تنتظرك`, `${waiting.length} posts wait for you`])}</h2>
                <div className="noscroll flex gap-2.5 overflow-x-auto p-1">{waiting.map((p) => (
                  <button key={p.id} onClick={() => setSel(p.id)} aria-label={p.title} aria-pressed={p.id === cur.id} className={`shrink-0 overflow-hidden rounded-[13px] ${p.id === cur.id ? "ring-2 ring-fg ring-offset-2 ring-offset-bg" : "opacity-55 hover:opacity-100"}`}>
                    <img src={pic(p, p.order[0], true)} alt="" className="h-[100px] w-[80px] object-cover" /></button>))}</div></div>
            )}
          </div>
        </section>
      ) : (
        <section className="flex min-h-[34vh] flex-col justify-center">
          <h1 className="text-[32px] font-semibold tracking-[-0.02em] md:text-[46px]">{s(["ما في صور تنتظرك", "No photos wait for you"])}</h1>
          <p className="mt-3 text-[15px] text-muted">{s(["أي بوست صور جديد يطلع هني عشان توافق عليه.", "New photo posts show here for your approval."])}</p>
        </section>
      )}
      {!data.autopilot && <p className="mt-8 rounded-[14px] bg-warn/12 px-4 py-3 text-[14px] text-warn">{s(["الطيار الآلي مطفي، فالبوستات اللي وافقت عليها تنتظر.", "Autopilot is off: approved posts wait."])}</p>}
      <div className="mt-12 grid gap-10 md:grid-cols-2">
        {line.length > 0 && <section><h2 className="mb-3 text-[17px] font-semibold">{s(["وافقت عليها", "Approved"])}</h2><ul className="space-y-3">{line.map((p) => small(p, when(p.goes_up_at),
          !p.uploading && <button disabled={busy} onClick={() => call(p, "unapprove", {}, ["رجع لك وما بينزل.", "It is back with you and will not go up."])} className="h-11 shrink-0 rounded-full px-3 text-[14px] text-muted hover:text-fg">{s(["رجّعه", "Take back"])}</button>))}</ul></section>}
        {done.length > 0 && <section><h2 className="mb-3 text-[17px] font-semibold">{s(["نزلت", "Published"])}</h2><ul className="space-y-3">{done.slice(0, 12).map((p) => small(p, p.published_at ? when(p.published_at) : "",
          p.url && <a href={p.url} target="_blank" rel="noreferrer" aria-label={p.title} className="shrink-0 rounded-full p-3 text-muted hover:text-fg"><ExternalLink size={17} /></a>))}</ul></section>}
        {back.length > 0 && <section><h2 className="mb-3 text-[17px] font-semibold">{s(["رفضتها", "Rejected"])}</h2><ul className="space-y-3">{back.slice(0, 12).map((p) => small(p, p.note || s(["بدون ملاحظة", "No note"]), <X size={17} className="shrink-0 text-muted" />))}</ul></section>}
      </div>
      {data.problems.length > 0 && <ul className="mt-8 space-y-1 text-[13px] text-warn">{data.problems.map((x: string) => <li key={x} dir="auto">{x}</li>)}</ul>}
    </div>
  );
}
