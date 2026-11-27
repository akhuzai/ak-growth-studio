import { useState } from "react";
import { bh, del, post, useApi } from "../api";
import { Badge, Button, Card, Empty, Field, Loading, Page } from "../components/ui";
import { useI18n } from "../i18n";

export default function Sponsors() {
  const { t } = useI18n();
  const { data, loading, reload } = useApi<any[]>("/api/sponsors");
  const [f, setF] = useState<any>({ brand: "", ig_username: "", campaign: "", deliverables: "", required_tags: "", deadline: "", approved_claims: "" });
  const split = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);
  return (
    <Page title={t("Sponsorships")} subtitle="Only relationships you register here exist. The app never negotiates, promises deliverables or contacts brands (and never uses DMs).">
      <Card title="Register a brand / campaign">
        <div className="grid gap-2 md:grid-cols-3">
          <Field label="Brand"><input value={f.brand} onChange={(e) => setF({ ...f, brand: e.target.value })} placeholder="Insta360" /></Field>
          <Field label="Instagram handle"><input value={f.ig_username} onChange={(e) => setF({ ...f, ig_username: e.target.value })} placeholder="@insta360" /></Field>
          <Field label="Campaign"><input value={f.campaign} onChange={(e) => setF({ ...f, campaign: e.target.value })} /></Field>
          <Field label="Deliverables (comma separated)"><input value={f.deliverables} onChange={(e) => setF({ ...f, deliverables: e.target.value })} /></Field>
          <Field label="Required tags (comma separated)"><input value={f.required_tags} onChange={(e) => setF({ ...f, required_tags: e.target.value })} placeholder="#insta360x5, @insta360" /></Field>
          <Field label="Deadline"><input type="date" value={f.deadline} onChange={(e) => setF({ ...f, deadline: e.target.value })} /></Field>
          <div className="md:col-span-3"><Field label="Approved claims (comma separated)"><input value={f.approved_claims} onChange={(e) => setF({ ...f, approved_claims: e.target.value })} /></Field></div>
        </div>
        <Button kind="primary" small onClick={async () => { if (f.brand) { await post("/api/sponsors", { ...f, deliverables: split(f.deliverables), required_tags: split(f.required_tags), approved_claims: split(f.approved_claims), deadline: f.deadline || null }); reload(); } }}>Save</Button>
      </Card>
      {loading ? <Loading /> : !data?.length ? <Empty>No sponsors registered.</Empty> : data.filter((s) => s.status === "active").map((s) => (
        <Card key={s.id} title={`${s.brand} ${s.campaign ? `— ${s.campaign}` : ""}`} right={<div className="flex gap-2"><Button small onClick={async () => { const r = await post(`/api/sponsors/${s.id}/report?format=pdf`); window.open(r.url); }}>PDF report</Button><Button small onClick={async () => { const r = await post(`/api/sponsors/${s.id}/report?format=csv`); window.open(r.url); }}>CSV</Button><Button small kind="ghost" onClick={async () => { await del(`/api/sponsors/${s.id}`); reload(); }}>Archive</Button></div>}>
          <div className="space-y-1 text-xs">
            <div>Deadline: <b>{s.deadline ? bh(s.deadline) : "—"}</b> · Matched posts: <b>{s.matched_posts.length}</b> (detected from your captions)</div>
            <div className="flex flex-wrap gap-1">{s.required_tags.map((x: string) => <Badge key={x}>{x}</Badge>)}</div>
            <div className="text-muted">Deliverables: {s.deliverables.join(" · ") || "—"}</div>
            {!!s.approved_claims.length && <div className="text-muted">Approved claims: {s.approved_claims.join(" · ")}</div>}
          </div>
        </Card>
      ))}
    </Page>
  );
}
