import { useEffect, useRef, useState } from "react";
import { ArrowUp, Mic, Volume2, VolumeX } from "lucide-react";
import { api, bh, getCsrf, post } from "../api";
import { ProposalCard } from "../components/Proposal";
import { Loading } from "../components/ui";
import { useI18n } from "../i18n";

const START = ["شنو صار اليوم؟", "ليش آخر ريل ما مشى؟", "جهز لي مونتاج من أقوى ريل بورش", "شنو أصور هالويكند؟", "شنو قاعدين يسوون الموظفين؟"];
const canRecord = typeof window !== "undefined" && !!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== "undefined";
const TOOL: Record<string, string> = {
  numbers: "read the numbers", find_reels: "searched the Reels", reel: "studied a Reel", why_reels_win: "checked what wins", market: "looked at the market", comments: "read comments",
  team: "checked the employees", problems: "checked for faults", inbox: "checked the approvals", costs: "checked the costs", business: "checked the offers", search_memory: "searched memory",
  make_edit: "started an edit", make_compilation: "started a compilation", run_job: "put an employee to work", remember: "saved to memory", forget: "removed from memory", propose: "prepared a proposal", plan: "wrote in the calendar",
};

function speak(text: string) {
  const s = window.speechSynthesis;
  if (!s) return;
  s.cancel();
  const u = new SpeechSynthesisUtterance(text.slice(0, 900));
  const ar = /[؀-ۿ]/.test(text);
  const v = s.getVoices().filter((x) => x.lang.toLowerCase().startsWith(ar ? "ar" : "en"));
  u.voice = v.find((x) => /ar[-_](bh|kw|sa|ae)/i.test(x.lang)) || v[0] || null;
  u.lang = u.voice?.lang || (ar ? "ar-SA" : "en-US");
  s.speak(u);
}

/** The central AI. The answer is made in the background: he can leave the page and find it here later. */
export default function Assistant() {
  const { t } = useI18n();
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [voice, setVoice] = useState(() => { try { return localStorage.getItem("akgs.voice") === "1"; } catch { return false; } });
  const [mic, setMic] = useState(false);
  const [hearing, setHearing] = useState(false);
  const rec = useRef<any>(null);
  const file = useRef<HTMLInputElement>(null);
  const said = useRef<number | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const load = async () => { try { setD(await api("/api/office/chat")); setErr(null); } catch (e: any) { setErr(e?.message || String(e)); } };
  const msgs: any[] = d?.messages || [];
  const last = msgs[msgs.length - 1];
  const thinking = last?.info?.state === "thinking";
  useEffect(() => { load(); return () => { if (rec.current?.state === "recording") rec.current.stop(); window.speechSynthesis?.cancel(); }; }, []);
  useEffect(() => { const i = setInterval(load, thinking ? 1500 : 12000); return () => clearInterval(i); }, [thinking]);
  useEffect(() => { const e = box.current; if (e) e.scrollTop = e.scrollHeight; }, [last?.id, last?.text]);
  useEffect(() => {
    if (!last) return;
    if (said.current === null) { said.current = thinking ? last.id - 1 : last.id; return; }          // old answers are not read aloud on opening
    if (last.role === "assistant" && !thinking && last.id > said.current) { said.current = last.id; if (voice) speak(last.text); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [last?.id, thinking]);

  const send = async (text: string) => {
    if (!text.trim() || thinking) return;
    setQ(""); setErr(null);
    try { await post("/api/office/chat", { text }); await load(); } catch (e: any) { setQ(text); setErr(e?.message || String(e)); }
  };
  // the recording becomes text on his own computer
  const hear = async (b: Blob) => {
    setHearing(true); setErr(null);
    try {
      const r = await fetch("/api/office/voice", { method: "POST", credentials: "include", headers: { "Content-Type": "application/octet-stream", "X-CSRF-Token": getCsrf() || "" }, body: b });
      const j = await r.json();
      if (!r.ok) throw new Error(j.detail);
      if (j.text) await send(j.text); else setErr(t("I heard nothing. Try again closer to the microphone."));
    } catch (e: any) { setErr(e?.message || String(e)); } finally { setHearing(false); }
  };
  const listen = async () => {
    if (mic) { rec.current?.stop(); return; }
    if (!canRecord) { file.current?.click(); return; }                    // iPhone over Wi-Fi: Safari gives no microphone to a page without https
    setErr(null);
    try {
      const s = await navigator.mediaDevices.getUserMedia({ audio: true });
      const r = new MediaRecorder(s);
      const parts: Blob[] = [];
      r.ondataavailable = (e) => { if (e.data.size) parts.push(e.data); };
      r.onstop = () => { s.getTracks().forEach((x) => x.stop()); setMic(false); if (parts.length) hear(new Blob(parts, { type: r.mimeType })); };
      rec.current = r;
      window.speechSynthesis?.cancel();
      r.start(); setMic(true);
      setTimeout(() => { if (r.state === "recording") r.stop(); }, 90000);
    } catch { setErr(t("This window does not allow the microphone. Open the app in Chrome or Safari and allow it.")); }
  };
  if (!d) return err ? <div className="p-8 text-center text-muted">{err}</div> : <Loading />;
  return (
    <div className="mx-auto flex h-full w-full max-w-[820px] flex-col px-4 md:px-7">
      <div ref={box} className="min-h-0 flex-1 space-y-5 overflow-y-auto pb-4 pt-3" aria-live="polite">
        {!msgs.length && (
          <div className="flex min-h-[45vh] flex-col justify-end">
            <h1 className="text-[28px] font-semibold tracking-[-0.02em] md:text-[38px]">{t("Tell me what you want")}</h1>
            <p className="mt-2 text-[14.5px] text-muted">{t("I give the work to the employees and bring it back ready for your decision.")}</p>
          </div>
        )}
        {msgs.map((m) => m.role === "user" ? (
          <div key={m.id} className="flex justify-end"><div className="max-w-[85%] whitespace-pre-wrap break-words rounded-[20px] bg-surface2 px-4 py-2.5 text-[15px]" dir="auto">{m.text}</div></div>
        ) : (
          <div key={m.id} className="space-y-3">
            {m.info?.state === "thinking" ? <p className="live-dot text-[14.5px] text-muted">{t("Working on it…")}</p>
              : <p className={`max-w-[68ch] whitespace-pre-wrap break-words text-[15px] leading-[1.8] ${m.info?.state === "failed" ? "text-warn" : ""}`} dir="auto">{m.text}</p>}
            {m.proposals?.map((p: any) => ["new", "blocked"].includes(p.status) ? <p key={p.id} className="text-[13px] text-muted" dir="auto">{p.title}: {t(p.status === "new" ? "being checked by two employees" : "stopped by the checks")}</p> : <ProposalCard key={`${p.id}:${p.status}`} p={p} onDone={load} />)}
            {m.info?.state === "done" && (
              <div className="flex flex-wrap items-center gap-x-3 text-[12px] text-muted">
                <bdi className="num" dir="ltr">{bh(m.at)}</bdi>
                {!!m.info.calls?.length && <span>{[...new Set(m.info.calls.filter((c: any) => c.ok).map((c: any) => t(TOOL[c.tool] || c.tool)))].join("، ")}</span>}
                {!!window.speechSynthesis && <button onClick={() => speak(m.text)} aria-label={t("Read aloud")} title={t("Read aloud")} className="p-1.5 hover:text-fg"><Volume2 size={15} /></button>}
              </div>
            )}
          </div>
        ))}
        {d.missions.map((x: any) => (
          <div key={x.id} className="rounded-[18px] bg-surface px-4 py-3 text-[13.5px]" dir="auto">
            <div className="font-medium">{t("In progress")}: {x.goal.slice(0, 90)}</div>
            <ul className="mt-1 text-muted">{x.steps.map((s: any) => <li key={s.job_id}>{s.title} <span className={s.status === "done" ? "text-ok" : s.status === "failed" ? "text-bad" : ""}>({t(s.status)})</span></li>)}</ul>
          </div>
        ))}
      </div>
      {!d.ai && <p className="mb-2 rounded-[14px] bg-warn/12 px-4 py-2.5 text-[13px] text-warn">{t("Your own AI is being prepared on this computer. See Company, Your own AI.")}</p>}
      {err && <p className="mb-2 text-[13px] text-bad" dir="auto">{err}</p>}
      {(!msgs.length || !q) && !thinking && <div className="noscroll flex shrink-0 gap-2 overflow-x-auto pb-2">{START.map((s) => <button key={s} onClick={() => send(s)} dir="auto" className="shrink-0 rounded-full bg-surface px-3.5 py-2 text-[13px] text-muted hover:text-fg">{s}</button>)}</div>}
      <form className="mb-3 flex items-end gap-1.5 rounded-[24px] bg-surface p-1.5" onSubmit={(e) => { e.preventDefault(); send(q); }}>
        <textarea dir="auto" rows={1} value={q} onChange={(e) => setQ(e.target.value)} aria-label={t("Message")} placeholder={hearing ? t("Turning your voice into text…") : mic ? t("Listening…") : t("Write or talk…")}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(q); } }}
          className="max-h-[140px] flex-1 resize-none !border-0 !bg-transparent !px-3 !py-2.5 !text-[16px]" />
        {!!window.speechSynthesis && <button type="button" onClick={() => { const v = !voice; setVoice(v); if (!v) window.speechSynthesis.cancel(); try { localStorage.setItem("akgs.voice", v ? "1" : "0"); } catch { /* off */ } }}
          aria-pressed={voice} title={t("Read answers aloud")} aria-label={t("Read answers aloud")} className={`grid h-11 w-11 shrink-0 place-items-center rounded-full ${voice ? "text-fg" : "text-muted"}`}>{voice ? <Volume2 size={19} /> : <VolumeX size={19} />}</button>}
        <input ref={file} type="file" accept="video/*,audio/*" capture="user" hidden onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) hear(f); }} />
        {<button type="button" onClick={listen} disabled={hearing || thinking} aria-pressed={mic} title={t("Talk")} aria-label={t("Talk")} className={`grid h-11 w-11 shrink-0 place-items-center rounded-full ${mic ? "bg-[#e5243f] text-white" : "text-muted hover:text-fg"}`}><Mic size={19} /></button>}
        <button disabled={!q.trim() || thinking} aria-label={t("Send")} className="grid h-11 w-11 shrink-0 place-items-center rounded-full bg-ink text-on-ink disabled:opacity-40"><ArrowUp size={20} /></button>
      </form>
    </div>
  );
}
