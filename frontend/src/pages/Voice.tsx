import { useState } from "react";
import { bh, del, post, useApi } from "../api";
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
