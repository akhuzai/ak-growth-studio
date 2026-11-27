import { useState } from "react";
import { bh, del, fmt, post, useApi } from "../api";
import { Badge, Button, Empty, ErrorBox, Loading, Page, Table } from "../components/ui";
import { useI18n } from "../i18n";

export default function Competitors() {
  const { t } = useI18n();
  const { data, loading, reload } = useApi<any[]>("/api/competitors");
  const [u, setU] = useState("");
  const [err, setErr] = useState<string | null>(null);
  return (
    <Page title={t("Competitor Intelligence")} subtitle="Public professional accounts via the official Business Discovery API (Facebook Login). Only public, visible numbers — no scraping, no media downloads, no private insights.">
      <div className="flex gap-2"><input placeholder="Instagram username (public business/creator account)" value={u} onChange={(e) => setU(e.target.value.replace("@", ""))} />
        <Button kind="primary" onClick={async () => { setErr(null); try { await post("/api/competitors", { username: u }); setU(""); reload(); } catch (e: any) { setErr(e.message); } }}>Add</Button></div>
      <ErrorBox error={err} />
      {loading ? <Loading /> : !data?.length ? <Empty>Add comparable automotive creators to compare formats, cadence and visible engagement.</Empty> : (
        <div className="card"><Table rows={data} cols={[
          { key: "username", label: "Account", render: (c) => `@${c.username}` },
          { key: "status", label: "Status", render: (c) => <Badge tone={c.status === "ok" ? "ok" : "warn"}>{c.status}</Badge> },
          { key: "f", label: "Followers", render: (c) => fmt(c.data?.followers) },
          { key: "ppw", label: "Posts/week", render: (c) => c.data?.posts_per_week ?? "N/A" },
          { key: "r", label: "Reels share", render: (c) => c.data?.reels_share != null ? `${Math.round(c.data.reels_share * 100)}%` : "N/A" },
          { key: "l", label: "Median visible likes", render: (c) => fmt(c.data?.median_visible_likes) },
          { key: "h", label: "Top hashtags", render: (c) => <div className="flex max-w-xs flex-wrap gap-1">{c.data?.top_hashtags?.slice(0, 6).map((h: string) => <Badge key={h}>#{h}</Badge>)}</div> },
          { key: "d", label: "Checked", render: (c) => bh(c.last_checked) },
          { key: "x", label: "", render: (c) => <button className="text-xs text-muted" onClick={async () => { await del(`/api/competitors/${c.id}`); reload(); }}>remove</button> },
        ]} /></div>
      )}
    </Page>
  );
}
