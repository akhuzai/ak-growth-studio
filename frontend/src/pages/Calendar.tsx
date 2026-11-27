import { useMemo, useState } from "react";
import { del, patch, post, useApi } from "../api";
import { Badge, Button, Card, Field, Loading, Page, Tabs } from "../components/ui";
import { useI18n } from "../i18n";

const STAGES = ["IDEA", "TO SHOOT", "SHOT", "EDITING", "READY", "SCHEDULED", "PUBLISHED", "ANALYZED"];
const day = (d: Date) => d.toISOString().slice(0, 10);

export default function Calendar() {
  const { t } = useI18n();
  const [view, setView] = useState("week");
  const [anchor, setAnchor] = useState(() => new Date());
  const days = useMemo(() => {
    const n = view === "day" ? 1 : view === "week" ? 7 : 35;
    const start = new Date(anchor);
    if (view === "week") start.setDate(start.getDate() - ((start.getDay() + 6) % 7));
    if (view === "month") { start.setDate(1); start.setDate(start.getDate() - ((start.getDay() + 6) % 7)); }
    return Array.from({ length: n }, (_, i) => { const d = new Date(start); d.setDate(start.getDate() + i); return d; });
  }, [view, anchor]);
  const { data, loading, reload } = useApi<any[]>(`/api/calendar?frm=${day(days[0])}&to=${day(days[days.length - 1])}T23:59:59`, [days[0].getTime(), view]);
  const [title, setTitle] = useState("");
  const [kind, setKind] = useState("post");
  const [drag, setDrag] = useState<any>(null);
  const move = async (item: any, d: Date) => {
    if (item.external_commitment && !confirm("This is an external commitment (sponsor). Move it anyway?")) return;
    await patch(`/api/calendar/${item.id}`, { ...item, date: day(d) + "T12:00:00", approved: item.approved });
    reload();
  };
  const shift = (k: number) => { const d = new Date(anchor); d.setDate(d.getDate() + k * (view === "month" ? 30 : view === "week" ? 7 : 1)); setAnchor(d); };
  return (
    <Page title={t("Content Calendar")} subtitle="IDEA → TO SHOOT → SHOT → EDITING → READY → SCHEDULED → PUBLISHED → ANALYZED. AI drafts never overwrite approved items or sponsor commitments."
      actions={<>{[7, 14, 30, 90].map((n) => <Button key={n} small onClick={async () => { await post("/api/plans/generate", { days: n }); reload(); }}>Draft {n}-day plan</Button>)}</>}>
      <div className="flex flex-wrap items-center gap-2">
        <Tabs tabs={[{ key: "day", label: "Day" }, { key: "week", label: "Week" }, { key: "month", label: "Month" }]} value={view} onChange={setView} />
        <Button small onClick={() => shift(-1)}>←</Button><Button small onClick={() => setAnchor(new Date())}>Today</Button><Button small onClick={() => shift(1)}>→</Button>
      </div>
      <Card title="Add item">
        <div className="flex flex-wrap items-end gap-2">
          <div className="min-w-48 flex-1"><Field label="Title"><input value={title} onChange={(e) => setTitle(e.target.value)} /></Field></div>
          <Field label="Type"><select value={kind} onChange={(e) => setKind(e.target.value)}>{["post", "shoot", "edit", "deliverable", "event"].map((k) => <option key={k}>{k}</option>)}</select></Field>
          <Button kind="primary" onClick={async () => { if (title) { await post("/api/calendar", { title, kind, date: day(anchor) + "T12:00:00", approved: true, external_commitment: kind === "deliverable" }); setTitle(""); reload(); } }}>Add to {day(anchor)}</Button>
        </div>
      </Card>
      {loading ? <Loading /> : (
        <div className={`grid gap-2 ${view === "day" ? "grid-cols-1" : "grid-cols-2 sm:grid-cols-4 lg:grid-cols-7"}`}>
          {days.map((d) => {
            const items = (data || []).filter((c) => c.date?.slice(0, 10) === day(d));
            return (
              <div key={d.toISOString()} onDragOver={(e) => e.preventDefault()} onDrop={() => drag && move(drag, d)}
                className={`card min-h-28 p-2 ${day(d) === day(new Date()) ? "glow" : ""}`}>
                <div className="mb-1 text-[11px] text-muted">{d.toLocaleDateString("en-GB", { weekday: "short", day: "2-digit", month: "short" })}</div>
                {items.map((c) => (
                  <div key={c.id} draggable onDragStart={() => setDrag(c)} className="mb-1 cursor-grab rounded-md bg-surface2 p-1.5 text-[11px]">
                    <div className="font-medium">{c.title}</div>
                    <div className="mt-1 flex flex-wrap items-center gap-1">
                      <select className="!w-auto !p-0.5 !text-[10px]" value={c.stage} onChange={async (e) => { await patch(`/api/calendar/${c.id}`, { ...c, stage: e.target.value }); reload(); }}>{STAGES.map((s) => <option key={s}>{s}</option>)}</select>
                      {c.created_by === "ai" && !c.approved && <Badge tone="accent">AI draft</Badge>}{c.external_commitment && <Badge tone="warn">commitment</Badge>}
                      {c.created_by === "ai" && !c.approved && <button className="text-ok" onClick={async () => { await patch(`/api/calendar/${c.id}`, { ...c, approved: true }); reload(); }}>approve</button>}
                      <button className="text-muted" onClick={async () => { await del(`/api/calendar/${c.id}`); reload(); }}>×</button>
                    </div>
                    {c.window && <div className="text-[10px] text-muted">{c.window}</div>}
                  </div>
                ))}
              </div>
            );
          })}
        </div>
      )}
    </Page>
  );
}
