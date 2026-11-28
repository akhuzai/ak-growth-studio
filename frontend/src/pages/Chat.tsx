import { useEffect, useRef, useState } from "react";
import { Send } from "lucide-react";
import { bh, post, useApi } from "../api";
import { Badge, Button, Page } from "../components/ui";
import { useI18n } from "../i18n";

const SUGGEST = ["وقف الردود", "شغل الردود", "رد على كومنتات أمس", "Which video should I post today?", "What did you do today?", "Show me the comments you replied to.", "What content are my followers asking for?",
  "Why am I getting views but not followers?", "Which old video is growing again?", "شنو أنزل اليوم؟"];

export default function Chat() {
  const { t } = useI18n();
  const hist = useApi<any[]>("/api/chat");
  const [msgs, setMsgs] = useState<any[]>([]);
  const [q, setQ] = useState("");
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { if (hist.data) setMsgs(hist.data); }, [hist.data]);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs]);
  const ask = async (text: string) => {
    if (!text.trim()) return;
    setMsgs((m) => [...m, { role: "user", text, ts: new Date().toISOString() }]);
    setQ("");
    try {
      const r = await post("/api/chat", { q: text });
      setMsgs((m) => [...m, { role: "assistant", text: r.answer, grounding: { sources: r.used_sources, confidence: r.confidence }, generator: r.generator,
        actions: (r.suggested_actions || []).map((a: string) => ({ name: a, label: r.action_labels?.[a] || a })) }]);
    } catch (e: any) { setMsgs((m) => [...m, { role: "assistant", text: `Error: ${e.message}` }]); }
  };
  return (
    <Page title={t("AI Chat")} subtitle="Answers are grounded only in your recorded metrics, analyses and activity. English, Arabic and Bahraini dialect.">
      <div className="card flex h-[65vh] flex-col">
        <div className="flex-1 space-y-3 overflow-y-auto p-4">
          {msgs.map((m, i) => (
            <div key={i} className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}>
              <div className={`max-w-[85%] rounded-2xl px-4 py-2 text-sm ${m.role === "user" ? "bg-accent text-white" : "bg-surface2"}`} dir="auto">
                <div className="whitespace-pre-wrap">{m.text}</div>
                {m.actions?.length > 0 && <div className="mt-2 flex flex-wrap gap-1.5">{m.actions.map((a: any) => (
                  <Button key={a.name} small kind={a.done ? undefined : "primary"} onClick={async () => {
                    if (a.done) return;
                    try { const r = await post("/api/chat/action", { action: a.name }); setMsgs((all) => all.map((x) => x === m ? { ...x, actions: x.actions.map((y: any) => y.name === a.name ? { ...y, done: true, label: r.done } : y) } : x)); }
                    catch (e: any) { alert(e.message); }
                  }}>{a.done ? "✓ " : ""}{a.label}</Button>))}</div>}
                {m.role === "assistant" && m.grounding && <div className="mt-1 flex flex-wrap gap-1 text-[10px] opacity-70">{m.grounding.confidence && <Badge>{m.grounding.confidence}</Badge>}{m.generator && <Badge>{m.generator}</Badge>}{m.ts && bh(m.ts)}</div>}
              </div>
            </div>
          ))}
          {!msgs.length && <div className="flex flex-wrap gap-2">{SUGGEST.map((s) => <button key={s} onClick={() => ask(s)} className="rounded-full bg-surface2 px-3 py-1.5 text-xs hover:bg-line" dir="auto">{s}</button>)}</div>}
          <div ref={end} />
        </div>
        <form className="flex gap-2 border-t border-line p-3" onSubmit={(e) => { e.preventDefault(); ask(q); }}>
          <input dir="auto" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask about your account…" />
          <Button kind="primary" type="submit"><Send size={14} /></Button>
        </form>
      </div>
    </Page>
  );
}
