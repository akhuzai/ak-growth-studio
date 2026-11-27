import { useState } from "react";
import { bh, post, useApi } from "../api";
import { Badge, Button, Card, Empty, Field, Loading, Page } from "../components/ui";
import { useI18n } from "../i18n";
import { SourceEditor } from "./Trends";

export default function Planner() {
  const { t } = useI18n();
  const { data, loading, reload } = useApi<any>("/api/events");
  const [title, setTitle] = useState("");
  const [start, setStart] = useState("");
  const [loc, setLoc] = useState("Bahrain International Circuit");
  return (
    <Page title={t("Shooting Planner")} subtitle="Shooting plans are prepared automatically before upcoming events. Always film from authorized positions — never public-road driving.">
      <div className="grid gap-4 lg:grid-cols-2">
        <SourceEditor settingKey="events.sources" title="Event calendars" hint="Add official calendar (ICS) or news (RSS) URLs, e.g. Bahrain International Circuit's published event calendar." />
        <Card title="Add an event manually">
          <div className="space-y-2"><Field label="Event"><input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Drag Night / Open Track Day" /></Field>
            <div className="flex gap-2"><Field label="Start"><input type="datetime-local" value={start} onChange={(e) => setStart(e.target.value)} /></Field><Field label="Location"><input value={loc} onChange={(e) => setLoc(e.target.value)} /></Field></div>
            <Button kind="primary" small onClick={async () => { if (title && start) { await post("/api/events", { title, start, location: loc }); setTitle(""); reload(); } }}>Add & prepare plan</Button></div>
        </Card>
      </div>
      {loading ? <Loading /> : !data?.items?.length ? <Empty>No events yet.</Empty> : data.items.map((e: any) => (
        <Card key={e.id} title={e.title} right={<span className="text-xs text-muted">{bh(e.start)} · {e.location || e.source}</span>}>
          {e.shooting_plan ? (
            <div className="grid gap-3 text-xs md:grid-cols-3">
              <div><b>Shot list</b><ul className="list-disc ps-4 text-muted">{e.shooting_plan.shot_list.map((s: string) => <li key={s}>{s}</li>)}</ul></div>
              <div><b>Equipment checklist</b><ul className="ps-1 text-muted">{e.shooting_plan.equipment.map((s: string) => <li key={s}><label className="flex gap-1"><input type="checkbox" />{s}</label></li>)}</ul></div>
              <div><b>Audio ideas</b><ul className="list-disc ps-4 text-muted">{e.shooting_plan.audio_ideas.map((s: string) => <li key={s}>{s}</li>)}</ul>
                <b className="mt-2 block">Reel concepts</b><ul className="list-disc ps-4 text-muted">{e.shooting_plan.reel_concepts.map((s: string) => <li key={s}>{s}</li>)}</ul>
                {!!e.shooting_plan.requests_considered?.length && <div className="mt-1">Audience asks: {e.shooting_plan.requests_considered.map((r: string) => <Badge key={r}>{r}</Badge>)}</div>}</div>
              <div className="md:col-span-3 text-warn">{e.shooting_plan.safety}</div>
            </div>
          ) : <span className="text-xs text-muted">Plan is prepared within 10 days of the event.</span>}
        </Card>
      ))}
    </Page>
  );
}
