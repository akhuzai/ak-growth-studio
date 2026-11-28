import { useState } from "react";
import { bh, del, post, put, useApi } from "../api";
import { Badge, Button, Card, Empty, Field, Loading, Page, Stat, Table } from "../components/ui";
import { useI18n } from "../i18n";

export default function Voice() {
  const { t } = useI18n();
  const { data, loading, reload } = useApi<any>("/api/voice");
  const facts = useApi<any[]>("/api/facts");
  const [c, setC] = useState("");
  const [r, setR] = useState("");
  const [ph, setPh] = useState("");
  const [kind, setKind] = useState("disliked");
  const [fk, setFk] = useState("booking_policy");
  const [fv, setFv] = useState("");
  if (loading) return <Loading />;
  const p = data?.profile || {};
  return (
    <Page title={t("Brand Voice")} subtitle="Retrieval-based personalisation from YOUR human-written public replies and corrections. Unreviewed AI output is never used as a training example.">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat label="Style examples" value={p.samples} sub={`${p.human_samples ?? 0} from your own replies`} />
        <Stat label="Median words" value={p.median_words} /><Stat label="Emoji rate" value={p.emoji_rate != null ? `${Math.round(p.emoji_rate * 100)}%` : null} />
        <Stat label="Punctuation rate" value={p.punctuation_rate != null ? `${Math.round(p.punctuation_rate * 100)}%` : null} />
        <Stat label="Reply provenance" value={Object.entries(data?.provenance || {}).map(([k, v]) => `${k} ${v}`).join(" · ") || "—"} />
      </div>
      <KnowledgeCard onChange={reload} />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Add a style example">
          <div className="space-y-2"><Field label="Comment"><input dir="auto" value={c} onChange={(e) => setC(e.target.value)} /></Field><Field label="How you'd reply"><input dir="auto" value={r} onChange={(e) => setR(e.target.value)} /></Field>
            <Button kind="primary" small onClick={async () => { if (c && r) { await post("/api/voice/examples", { comment_text: c, reply_text: r }); setC(""); setR(""); reload(); } }}>Add</Button></div>
        </Card>
        <Card title="Phrases">
          <div className="mb-2 flex flex-wrap gap-1">{data?.phrases?.map((x: any) => <Badge key={x.id} tone={x.kind === "preferred" ? "ok" : "bad"}>{x.phrase} <button onClick={async () => { await del(`/api/voice/phrases/${x.id}`); reload(); }}>×</button></Badge>)}</div>
          <div className="flex gap-2"><input dir="auto" value={ph} onChange={(e) => setPh(e.target.value)} placeholder="phrase" /><select className="max-w-32" value={kind} onChange={(e) => setKind(e.target.value)}><option>disliked</option><option>preferred</option><option>banned</option></select>
            <Button small onClick={async () => { if (ph) { await post("/api/voice/phrases", { phrase: ph, kind }); setPh(""); reload(); } }}>Add</Button></div>
        </Card>
      </div>
      <Card title="Approved general facts (not per-video facts)">
        <div className="mb-2 text-[11px] text-muted">Camera, mount, location and car are verified per video on the post/asset itself. Here: booking policy, price policy, contact preference…</div>
        <Table rows={facts.data || []} cols={[{ key: "key", label: "Key" }, { key: "value", label: "Value" }, { key: "scope", label: "Scope" }, { key: "x", label: "", render: (f) => <button className="text-xs text-muted" onClick={async () => { await del(`/api/facts/${f.id}`); facts.reload(); }}>remove</button> }]} />
        <div className="mt-2 flex gap-2"><input className="max-w-40" value={fk} onChange={(e) => setFk(e.target.value)} /><input value={fv} onChange={(e) => setFv(e.target.value)} placeholder="e.g. Booking: contact via DM, no prices in comments" />
          <Button small onClick={async () => { if (fv) { try { await post("/api/facts", { key: fk, value: fv }); setFv(""); facts.reload(); } catch (e: any) { alert(e.message); } } }}>Save</Button></div>
      </Card>
      <Card title="Lessons (from corrections, removed replies, experiments)">
        {data?.lessons?.length ? data.lessons.map((l: any) => <div key={l.id} className="border-b border-line/60 py-1.5 text-xs"><Badge>{l.kind}</Badge> <Badge tone={l.epistemic === "measured" ? "ok" : "muted"}>{l.epistemic}</Badge> {l.summary} <span className="text-muted">{bh(l.created_at)}</span>{l.needs_review && <Badge tone="warn">needs review</Badge>}</div>) : <Empty>No lessons yet.</Empty>}
      </Card>
      <Card title="Style examples" pad={false}>
        <Table rows={data?.examples || []} cols={[
          { key: "comment_text", label: "Comment", render: (e) => <span dir="auto">{e.comment_text}</span> },
          { key: "reply_text", label: "Your reply", render: (e) => <span dir="auto">{e.reply_text}</span> },
          { key: "source", label: "Source", render: (e) => <Badge tone={e.source === "human_reply" ? "ok" : "accent"}>{e.source}</Badge> },
          { key: "x", label: "", render: (e) => e.active ? <button className="text-xs text-muted" onClick={async () => { await del(`/api/voice/examples/${e.id}`); reload(); }}>disable</button> : <span className="text-xs text-muted">disabled</span> },
        ]} />
      </Card>
    </Page>
  );
}

const KIND: Record<string, [string, string]> = {
  owner_kb: ["reply", "ok"], owner_kb_like: ["like only", "muted"], owner_kb_conditional: ["only if verified", "warn"], owner_kb_rule: ["instruction", "accent"],
};

function KnowledgeCard({ onChange }: { onChange: () => void }) {
  const kb = useApi<any>("/api/voice/knowledge");
  const [persona, setPersona] = useState<string | null>(null);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [show, setShow] = useState(false);
  const text = persona ?? kb.data?.persona ?? "";
  const upload = async (f: File | undefined) => {
    if (!f) return;
    setBusy(true); setMsg("");
    try {
      const r = await post("/api/voice/import", { text: await f.text(), filename: f.name, replace: true });
      setMsg(`Imported ${r.examples} examples (${r.reply} replies, ${r.like_only + r.no_reply} like-only, ${r.conditional} only-if-verified, ${r.rule} instructions), ${r.banned_phrases} banned phrases, ${r.persona_chars} characters of rules.`);
      setPersona(null); kb.reload(); onChange();
    } catch (e: any) { setMsg(`Error: ${e.message}`); }
    setBusy(false);
  };
  const by = kb.data?.by_source || {};
  return (
    <Card title="Knowledge base — your personality, rules and example replies (read before every AI reply)">
      <div className="space-y-3 text-sm">
        <div className="text-xs text-muted">Upload a .txt / .md file (lines like <code>comment → reply</code>, "لايك فقط" for like-only, <code>[condition]</code> for replies that need a verified fact) or a .json file (<code>{"{"}"persona": "...", "examples": [{"{"}"comment", "reply", "action"{"}"}]{"}"}</code>). Uploading again replaces the previous knowledge base. Your own replies on Instagram and your corrections keep being learned on top and count more.</div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex cursor-pointer items-center rounded-lg bg-accent px-2.5 py-1 text-xs font-medium text-white hover:bg-accent2">{busy ? "Importing…" : "Upload file"}<input type="file" accept=".txt,.md,.json,text/plain,application/json" className="hidden" onChange={(e) => upload(e.target.files?.[0])} /></label>
          <Badge>{kb.data?.examples ?? 0} examples</Badge>
          {Object.entries(by).map(([k, v]: any) => <Badge key={k} tone={(KIND[k]?.[1] as any) || "muted"}>{KIND[k]?.[0] || k}: {v}</Badge>)}
          <Badge>{(kb.data?.persona || "").length} characters of rules</Badge>
        </div>
        {msg && <div className={`text-xs ${msg.startsWith("Error") ? "text-bad" : "text-ok"}`}>{msg}</div>}
        <textarea rows={8} dir="auto" value={text} onChange={(e) => setPersona(e.target.value)} placeholder="Personality and rules, e.g. أنا مصور سيارات من البحرين… ردودي قصيرة وعفوية…" />
        <div className="flex gap-2">
          <Button small kind="primary" onClick={async () => { await put("/api/voice/persona", { text }); setPersona(null); kb.reload(); setMsg("Rules saved."); }}>Save rules</Button>
          <Button small onClick={() => setShow(!show)}>{show ? "Hide" : "Show"} examples</Button>
        </div>
        {show && <div className="max-h-96 overflow-y-auto"><Table rows={kb.data?.sample || []} cols={[
          { key: "comment", label: "Comment", render: (e) => <span dir="auto">{e.comment}</span> },
          { key: "reply", label: "Reply", render: (e) => <span dir="auto">{e.reply || "—"}</span> },
          { key: "kind", label: "Type", render: (e) => <Badge tone={(KIND[e.kind]?.[1] as any) || "muted"}>{KIND[e.kind]?.[0] || e.kind}</Badge> },
          { key: "intent", label: "Topic", render: (e) => <span className="text-xs text-muted">{e.intent || ""}</span> },
        ]} /></div>}
      </div>
    </Card>
  );
}
