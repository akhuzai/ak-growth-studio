import { bh, post, useApi } from "../api";
import { Badge, Button, Empty, Loading, Page } from "../components/ui";

export default function Notifications() {
  const { data, loading, reload } = useApi<any[]>("/api/notifications");
  return (
    <Page title="Notifications" subtitle="Only things that genuinely need you, deduplicated." actions={<Button onClick={async () => { await post("/api/notifications/read-all"); reload(); }}>Mark all read</Button>}>
      {loading ? <Loading /> : !data?.length ? <Empty>Nothing to report.</Empty> : data.map((n) => (
        <div key={n.id} className={`card flex items-start justify-between gap-3 p-3 ${n.read ? "opacity-60" : ""}`}>
          <div><div className="flex items-center gap-2 text-sm font-medium"><Badge tone={n.level === "action" ? "accent" : n.level === "warning" ? "warn" : n.level === "critical" ? "bad" : "muted"}>{n.level}</Badge>{n.title}</div>
            {n.body && <div className="mt-1 text-xs text-muted" dir="auto">{n.body}</div>}<div className="text-[10px] text-muted">{bh(n.ts)}</div></div>
          {!n.read && <Button small kind="ghost" onClick={async () => { await post(`/api/notifications/${n.id}/read`); reload(); }}>Done</Button>}
        </div>
      ))}
    </Page>
  );
}
