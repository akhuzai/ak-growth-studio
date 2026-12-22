import { useState } from "react";
import { NavLink } from "react-router-dom";
import { RefreshCw } from "lucide-react";
import { post, useApi } from "../api";
import { Badge, Button, Card, Flag, Flash, Gauge, Meter, Page, Thumb } from "../components/ui";
import { useI18n } from "../i18n";
import { LikeGuardBanner, LikeGuardLine } from "../components/LikeGuard";

const n = (v: any) => (v == null ? "–" : Number(v).toLocaleString("en"));
const bhTime = (ts?: string) => (ts ? new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(ts) ? ts : ts + "Z").toLocaleTimeString("en-GB", { timeZone: "Asia/Bahrain", hour: "2-digit", minute: "2-digit", second: "2-digit" }) : "");

function useAgo() {
  const { t } = useI18n();
  return (ts?: string | null) => {
    if (!ts) return "–";
    const s = Math.max(0, Math.round((Date.now() - new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(ts) ? ts : ts + "Z").getTime()) / 1000));
    return s < 60 ? t("{n}s ago").replace("{n}", String(s)) : s < 3600 ? t("{n}m ago").replace("{n}", String(Math.round(s / 60)))
      : t("{n}h ago").replace("{n}", String(Math.round(s / 3600)));
  };
}

function hours(h: number | null | undefined, t: (s: string) => string) {
  if (h == null) return "–";
  if (h < 1) return t("{n} min").replace("{n}", String(Math.max(1, Math.round(h * 60))));
  if (h < 48) return t("{n} h").replace("{n}", h.toFixed(1));
  return t("{n} days").replace("{n}", (h / 24).toFixed(1));
}

const Row = ({ k, v, tone }: { k: string; v: any; tone?: string }) => (
  <div className="flex items-baseline justify-between gap-2 py-[3px] text-[13px]">
    <span className="text-muted">{k}</span><b className={`num text-[15px] font-semibold ${tone || ""}`}><Flash v={v}><bdi>{v}</bdi></Flash></b>
  </div>
);

function QueueGauge({ title, P, verb }: { title: string; P: any; verb: string }) {
  const { t } = useI18n();
  const total = P ? P.done_total + P.queued : 0;
  const pct = total > 0 ? (100 * P.done_total) / total : 100;
  const leftPct = 100 - pct;
  return (
    <Card title={title} right={P?.failed_1h ? <Badge tone="bad">{t("{n} failed this hour").replace("{n}", n(P.failed_1h))}</Badge> : null}>
      <Gauge value={total > 0 ? P.done_total : 1} max={Math.max(1, total)} label={t(verb)} main={`${pct === 100 ? 100 : pct.toFixed(1)}%`}
        sub={t("{n} left").replace("{n}", n(P?.queued))} foot={<span className="text-muted">{t("{p}% left").replace("{p}", leftPct.toFixed(1))}</span>}
        active={!!P?.queued && !!P?.done_10m} />
      <div className="mt-1 border-t border-line pt-2">
        <Row k={t("Waiting")} v={n(P?.queued)} />
        <Row k={t("Last hour")} v={n(P?.done_1h)} />
        <Row k={t("Time left")} v={hours(P?.eta_hours, t)} />
      </div>
    </Card>
  );
}

function Latest({ title, path, empty, render }: { title: string; path: string; empty: string; render: (c: any) => any }) {
  const { t } = useI18n();
  const q = useApi<any>(path, [], 3000);
  return (
    <Card title={title} right={<button onClick={q.reload} className="rounded-md p-1 text-muted hover:bg-surface2 hover:text-fg" aria-label={t("Refresh")}><RefreshCw size={14} className={q.loading ? "spin" : ""} /></button>}>
      <div className="divide-y divide-line/60">
        {(q.data?.items || []).slice(0, 5).map((c: any) => (
          <NavLink key={c.id} to={`/comments?c=${c.id}`} className="flex items-center gap-2.5 py-2 hover:bg-surface2/40">
            <Thumb src={c.media?.thumb} className="h-9 w-6 shrink-0 rounded" />
            <div className="min-w-0 flex-1">{render(c)}</div>
          </NavLink>
        ))}
        {q.data && !q.data.items?.length && <div className="py-4 text-center text-[13px] text-muted">{empty}</div>}
      </div>
    </Card>
  );
}

export default function Live() {
  const { t } = useI18n();
  const ago = useAgo();
  const p = useApi<any>("/api/comments/progress", [], 500);
  const s = useApi<any>("/api/comments/stats", [], 1000);
  const u = useApi<any>("/api/last-update", [], 1000);
  const g = useApi<any>("/api/activity?limit=40", [], 1000);
  const h = useApi<any>("/api/health", [], 30000);
  const pulse = useApi<any>("/api/brain/pulse", [], 20000);
  const ov = useApi<any>("/api/brain/overview", [], 60000);
  const [msg, setMsg] = useState("");
  const L = p.data?.like, R = p.data?.reply, st = s.data, lu = u.data, pu = pulse.data, pace = ov.data?.pacing;
  const limit = L?.limit_per_hour || 0;
  const scale = Math.max(1, limit * 1.25, L?.rate_per_hour || 0);
  const problems = h.data?.verified_problems?.length ?? 0;
  const stale = (ts?: string | null) => !!ts && Date.now() - new Date(ts).getTime() > 1800000;
  const tile = (label: string, value: any, sub: string, state: "go" | "wait" | "stop" | "off", busy?: boolean) => (
    <div className="card px-3.5 py-3">
      <div className="flex items-center justify-between gap-2 text-[12.5px] text-muted">
        <span>{label}</span>{busy ? <RefreshCw size={12} className="spin text-ok" /> : <Flag state={state} />}
      </div>
      <div className="num mt-0.5 text-[26px] font-semibold leading-tight"><Flash v={value}>{value}</Flash></div>
      <div className="text-[12px] text-muted">{sub}</div>
    </div>
  );
  const mood = pu?.mood_24h || {};
  return (
    <Page title={t("Live")} subtitle={t("Everything the app is doing right now, updated twice a second from its own records.")}
      actions={<div className="flex items-center gap-3">
        {msg && <span className="text-[12.5px] text-muted">{msg}</span>}
        <Button kind="primary" onClick={async () => { const r = await post("/api/refresh-all"); setMsg(t("Checking now: {n} jobs").replace("{n}", String((r.queued?.length || 0) + (r.already_running?.length || 0)))); }}>
          <RefreshCw size={14} /> {t("Refresh now")}
        </Button>
      </div>}>
      <LikeGuardBanner g={p.data?.like_guard} onChange={p.reload} />
      <div className="grid gap-4 md:grid-cols-3">
        <QueueGauge title={t("Likes")} P={L} verb="done" />
        <QueueGauge title={t("Replies")} P={R} verb="sent" />
        <Card title={t("Like speed")} right={p.data?.like_guard?.stopped ? <Badge tone="bad">{t("stopped")}</Badge> : pace?.learned_pace ? <Badge tone="warn">{t("slowed after a block")}</Badge> : pace?.enabled ? <Badge tone="ok">{t("smart pacing")}</Badge> : null}>
          <Gauge value={L?.rate_per_hour || 0} max={scale} redline={limit ? limit / scale : undefined} label={t("per hour")}
            main={n(L?.rate_per_hour)} sub={t("limit {n}/h").replace("{n}", n(limit))}
            foot={<span className="text-muted">{limit ? `${Math.round((100 * (L?.rate_per_hour || 0)) / limit)}% ${t("of limit")}` : ""}</span>}
            active={!!L?.done_10m} tone="ok" />
          <div className="mt-1 border-t border-line pt-2">
            <Row k={t("One like every")} v={pace ? `${pace.spacing_seconds}s` : "–"} />
            <Row k={t("Daily cap")} v={n(pace?.per_day)} />
            <Row k={t("Failed this hour")} v={n(L?.failed_1h)} tone={L?.failed_1h ? "text-bad" : ""} />
          </div>
          <div className="mt-2 border-t border-line pt-2"><LikeGuardLine g={p.data?.like_guard} onChange={p.reload} /></div>
        </Card>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {tile(t("New comments 24h"), n(st?.last_24h?.received), t("checked {a}").replace("{a}", ago(lu?.comments?.at)), stale(lu?.comments?.at) ? "wait" : "go", lu?.comments?.busy)}
        {tile(t("Likes sent 24h"), n(st?.last_24h?.liked), t("last like {a}").replace("{a}", ago(lu?.last_like_at)), stale(lu?.last_like_at) ? "wait" : "go", lu?.likes_replies?.busy)}
        {tile(t("Replies sent 24h"), n(st?.last_24h?.replied), t("last reply {a}").replace("{a}", ago(lu?.last_reply_at)), stale(lu?.last_reply_at) ? "wait" : "go", lu?.likes_replies?.busy)}
        {tile(t("Posts checked"), ago(lu?.posts?.at), lu?.posts?.busy ? t("checking now") : t("since the last check"), stale(lu?.posts?.at) ? "wait" : "go", lu?.posts?.busy)}
        {tile(t("Needs you"), n(st?.needs_attention), t("left for you to decide"), st?.needs_attention ? "wait" : "off")}
        {tile(t("App health"), problems ? t("{n} problems").replace("{n}", String(problems)) : t("OK"), t("Account health check"), problems ? "stop" : "go")}
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Latest title={t("Newest comments")} path="/api/comments?limit=6&live_only=true" empty={t("No new comments yet")}
          render={(c) => <><div className="truncate text-[13.5px]" dir="auto">{c.text || "GIF"}</div><div className="truncate text-[12px] text-muted"><bdi>@{c.username}</bdi> - {ago(c.timestamp || c.received_at)}</div></>} />
        <Latest title={t("Newest replies")} path="/api/comments?limit=6&filter=replied" empty={t("No replies yet")}
          render={(c) => <><div className="truncate text-[13.5px]" dir="auto">{c.ai_reply_text || "–"}</div><div className="truncate text-[12px] text-muted" dir="auto"><bdi>@{c.username}</bdi>: {c.text}</div></>} />
        <Latest title={t("Newest likes")} path="/api/comments?limit=6&filter=liked" empty={t("No likes yet")}
          render={(c) => <><div className="truncate text-[13.5px]" dir="auto">{c.text || "GIF"}</div><div className="truncate text-[12px] text-muted"><bdi>@{c.username}</bdi> - {ago(c.handled_at || c.timestamp)}</div></>} />
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2" title={t("Live log")} right={<Flag state="go" pulse label={<span className="text-muted">{t("newest first")}</span>} />}>
          <div className="max-h-[460px] overflow-y-auto">
            {(g.data?.items || []).map((x: any) => (
              <div key={x.id} className="flex items-start gap-3 border-t border-line/50 py-1.5 text-[13px] first:border-0">
                <span className="num w-[64px] shrink-0 text-muted">{bhTime(x.ts)}</span>
                <span className="mt-[7px]"><Flag state={x.status === "ok" ? "go" : x.status === "failed" ? "stop" : x.status === "warn" ? "wait" : "off"} /></span>
                <span className="min-w-0 flex-1" dir="auto">{String(x.task || "")}{x.result ? <span className="text-muted"> - {String(x.result).slice(0, 120)}</span> : null}</span>
                <span className="hidden shrink-0 text-[12px] text-muted md:inline">{x.agent}</span>
              </div>
            ))}
          </div>
        </Card>
        <Card title={t("Account pulse")} right={<NavLink to="/brain" className="text-[12.5px] text-muted hover:text-fg">{t("Open the brain")}</NavLink>}>
          {!pu ? <div className="text-[13px] text-muted">{t("Loading…")}</div> : (
            <div className="space-y-4">
              <div>
                <div className="flex items-baseline justify-between">
                  <span className="text-[12.5px] text-muted">{t("Comments in 24 h")}</span>
                  {pu.change_pct != null && <Badge tone={pu.change_pct >= 0 ? "ok" : "warn"}>{pu.change_pct >= 0 ? "+" : ""}{pu.change_pct}%</Badge>}
                </div>
                <div className="num text-[30px] font-semibold leading-tight">{n(pu.comments_24h)}</div>
                <div className="text-[12px] text-muted">{t("{n} new people today").replace("{n}", n(pu.new_people_24h))}</div>
              </div>
              <div>
                <div className="mb-1.5 text-[12.5px] text-muted">{t("Mood")}</div>
                <Meter parts={[{ value: mood.positive || 0, tone: "ok", label: t("positive") }, { value: (mood.neutral || 0) + (mood.mixed || 0), tone: "muted", label: t("neutral") }, { value: mood.negative || 0, tone: "bad", label: t("negative") }]} />
                <div className="mt-1 flex justify-between text-[12px] text-muted">
                  <span className="text-ok">{n(mood.positive || 0)} {t("positive")}</span><span className="text-bad">{n(mood.negative || 0)} {t("negative")}</span>
                </div>
              </div>
              {!!pu.negative_spikes?.length && pu.negative_spikes.map((x: any) => (
                <div key={x.media_id} className="rounded-lg border border-bad/40 bg-bad/8 p-2.5 text-[12.5px]">
                  <div className="font-medium text-bad">{t("Many negative comments on one post")}</div>
                  <div className="truncate text-muted" dir="auto">{x.caption || "–"}</div>
                  {x.replies_paused_until && <div className="text-muted">{t("Automatic replies there are paused for now")}</div>}
                </div>
              ))}
              <div>
                <div className="mb-1 text-[12.5px] text-muted">{t("Busiest posts")}</div>
                {(pu.busiest_posts || []).slice(0, 4).map((x: any) => (
                  <div key={x.media_id} className="flex items-center gap-2 py-1">
                    <Thumb src={x.thumbnail_url} className="h-8 w-6 shrink-0 rounded" />
                    <span className="min-w-0 flex-1 truncate text-[13px]" dir="auto">{x.caption || "–"}</span>
                    {x.hot && <Badge tone="best">{t("taking off")}</Badge>}
                    <span className="num text-[14px] font-semibold">{n(x.c24h)}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </Card>
      </div>
    </Page>
  );
}
