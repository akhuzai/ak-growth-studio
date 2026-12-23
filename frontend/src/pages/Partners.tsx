import { useEffect, useRef, useState } from "react";
import { ExternalLink } from "lucide-react";
import { bh, fmt, post, useApi } from "../api";
import { Button, Copy, Drawer, ErrorBox, Field, Loading, Page, Table, Tabs } from "../components/ui";
import { useI18n } from "../i18n";

type L = [string, string];                                                 // Arabic, English
const TABS: { key: string; name: L; empty: L }[] = [
  { key: "waiting", name: ["تنتظر موافقتك", "Waiting for you"], empty: ["ما في رسايل تنتظرك.", "No letters are waiting."] },
  { key: "high", name: ["الأولوية", "High priority"], empty: ["ما في شركات بتقييم عالي للحين.", "No high scores yet."] },
  { key: "found", name: ["الفرص", "Found"], empty: ["ما في شركات للحين. اضغط دوّر الحين.", "None yet. Press Search now."] },
  { key: "contacted", name: ["تم التواصل", "Contacted"], empty: ["ما راسلت أحد للحين.", "Nobody contacted yet."] },
  { key: "talking", name: ["ردود وتفاوض", "Answers"], empty: ["ما في ردود للحين.", "No answers yet."] },
  { key: "accepted", name: ["اتفقنا", "Accepted"], empty: ["ما في اتفاق للحين.", "No agreements yet."] },
  { key: "shipping", name: ["في الشحن", "Shipping"], empty: ["ما في منتجات في الطريق.", "Nothing on its way."] },
  { key: "received", name: ["وصلت", "Received"], empty: ["ما وصل شي للحين.", "Nothing received yet."] },
  { key: "completed", name: ["خلصت", "Completed"], empty: ["ما خلص تعاون للحين.", "None completed yet."] },
  { key: "later", name: ["لوقت ثاني", "Later"], empty: ["ما حفظت شي لوقت ثاني.", "Nothing saved for later."] },
  { key: "partner", name: ["شركاؤك", "Your partners"], empty: ["ما في شركاء مسجلين.", "No partners recorded."] },
  { key: "unverified", name: ["ما تأكدت منها", "Not proven"], empty: ["كل المواقع اللي فحصتها تأكدت منها.", "Every website read so far was proven."] },
  { key: "out", name: ["مستبعدة", "Excluded"], empty: ["ما استبعدت أحد.", "Nobody excluded."] },
];
const NEXT: Record<string, { to: string; name: L; ask?: L }[]> = {
  contacted: [{ to: "talking", name: ["ردوا علي", "They answered"] }],
  talking: [{ to: "accepted", name: ["اتفقنا", "We agreed"], ask: ["شنو اتفقتوا؟ المنتج، الفيديوات، الموعد", "What was agreed? Product, videos, date"] }],
  accepted: [{ to: "shipping", name: ["انشحن", "Shipped"], ask: ["المنتج ورقم التتبع وموعد الوصول", "Product, tracking number, expected date"] }],
  shipping: [{ to: "received", name: ["وصل", "Arrived"] }],
  received: [{ to: "completed", name: ["خلصت الفيديو", "Video done"], ask: ["رابط الفيديو والنتيجة", "Video link and result"] }],
};
const HIDE = ["later", "rejected", "blacklisted"];

function Logo({ c }: { c: any }) {
  const [bad, setBad] = useState(false);
  return c.logo && !bad
    ? <img src={`/api/partners/${c.id}/picture/logo`} alt="" loading="lazy" onError={() => setBad(true)} className="h-11 w-11 shrink-0 rounded-[10px] bg-white object-contain p-1" />
    : <span aria-hidden className="flex h-11 w-11 shrink-0 items-center justify-center rounded-[10px] bg-surface2 text-[17px] font-semibold text-muted">{c.name[0]}</span>;
}

const Out = ({ to, children }: { to?: string | null; children: any }) => to && to.startsWith("https://")
  ? <a href={to} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 underline decoration-line underline-offset-4 hover:decoration-fg"><bdi>{children}</bdi><ExternalLink size={12} className="shrink-0 text-muted" /></a>
  : <bdi>{children}</bdi>;

/** The letter exactly as it will leave. What he approves is what is on the screen. */
function LetterBox({ x, form, ig, mail, onDone, onChat }: { x: any; form?: string | null; ig?: any; mail: any; onDone: () => void; onChat: (r: any) => void }) {
  const { lang } = useI18n();
  const s = (v: L) => v[lang === "ar" ? 0 : 1];
  const [subject, setSubject] = useState(x.subject);
  const [body, setBody] = useState(x.body);
  const [to, setTo] = useState(x.address || "");
  const [edit, setEdit] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [info, setInfo] = useState<any>(x.info || {});
  const [tongue, setTongue] = useState<string | null>(x.info?.lang || null);
  const swap = (l: string) => { const v = info[l]; if (!v || l === tongue) return; setInfo({ ...info, [tongue!]: { subject, body } }); setTongue(l); setSubject(v.subject); setBody(v.body); setEdit(false); };
  useEffect(() => { setSubject(x.subject); setBody(x.body); setTo(x.address || ""); setInfo(x.info || {}); setTongue(x.info?.lang || null); setEdit(false); }, [x.id]);
  const go = async (path: string, extra: any = {}) => {
    setErr(null);
    try { const r = await post(`/api/partners/letters/${x.id}/${path}`, { subject, body, address: to || null, lang: tongue, ...extra }); if (r?.info) setInfo(r.info); if (path === "save") setEdit(false); onDone(); } catch (e: any) { setErr(e.message); }
  };
  const [busy, setBusy] = useState(false);
  const chat = async () => {
    const here = ["127.0.0.1", "localhost"].includes(location.hostname), url = `https://ig.me/m/${encodeURIComponent(ig.name)}`;
    setErr(null); setBusy(true);
    let tab: Window | null = null;
    if (!here) { copyNow(body); tab = window.open("", "_blank"); }            // a phone allows both only during the press itself
    try {
      const r = await post(`/api/partners/letters/${x.id}/chat`, { subject, body, address: to || null, lang: tongue });
      if (here && !r.copied) copyNow(body);
      if (tab) tab.location.href = url; else if (!r.opened) window.open(url, "_blank");
      onChat(r);
    } catch (e: any) { tab?.close(); setErr(e.message); } finally { setBusy(false); }
  };
  const canMail = mail?.connected && !!to;
  const kind: Record<string, L> = { first: ["أول رسالة", "First letter"], followup: ["متابعة", "Follow-up"], answer: ["رد مقترح", "Suggested answer"] };
  return (
    <section className="space-y-3 rounded-[14px] border border-line bg-surface p-4">
      <div className="flex items-baseline justify-between gap-3"><h4 className="text-[15px] font-semibold">{s(kind[x.kind] || kind.first)}</h4>
        {!edit && <button onClick={() => setEdit(true)} className="min-h-[32px] px-2 text-[13px] text-muted underline underline-offset-4 hover:text-fg">{s(["عدّل", "Edit"])}</button>}</div>
      {info.ar && info.en && <div className="space-y-1"><Tabs value={tongue || "en"} onChange={swap} tabs={[{ key: "ar", label: "عربي" }, { key: "en", label: "English" }]} /><p className="text-[12.5px] text-muted">{s(["بتنرسل النسخة اللي تشوفها جدامك بس.", "Only the version you see is sent."])}</p></div>}
      {edit ? (
        <div className="space-y-2" dir={tongue === "ar" ? "rtl" : "ltr"}>
          <input value={to} onChange={(e) => setTo(e.target.value)} placeholder="partnerships@company.com" aria-label={s(["إيميل الشركة", "Company email"])} />
          <input value={subject} onChange={(e) => setSubject(e.target.value)} aria-label={s(["العنوان", "Subject"])} />
          <textarea rows={16} value={body} onChange={(e) => setBody(e.target.value)} aria-label={s(["الرسالة", "Letter"])} />
          <Button small onClick={() => go("save")}>{s(["احفظ التعديل", "Save changes"])}</Button>
        </div>
      ) : (
        <div dir={tongue === "ar" ? "rtl" : "ltr"} className="space-y-2 text-start text-[14px] leading-relaxed">
          <div className="text-[13px] text-muted">{to ? <bdi dir="ltr">{`To: ${to}`}</bdi> : s(["ما في إيميل. ترسلها من موقعهم أو من حسابك في إنستغرام", "No email address. Send it from their website or from your own Instagram"])}</div>
          <div className="font-semibold">{subject}</div>
          <div className="whitespace-pre-wrap break-words">{body}</div>
        </div>
      )}
      {info.error && <p className="text-[13px] text-bad">{info.error}</p>}
      {[...(info.stop || [])].map((w: string) => <p key={w} className="text-[13px] text-bad">{w}</p>)}
      {[...(info.warn || [])].map((w: string) => <p key={w} className="text-[13px] text-warn">{s(["انتبه: ", "Check: "])}{w}</p>)}
      <ErrorBox error={err} />
      {!canMail && <p className="text-[13px] text-muted">{mail?.connected ? s(["ما لهم إيميل، فالبرنامج ما يقدر يرسلها. اضغط الزر: ينسخ الرسالة ويفتح محادثتهم ويسجلها. عليك بس تلصق وترسل.", "They have no email address, so the app cannot send it. The button copies the letter, opens their chat and records it; you only paste and send."]) : s(["إيميلك مو مربوط، فالبرنامج ما يرسل شي للحين. اضغط الزر: ينسخ الرسالة ويفتح محادثتهم ويسجلها. عليك بس تلصق وترسل. وإذا ربطت إيميلك تحت، اللي عندهم إيميل تنرسل لهم بضغطة.", "Your mailbox is not connected, so the app sends nothing yet. The button copies the letter, opens their chat and records it; you only paste and send. With your mailbox connected below, companies with an address get it in one press."])}</p>}
      <div className="sticky bottom-0 -mx-4 flex flex-wrap items-center gap-2 border-t border-line bg-surface px-4 py-3">
        {canMail ? <Button kind="primary" disabled={edit} onClick={() => go("approve", { how: "mail" })}>{s(["وافق وارسل", "Approve and send"])}</Button>
          : <>{ig?.name && <Button kind="primary" disabled={busy || edit || !!(info.stop || []).length} onClick={chat}>{s(["موافق، افتح محادثتهم", "Approve and open their chat"])}</Button>}<Copy text={body} />{form && <Out to={form}>{s(["نموذج موقعهم", "Their form"])}</Out>}{ig?.url && <Out to={ig.url}>{`@${ig.name}`}</Out>}<Button disabled={edit} onClick={() => go("approve", { how: "hand" })}>{s(["سجّل إني أرسلتها بنفسي", "Mark as sent by me"])}</Button></>}
        <Button kind="ghost" onClick={() => go("drop")}>{s(["امسح الرسالة", "Discard letter"])}</Button>
      </div>
    </section>
  );
}

/** Copies during the press itself. On his Mac the service copies (the app window refuses it), and this is the fallback. */
function copyNow(text: string) {
  const a = document.createElement("textarea"); a.value = text; document.body.appendChild(a); a.select(); document.execCommand("copy"); a.remove();
  navigator.clipboard?.writeText(text).catch(() => {});
}

function Company({ id, mail, onChange, onChat }: { id: number; mail: any; onChange: () => void; onChat: (letter: any, name: string) => void }) {
  const { lang } = useI18n();
  const s = (v: L) => v[lang === "ar" ? 0 : 1];
  const { data: c, error, reload } = useApi<any>(`/api/partners/${id}`, [id], 15000);
  const [ask, setAsk] = useState<{ to: string; q: L } | null>(null);
  const [note, setNote] = useState("");
  const [paste, setPaste] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const wrote = useRef(false);
  useEffect(() => {                                                         // the letter is ready when he opens a company; it still waits for his press
    if (!c || wrote.current) return;
    wrote.current = true;
    if (["found", "later"].includes(c.stage) && c.instagram && !c.letters.length && !c.mails_before) post(`/api/partners/${id}/write`).then(() => { reload(); onChange(); }).catch(() => {});
  }, [c]);
  if (!c) return error ? <ErrorBox error={error} /> : <Loading />;
  const d = c.data || {}, ship = d.shipping || {};
  const act = async (path: string, body: any = {}) => { setErr(null); try { const r = await post(`/api/partners/${id}/${path}`, body); setAsk(null); setNote(""); setPaste(null); await reload(); onChange(); return r; } catch (e: any) { setErr(e.message); } };
  const drafts = c.letters.filter((x: any) => x.status === "draft"), rest = c.letters.filter((x: any) => x.status !== "draft").reverse();
  const stat: Record<string, L> = { sent: ["انرسلت", "Sent"], approved: ["في الطريق", "Sending"], sending: ["في الطريق", "Sending"], unsure: ["مو أكيد انرسلت", "Not sure it was sent"], in: ["ردهم", "Their answer"] };
  return (
    <div className="space-y-6 text-[14px]">
      <div className="flex items-start gap-3"><Logo c={c} />
        <div className="min-w-0 flex-1"><div className="flex flex-wrap gap-x-4 gap-y-1"><Out to={d.website}>{c.domain || "—"}</Out>{Object.entries(d.social || {}).map(([k, v]: any) => <Out key={k} to={v.url}>{k}</Out>)}</div>
          {d.about && <p className="mt-1 text-[13px] text-muted" dir="auto">{d.about}</p>}</div>
        <div className="text-center"><div className="text-[26px] font-semibold leading-none tabular-nums">{fmt(c.score)}</div><div className="text-[11.5px] text-muted">{s(["من 100", "of 100"])}</div></div>
      </div>
      {c.mails_before > 0 && <p className="text-warn">{s([`في إيميلك ${c.mails_before} رسالة قديمة معاهم. شوفها قبل ما تراسلهم.`, `Your mailbox already has ${c.mails_before} messages with them. Look at those first.`])}</p>}
      {c.account === "by name" && <p className="text-warn">{s(["هالحساب لقيته بالاسم بس، وما في موقع رسمي يأكده. افتحه وتأكد قبل ما توافق.", "This account was found by name only and no official website confirms it. Open it and check before you approve."])}</p>}
      {c.note && <p dir="auto" className="text-muted">{c.note}</p>}
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2">
        <dt className="text-muted">{s(["البلد", "Country"])}</dt><dd>{c.country || s(["غير معروف", "Unknown"])}</dd>
        <dt className="text-muted">{s(["المنتج المناسب", "Recommended product"])}</dt><dd dir="auto">{c.product ? <Out to={c.product.url}>{c.product.title}</Out> : s(["ما لقيت منتج يناسب شغلك في موقعهم", "Nothing on their site suits your work"])}</dd>
        <dt className="text-muted">{s(["فكرة الفيديو", "Video idea"])}</dt><dd>{c.idea}</dd>
        <dt className="text-muted">{s(["التكاليف", "Costs"])}</dt><dd>{s(["عليك: صفر. كل شي عليهم والمنتج يكون لك، ونثبتها معاهم قبل أي اتفاق.", "You: nothing. Everything is on them, the product is yours to keep, and that is settled before any agreement."])} {c.price && <span className="text-muted">{s([`سعر المنتج في موقعهم ${c.price} (بعملة موقعهم).`, `Price on their site: ${c.price} (their currency).`])}</span>}</dd>
        <dt className="text-muted">{s(["حقوق الاستخدام", "Usage rights"])}</dt><dd>{c.asks?.rights || c.asks?.exclusive ? <span className="text-warn">{[c.asks.rights, c.asks.exclusive].filter(Boolean).join("، ")}</span> : s(["يعيدون نشر البوست مع ذكر حسابك. الإعلانات المدفوعة والملفات الأصلية والحصرية ما تنعطى إلا بموافقتك.", "They may repost with credit. Paid ads, original files and exclusivity only if you agree."])}</dd>
      </dl>
      {drafts.map((x: any) => <LetterBox key={x.id} x={x} form={d.form} ig={d.social?.instagram} mail={mail} onDone={() => { reload(); onChange(); }} onChat={(r) => onChat(r, c.name)} />)}
      <ErrorBox error={err} />
      <div className="flex flex-wrap gap-2">
        {c.stage === "unverified" && <p className="w-full text-muted">{s(["إذا تعرف موقعهم الصح، أو حسابهم، اكتبه تحت في \"ضيف شركة\" بنفس الاسم.", "If you know their real website or account, enter it under Add a company with the same name."])}</p>}
        {["found", "later"].includes(c.stage) && !c.letters.length && <Button kind="primary" onClick={() => act("write")}>{s(["اكتب لهم رسالة", "Write a letter"])}</Button>}
        {["found", "later", "unverified"].includes(c.stage) && <><Button onClick={() => setAsk({ to: "contacted", q: ["متى راسلتهم وشنو قالوا؟ (اختياري)", "When, and what did they say? (optional)"] })}>{s(["راسلتهم من قبل", "Already contacted"])}</Button>
          <Button onClick={() => act("stage", { stage: "partner" })}>{s(["شريك حالي", "Existing partner"])}</Button></>}
        {(NEXT[c.stage] || []).map((n) => <Button key={n.to} onClick={() => (n.ask ? setAsk({ to: n.to, q: n.ask }) : act("stage", { stage: n.to }))}>{s(n.name)}</Button>)}
        {["contacted", "talking"].includes(c.stage) && <Button onClick={() => setPaste("")}>{s(["الصق ردهم", "Paste their answer"])}</Button>}
        {!HIDE.includes(c.stage) && !["partner", "unverified"].includes(c.stage) && <><Button onClick={() => act("stage", { stage: "later" })}>{s(["لوقت ثاني", "Save for later"])}</Button><Button onClick={() => setAsk({ to: "rejected", q: ["ليش؟ (اختياري)", "Why? (optional)"] })}>{s(["ارفض", "Reject"])}</Button>
          <Button kind="danger" onClick={() => setAsk({ to: "blacklisted", q: ["ليش؟ (اختياري). ما بترجع تطلع لك", "Why? (optional). It will not come back"] })}>{s(["بلاك لست", "Blacklist"])}</Button></>}
        {HIDE.includes(c.stage) && <Button onClick={() => act("stage", { stage: "found" })}>{s(["رجّعها للفرص", "Bring back"])}</Button>}
      </div>
      {ask && <div className="space-y-2"><Field label={s(ask.q)}><textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} /></Field><div className="flex gap-2"><Button kind="primary" small onClick={() => act("stage", { stage: ask.to, note: note || null })}>{s(["تأكيد", "Confirm"])}</Button><Button small kind="ghost" onClick={() => setAsk(null)}>{s(["رجوع", "Back"])}</Button></div></div>}
      {paste !== null && <div className="space-y-2"><Field label={s(["ردهم مثل ما وصلك", "Their answer as you got it"])}><textarea dir="auto" rows={5} value={paste} onChange={(e) => setPaste(e.target.value)} /></Field><div className="flex gap-2"><Button kind="primary" small onClick={() => act("answer", { text: paste })}>{s(["حلله وجهز الرد", "Read it and prepare an answer"])}</Button><Button small kind="ghost" onClick={() => setPaste(null)}>{s(["رجوع", "Back"])}</Button></div></div>}

      {!!rest.length && <section className="space-y-3"><h4 className="text-[15px] font-semibold">{s(["المراسلات", "Letters"])}</h4>{rest.map((x: any) => (
        <details key={x.id} open={x.kind === "in"} className="rounded-[12px] border border-line px-3 py-2">
          <summary className="cursor-pointer text-[13.5px]"><b>{s(x.status === "sent" && x.info?.opened ? ["وافقت وانفتحت محادثتهم", "Approved, their chat was opened"] : x.status === "sent" && x.how === "hand" ? ["سجلت إنك أرسلتها بنفسك", "You marked it as sent"] : stat[x.status] || [x.status, x.status])}</b> <bdi>{x.subject}</bdi> <span className="text-muted">{bh(x.at)}</span></summary>
          {x.info?.summary && <p className="mt-2">{x.info.summary}</p>}
          {(x.info?.found || []).map((f: any) => <p key={f.key} className={`mt-1 ${(x.info.against_his_terms || []).includes(f.key) ? "text-warn" : "text-muted"}`}>{f.ar}{" "}<bdi className="text-[12.5px]">“{f.quote}”</bdi></p>)}
          <div dir="auto" className="mt-2 whitespace-pre-wrap break-words text-[13.5px]">{x.body}</div>
          {x.status === "sent" && x.how === "hand" && !c.answers && <div className="mt-2 flex flex-wrap items-center gap-3"><span className="text-[13px] text-muted">{s(["البرنامج ما أرسل هالرسالة.", "The app did not send this letter."])}</span><Button small onClick={async () => { await post(`/api/partners/letters/${x.id}/settle`, { sent: false }); reload(); onChange(); }}>{s(["ما أرسلتها، رجّعها", "I did not send it, bring it back"])}</Button></div>}
          {x.status === "unsure" && <div className="mt-2 space-y-2"><p className="text-warn">{x.info?.error} {s(["شوف مجلد Sent في إيميلك:", "Look in your Sent folder:"])}</p><div className="flex gap-2"><Button small onClick={async () => { await post(`/api/partners/letters/${x.id}/settle`, { sent: true }); reload(); onChange(); }}>{s(["انرسلت", "It was sent"])}</Button><Button small onClick={async () => { await post(`/api/partners/letters/${x.id}/settle`, { sent: false }); reload(); onChange(); }}>{s(["ما انرسلت", "It was not"])}</Button></div></div>}
        </details>))}</section>}

      <section className="space-y-2"><h4 className="text-[15px] font-semibold">{s(["ليش هالتقييم", "Why this score"])}</h4>
        <ul className="space-y-1">{(c.reasons || []).map((r: any, i: number) => <li key={i} className="flex gap-3"><span className="w-9 shrink-0 text-end tabular-nums text-muted" dir="ltr">{r.points > 0 ? `+${r.points}` : r.points}</span><span dir="auto">{r.text}</span></li>)}</ul></section>
      <section className="space-y-2"><h4 className="text-[15px] font-semibold">{s(["اللي لقيته في موقعهم", "Found on their website"])}</h4>
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2">
          <dt className="text-muted">{s(["الإيميل", "Email"])}</dt><dd>{(d.emails || []).length ? d.emails.map((e: any) => <div key={e.address}><Out to={e.page}>{e.address}</Out></div>) : s(["غير موجود", "None found"])}</dd>
          <dt className="text-muted">{s(["الشحن للبحرين", "Ships to Bahrain"])}</dt><dd>{ship.bahrain === true ? s(["نعم", "Yes"]) : ship.bahrain === false ? s(["لا", "No"]) : ship.worldwide ? s(["شحن عالمي، البحرين مو مذكورة", "Worldwide, Bahrain not named"]) : s(["غير معروف", "Unknown"])} {ship.page && <Out to={ship.page}>{s(["المصدر", "source"])}</Out>}</dd>
          <dt className="text-muted">{s(["صناع المحتوى", "Creators"])}</dt><dd>{d.creators ? <><bdi>{d.creators.quote}</bdi> <Out to={d.creators.page}>{s(["المصدر", "source"])}</Out></> : s(["ما لقيت دليل", "No evidence found"])}</dd>
          <dt className="text-muted">{s(["منتجات قادمة", "Upcoming"])}</dt><dd dir="auto">{(d.upcoming || []).join(", ") || s(["ما أعلنوا شي في موقعهم", "Nothing announced on the site"])}</dd>
          <dt className="text-muted">{s(["مصدر الشركة", "Found through"])}</dt><dd dir="auto">{c.source}</dd>
        </dl></section>
      {!!(d.products || []).length && <section className="space-y-2"><h4 className="text-[15px] font-semibold">{s(["منتجاتهم، الأنسب لك أول", "Products, best fit first"])}</h4>
        <ul className="divide-y divide-line">{d.products.map((p: any, i: number) => <li key={p.url + p.title} className="flex items-center gap-3 py-2">{p.image?.startsWith("https://") && <img src={`/api/partners/${id}/picture/${p.n ?? i}`} alt="" loading="lazy" onError={(e) => { e.currentTarget.style.display = "none"; }} className="h-12 w-12 shrink-0 rounded-[8px] bg-white object-contain" />}<div className="min-w-0"><Out to={p.url}>{p.title}</Out><div className="text-[12.5px] text-muted">{p.date ? s([`انضاف لموقعهم ${p.date}`, `Added to their site ${p.date}`]) : s(["التاريخ غير معروف", "Date unknown"])}</div></div></li>)}</ul></section>}
      <section className="space-y-2"><h4 className="text-[15px] font-semibold">{s(["السجل", "History"])}</h4>
        <ul className="space-y-1 text-[13px]">{c.events.map((e: any, i: number) => <li key={i} className="flex gap-3"><span className="shrink-0 text-muted">{bh(e.at)}</span><span dir="auto" className="min-w-0 break-words">{e.text}</span></li>)}</ul></section>
      <Button small kind="ghost" onClick={() => act("look")}>{s(["اقرا موقعهم من جديد", "Read their website again"])}</Button>
    </div>
  );
}

function Mailbox({ mail, reload }: { mail: any; reload: () => void }) {
  const { lang } = useI18n();
  const s = (v: L) => v[lang === "ar" ? 0 : 1];
  const [a, setA] = useState(""); const [p, setP] = useState(""); const [err, setErr] = useState<string | null>(null);
  if (mail.connected) return (
    <section className="space-y-2"><h3 className="text-[16px] font-semibold">{s(["إيميلك", "Your mailbox"])}</h3>
      <p className="text-[14px]"><bdi>{mail.address}</bdi> {s(["مربوط. أقرا ردود الشركات اللي راسلتها بس.", "is connected. Only answers from companies you wrote to are read."])} {mail.checked_at && <span className="text-muted">{s(["آخر فحص", "Last check"])} {bh(mail.checked_at)}</span>}</p>
      {mail.error && <p className="text-[13px] text-bad">{mail.error}</p>}
      <div className="flex gap-2"><Button small onClick={async () => { await post("/api/partners/mail/check"); reload(); }}>{s(["شوف الردود الحين", "Check answers now"])}</Button><Button small kind="ghost" onClick={async () => { await post("/api/partners/mail/disconnect"); reload(); }}>{s(["افصله", "Disconnect"])}</Button></div></section>);
  return (
    <section className="space-y-3"><h3 className="text-[16px] font-semibold">{s(["اربط إيميلك", "Connect your mailbox"])}</h3>
      <p className="max-w-[60ch] text-[14px] text-muted">{s(["عشان أرسل الرسايل اللي توافق عليها وأشوف ردودهم. تحتاج App Password من Google أو Apple، مو الباسورد العادي. ينحفظ في كمبيوترك بس.", "Used to send the letters you approve and to see the answers. It needs an app password from Google or Apple, not your normal password. It is stored on your computer only."])}</p>
      <form className="grid max-w-[460px] gap-2" onSubmit={async (e) => { e.preventDefault(); setErr(null); try { await post("/api/partners/mail/connect", { address: a, password: p }); setP(""); reload(); } catch (x: any) { setP(""); setErr(x.message); } }}>
        <Field label={s(["الإيميل", "Email"])}><input dir="ltr" type="email" autoComplete="email" value={a} onChange={(e) => setA(e.target.value)} /></Field>
        <Field label="App Password"><input dir="ltr" type="password" autoComplete="off" value={p} onChange={(e) => setP(e.target.value)} /></Field>
        <ErrorBox error={err} />
        <div className="flex flex-wrap items-center gap-4"><Button type="submit" kind="primary" disabled={!a || !p}>{s(["اربط", "Connect"])}</Button><Out to="https://myaccount.google.com/apppasswords">Google App Password</Out></div>
      </form></section>);
}

function Phone({ phone, reload }: { phone?: string | null; reload: () => void }) {
  const { lang } = useI18n();
  const s = (v: L) => v[lang === "ar" ? 0 : 1];
  const [v, setV] = useState(phone || "");
  useEffect(() => { setV(phone || ""); }, [phone]);
  return <div className="flex max-w-[460px] items-end gap-2"><div className="flex-1"><Field label={s(["رقمك تحت الرسايل (اتركه فاضي إذا ما تبيه)", "Your number under the letters (leave empty for none)"])}><input dir="ltr" type="tel" value={v} onChange={(e) => setV(e.target.value)} /></Field></div>
    <Button disabled={v === (phone || "")} onClick={async () => { await post("/api/partners/phone", { phone: v }); reload(); }}>{s(["احفظ", "Save"])}</Button></div>;
}

function Add({ cats, onAdded }: { cats: Record<string, string>; onAdded: (id: number) => void }) {
  const { lang } = useI18n();
  const s = (v: L) => v[lang === "ar" ? 0 : 1];
  const [f, setF] = useState({ name: "", website: "", instagram: "", category: "mount" }); const [err, setErr] = useState<string | null>(null);
  return (
    <form className="grid max-w-[460px] gap-2" onSubmit={async (e) => { e.preventDefault(); setErr(null); try { const r = await post("/api/partners", f); setF({ ...f, name: "", website: "", instagram: "" }); if (r.note) setErr(r.note); onAdded(r.id); } catch (x: any) { setErr(x.message); } }}>
      <h3 className="text-[16px] font-semibold">{s(["ضيف شركة", "Add a company"])}</h3>
      <Field label={s(["الاسم", "Name"])}><input dir="auto" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
      <Field label={s(["الموقع", "Website"])}><input dir="ltr" value={f.website} placeholder="company.com" onChange={(e) => setF({ ...f, website: e.target.value })} /></Field>
      <Field label={s(["أو حسابهم في إنستغرام", "Or their Instagram account"])}><input dir="ltr" value={f.instagram} placeholder="@company" onChange={(e) => setF({ ...f, instagram: e.target.value })} /></Field>
      <Field label={s(["النوع", "Kind"])}><select value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>{Object.entries(cats).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
      <ErrorBox error={err} /><div><Button type="submit" disabled={f.name.length < 2 || (f.website.length < 4 && f.instagram.length < 2)}>{s(["ضيفها وافحصها", "Add and check"])}</Button></div>
    </form>);
}

export default function Partners() {
  const { lang } = useI18n();
  const s = (v: L) => v[lang === "ar" ? 0 : 1];
  const { data, error, reload } = useApi<any>("/api/partners", [], 15000);
  const [tab, setTab] = useState<string | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [wide, setWide] = useState(false);
  const top = useRef<HTMLSpanElement>(null);
  useEffect(() => { top.current?.scrollIntoView(); }, [open]);
  const [last, setLast] = useState<{ id: number; name: string } | null>(null);
  if (!data) return <Page title={s(["الشراكات", "Partnerships"])}>{error ? <ErrorBox error={error} /> : <Loading />}</Page>;
  const FIRST = ["found", "later"];                                         // without an Instagram account he cannot write to them: not offered
  const all: any[] = data.companies.filter((c: any) => c.instagram || !(FIRST.includes(c.stage) || c.waiting)), hidden = data.companies.length - all.length;
  const of = (k: string) => k === "waiting" ? all.filter((c) => c.waiting) : k === "high" ? all.filter((c) => c.stage === "found" && c.score >= data.high) : k === "out" ? all.filter((c) => ["rejected", "blacklisted"].includes(c.stage)) : all.filter((c) => c.stage === k);
  const cur = tab || (of("waiting").length ? "waiting" : "found"), rows = of(cur), T = TABS.find((x) => x.key === cur)!;
  const undo = async () => { if (!last) return; await post(`/api/partners/letters/${last.id}/settle`, { sent: false }); setLast(null); reload(); };
  const chatted = (r: any, name: string) => { setLast({ id: r.id, name }); const i = rows.findIndex((c) => c.id === open), n = [...rows.slice(i + 1), ...rows.slice(0, Math.max(0, i)), ...all].find((c) => c.id !== open && (c.waiting || c.stage === "found")); setOpen(n ? n.id : null); reload(); };
  const chosen = all.find((c) => c.id === open);
  const note = last && <div role="status" className="mb-4 flex flex-wrap items-center gap-3 rounded-[12px] border border-line bg-surface2 px-3 py-2 text-[13.5px]">
    <span className="min-w-0 flex-1"><b><bdi>{last.name}</bdi></b>: {s(["انتسخت الرسالة وانفتحت محادثتهم. الصق (⌘V) واضغط Enter. سجلتها لك وجهزت اللي بعدها.", "The letter is copied and their chat is open. Paste (⌘V) and press Enter. It is recorded, and the next one is ready."])}</span>
    <Button small kind="ghost" onClick={undo}>{s(["ما أرسلتها، رجّعها", "I did not send it"])}</Button></div>;
  return (
    <Page title={s(["الشراكات", "Partnerships"])} subtitle={s(["أدور شركات تفيدك، أتأكد من مواقعها، وأجهز رسالة لكل وحدة. ما تنرسل رسالة إلا بموافقتك عليها.", "Finds companies you can use, checks their websites and prepares a letter for each. No letter leaves without your approval."])}
      actions={<Button disabled={data.searching} onClick={async () => { await post("/api/partners/scan"); reload(); }}>{data.searching ? s(["قاعد أدور", "Searching"]) : s(["دوّر الحين", "Search now"])}</Button>}>
      <ErrorBox error={error} />
      {open === null && note}
      <Tabs value={cur} onChange={setTab} tabs={TABS.map((x) => ({ key: x.key, label: <>{s(x.name)} <span className="tabular-nums text-muted">{of(x.key).length || ""}</span></> }))} />
      {!!rows.length && <div className="hidden justify-end md:flex"><Button small kind="ghost" onClick={() => setWide(!wide)}>{wide ? s(["قائمة", "List"]) : s(["جدول كامل", "Full table"])}</Button></div>}
      {wide && rows.length ? <Table rows={rows} cols={[
        { key: "name", label: s(["الشركة", "Company"]), render: (c) => <button className="text-start font-semibold underline decoration-line underline-offset-4" onClick={() => setOpen(c.id)}><bdi>{c.name}</bdi></button> },
        { key: "website", label: s(["الموقع", "Website"]), render: (c) => <Out to={c.website}>{c.domain || "—"}</Out> },
        { key: "instagram", label: "Instagram", render: (c) => c.instagram ? <Out to={c.instagram.url}>{`@${c.instagram.name}`}</Out> : "—" },
        { key: "country", label: s(["البلد", "Country"]) }, { key: "category", label: s(["النوع", "Kind"]) },
        { key: "latest", label: s(["أحدث المنتجات", "Latest products"]), className: "min-w-[180px]", render: (c) => <bdi className="text-[12.5px]">{c.latest.map((x: string) => x.slice(0, 50)).join("، ") || "—"}</bdi> },
        { key: "product", label: s(["المناسب لك", "Recommended"]), className: "min-w-[150px]", render: (c) => <bdi>{c.product?.title || "—"}</bdi> },
        { key: "idea", label: s(["الفكرة", "Idea"]), className: "min-w-[180px]" }, { key: "score", label: s(["الأولوية", "Priority"]), render: (c) => fmt(c.score) },
        { key: "waiting", label: s(["الرسالة", "Letter"]), render: (c) => c.waiting ? <button className="underline underline-offset-4" onClick={() => setOpen(c.id)}>{s(["عربي وإنجليزي", "Arabic and English"])}</button> : "—" },
        { key: "price", label: s(["التكاليف", "Costs"]), render: (c) => s([`عليك 0${c.price ? `، سعره ${c.price}` : ""}`, `You 0${c.price ? `, price ${c.price}` : ""}`]) },
        { key: "asks", label: s(["الحقوق والشروط", "Rights and terms"]), className: "min-w-[140px]", render: (c) => Object.values(c.asks || {}).join("، ") || s(["نشر مع ذكر حسابك", "Repost with credit"]) },
        { key: "last_contact", label: s(["آخر تواصل", "Last contact"]), render: (c) => c.last_contact ? bh(c.last_contact) : "—" }, { key: "answers", label: s(["الردود", "Replies"]) },
        { key: "stage", label: s(["الحالة", "Status"]), render: (c) => s(TABS.find((x) => x.key === c.stage)?.name || ["مستبعدة", "Excluded"]) }]} /> : !rows.length ? <p className="py-8 text-[14px] text-muted">{s(T.empty)}</p> : (
        <ul className="divide-y divide-line">{rows.map((c) => (
          <li key={c.id}><button onClick={() => setOpen(c.id)} className="flex w-full items-center gap-3 rounded-[10px] px-1 py-3 text-start hover:bg-surface2/50">
            <Logo c={c} />
            <span className="min-w-0 flex-1"><span className="flex flex-wrap items-baseline gap-x-2"><b className="text-[15px]"><bdi>{c.name}</bdi></b><span className="text-[12.5px] text-muted">{[c.category, c.country].filter(Boolean).join("، ")}</span></span>
              <span className="block truncate text-[13px] text-muted" dir="auto">{c.note || (c.product ? c.product.title : c.source)}</span></span>
            {c.score > 0 && <span className="text-[17px] font-semibold tabular-nums">{fmt(c.score)}</span>}
          </button></li>))}</ul>)}
      {hidden > 0 && <p className="text-[12.5px] text-muted">{s([`مخفي ${hidden} شركة ما لقيت لها حساب إنستغرام. تطلع لك إذا لقيته.`, `${hidden} companies without a known Instagram account are hidden. They appear once it is found.`])}</p>}
      {data.last && <p className="text-[12.5px] text-muted">{s([`آخر بحث ${bh(data.last.at)}: قريت ${data.last.examined} موقع، وتأكدت من ${data.last.proven}. باقي ${data.queued} شركة أفحصها.`, `Last search ${bh(data.last.at)}: ${data.last.examined} websites read, ${data.last.proven} proven. ${data.queued} companies still to check.`])}</p>}
      <div className="grid gap-10 border-t border-line pt-6 md:grid-cols-2"><div className="space-y-6"><Mailbox mail={data.mail} reload={reload} /><Phone phone={data.phone} reload={reload} /></div><Add cats={data.categories} onAdded={(id) => { reload(); setOpen(id); }} /></div>
      <Drawer open={open !== null} onClose={() => setOpen(null)} title={<bdi>{chosen?.name || ""}</bdi>}>{open !== null && <><span ref={top} />{note}<Company key={open} id={open} mail={data.mail} onChange={reload} onChat={chatted} /></>}</Drawer>
    </Page>
  );
}
