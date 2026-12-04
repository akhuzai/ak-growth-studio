import { useState } from "react";
import { bh, fmt, post, useApi } from "../api";
import { Badge, Button, Card, Empty, Loading, Page, Thumb } from "../components/ui";

const VERDICT: Record<string, [string, "ok" | "bad" | "muted" | "accent" | "warn"]> = {
  winner: ["🔥 Winner · ماشي", "ok"], under: ["Below usual · أقل من عادته", "bad"], normal: ["Normal · عادي", "muted"],
  too_early: ["Too early · بدري", "muted"], no_baseline: ["Not enough history · ما في مقارنة", "muted"], no_data: ["No numbers · ما في أرقام", "warn"],
};
const RATE_LABEL: Record<string, string> = {
  skip: "Skipped in 3s · سكّبوا", watch: "Avg watch · متوسط المشاهدة", share: "Shares · مشاركات", save: "Saves · حفظ",
  like: "Likes", comment: "Comments", follow: "Follows · متابعين",
};

// owner: "look at all my videos and tell me exactly why a video didn't get views, and how to push one that did"
export default function Doctor() {
  const { data, loading, reload } = useApi<any>("/api/doctor", [], 120000);
  const [filter, setFilter] = useState("all");
  const [open, setOpen] = useState<number | null>(null);
  const [ai, setAi] = useState<Record<number, string[]>>({});
  if (loading) return <Loading />;
  const items = (data?.items || []).filter((r: any) => filter === "all" || r.verdict === filter);
  const c = data?.counts || {};
  return (
    <Page title="Video Doctor · دكتور الفيديو"
      subtitle={`Why each Reel got its views, from your real Instagram numbers compared with your own other Reels (${data?.sample ?? 0} Reels, basis: ${data?.basis}). Instagram does not show its algorithm, so these are evidence-based readings, not guarantees.`}
      actions={<Button onClick={async () => { await post("/api/jobs/run", { kind: "video_doctor" }); setTimeout(reload, 3000); }}>Check now · افحص الحين</Button>}>
      <Card>
        <div className="flex flex-wrap gap-2 text-sm">
          {[["all", "All · الكل"], ["winner", `🔥 Winners (${c.winner || 0})`], ["under", `Below usual (${c.under || 0})`], ["normal", `Normal (${c.normal || 0})`], ["too_early", `Too early (${c.too_early || 0})`]].map(([k, l]) => (
            <button key={k} onClick={() => setFilter(k)} className={`rounded-lg px-3 py-1 ${filter === k ? "bg-accent text-white" : "bg-surface2"}`}>{l}</button>
          ))}
        </div>
        <div className="mt-2 text-xs text-muted" dir="auto">The app does this by itself every 2 hours: a fresh winner gets a "part 2" idea in Ideas and a notification while it is still moving; a fresh weak one gets a notification with the reason. Posting, recutting and reposting stay with you.</div>
      </Card>
      {!!data?.series?.length && (
        <Card title="Part 1 vs Part 2 · الأجزاء">
          <div className="space-y-2 text-sm">
            {data.series.map((g: any) => (
              <div key={g.name} className="rounded-lg bg-surface2 p-2" dir="auto">
                <div className="font-medium">{g.name}</div>
                <div className="flex flex-wrap gap-3 text-xs">
                  {g.parts.map((p: any) => <a key={p.id} href={p.permalink} target="_blank" rel="noreferrer" className="num">Part {p.part}: {fmt(p.views)} views{p.views_vs_usual != null && ` (${p.views_vs_usual}x)`}</a>)}
                </div>
              </div>
            ))}
            <div className="text-[11px] text-muted">Grouped from captions that say "part 2 / pt 2 / الجزء الثاني".</div>
          </div>
        </Card>
      )}
      {!!data?.times_by_category?.length && (
        <Card title="Best time by kind of video · أحسن وقت حسب نوع الفيديو">
          <div className="flex flex-wrap gap-2 text-xs">
            {data.times_by_category.map((c: any) => (
              <div key={c.category} className="rounded-lg bg-surface2 px-3 py-2">
                <b>{c.category}</b> <span className="text-muted">({c.posts} posts)</span>
                {c.best.map((b: any, i: number) => <div key={i} className="num">{b.start_hour}:00–{b.end_hour}:00 · ×{b.relative_median} (n={b.n})</div>)}
              </div>
            ))}
          </div>
          <div className="mt-1 text-[11px] text-muted">Bahrain time, from your own posts of that kind (×1 = your usual views).</div>
        </Card>
      )}
      {!items.length ? <Empty>No Reels in this group.</Empty> : items.map((r: any) => (
        <Card key={r.id}>
          <div className="flex gap-3">
            <Thumb src={r.thumb} className="h-24 w-14 shrink-0 rounded" />
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={(VERDICT[r.verdict] || ["", "muted"])[1]}>{(VERDICT[r.verdict] || [r.verdict])[0]}</Badge>
                <span className="num text-sm">{fmt(r.views)} views{r.views_vs_usual != null && <> · <b>{r.views_vs_usual}x</b> your usual</>}</span>
                {r.trial && <Badge tone="warn">Trial Reel · تجريبي</Badge>}
                <span className="text-xs text-muted">{bh(r.timestamp)}{r.age_h != null && ` · ${r.age_h < 48 ? Math.round(r.age_h) + "h" : Math.round(r.age_h / 24) + "d"} old`}</span>
                {r.basis === "so_far_vs_settled" && <span className="text-[11px] text-muted">(views so far vs your settled posts)</span>}
                {r.permalink && <a className="text-xs text-accent2" href={r.permalink} target="_blank" rel="noreferrer">open</a>}
              </div>
              <div className="truncate text-sm text-muted" dir="auto">{r.caption || "—"}</div>
              <div className="mt-2 space-y-1 text-sm" dir="rtl">
                {r.reasons.map((x: any) => <div key={x.code}>❌ {x.ar} <span className="num text-xs text-muted" dir="ltr">({x.value} vs {x.usual})</span></div>)}
                {r.good.map((x: any) => <div key={x.code}>✅ {x.ar} <span className="num text-xs text-muted" dir="ltr">({x.value} vs {x.usual})</span></div>)}
                {r.actions.map((x: any) => <div key={x.code} className="font-medium">👉 {x.ar}</div>)}
                {!r.reasons.length && !r.good.length && !r.actions.length && <div className="text-muted">ما في أرقام كافية لتشخيص هالفيديو بعد.</div>}
              </div>
              {ai[r.id] && <ul className="mt-2 list-disc space-y-0.5 ps-5 text-sm" dir="rtl">{ai[r.id].map((l, i) => <li key={i}>{l}</li>)}</ul>}
              <div className="mt-2 flex flex-wrap gap-2">
                <Button small onClick={() => setOpen(open === r.id ? null : r.id)}>{open === r.id ? "Hide numbers" : "Numbers · الأرقام"}</Button>
                <Button small onClick={async () => { const d = await post(`/api/doctor/${r.id}/explain`); setAi({ ...ai, [r.id]: d.ai_lines || [] }); }}>Explain with AI · اشرح لي</Button>
              </div>
              {open === r.id && (
                <table className="mt-2 text-xs"><tbody>
                  {Object.keys(RATE_LABEL).map((k) => <tr key={k}><td className="pe-4 text-muted">{RATE_LABEL[k]}</td><td className="num pe-4">{r.rates[k]}</td><td className="num text-muted">usual {r.usual[k]}</td></tr>)}
                </tbody></table>
              )}
            </div>
          </div>
        </Card>
      ))}
    </Page>
  );
}
