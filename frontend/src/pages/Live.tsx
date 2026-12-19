import { useEffect, useRef, useState } from "react";
import { post, useApi } from "../api";
import { Badge, Card, Page } from "../components/ui";

const n = (v: any) => (v == null ? "–" : Number(v).toLocaleString("en"));
const hrs = (h: number | null | undefined) => {
  if (h == null) return "–";
  if (h < 1) return `${Math.max(1, Math.round(h * 60))} min · د`;
  if (h < 48) return `${h.toFixed(1)} h · س`;
  return `${(h / 24).toFixed(1)} d · يوم`;
};
const ago = (t?: string | null) => {
  if (!t) return "–";
  const s = Math.max(0, Math.round((Date.now() - new Date(t).getTime()) / 1000));
  return s < 60 ? `${s}s · ث` : s < 3600 ? `${Math.round(s / 60)}m · د` : `${Math.round(s / 3600)}h · س`;
};
const bhTime = (ts: string) => new Date(ts.includes("Z") ? ts : ts + "Z").toLocaleTimeString("en-GB", { timeZone: "Asia/Bahrain" });

// Number that flashes green when it changes.
function Flash({ v, children }: { v: any; children: any }) {
  const [on, setOn] = useState(false);
  const prev = useRef(v);
  useEffect(() => {
    if (prev.current !== v) { prev.current = v; setOn(true); const t = setTimeout(() => setOn(false), 900); return () => clearTimeout(t); }
  }, [v]);
  return <span className={on ? "text-emerald-400 transition-colors" : "transition-colors"}>{children}</span>;
}

function Ring({ pct, active, big, small, left }: { pct: number; active: boolean; big: string; small: string; left: string }) {
  const C = 263.9;
  const off = C * (1 - Math.max(0, Math.min(100, pct)) / 100);
  return (
    <div className="relative mx-auto h-[170px] w-[170px]">
      <svg viewBox="0 0 100 100" className="h-full w-full -rotate-90">
        <circle cx="50" cy="50" r="42" fill="none" strokeWidth="8" stroke="rgba(255,255,255,.08)" />
        <circle cx="50" cy="50" r="42" fill="none" strokeWidth="8" stroke="#e0414f" strokeLinecap="round" strokeDasharray={C} strokeDashoffset={off} style={{ transition: "stroke-dashoffset .8s" }} />
        {active && <circle cx="50" cy="50" r="47" fill="none" strokeWidth="1.5" stroke="#4ade80" strokeDasharray="20 276" style={{ transformOrigin: "50% 50%", animation: "livespin 1.6s linear infinite" }} />}
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <b className="text-3xl tabular-nums"><Flash v={big}>{big}</Flash></b>
        <span className="text-[11px] text-muted">{small}</span>
        <span className="mt-1 text-[11px]">{left}</span>
      </div>
    </div>
  );
}

const Row = ({ k, v }: { k: string; v: any }) => <div className="flex justify-between py-0.5 text-[13px]"><span className="text-muted">{k}</span><b className="tabular-nums"><Flash v={v}>{v}</Flash></b></div>;

function Tile({ title, value, sub, busy, old }: { title: string; value: any; sub: string; busy?: boolean; old?: boolean }) {
  return (
    <div className="card p-3">
      <div className="flex items-center gap-2 text-[13px] text-muted">
        <span className={busy ? "h-2.5 w-2.5 rounded-full border-2 border-emerald-400 border-t-transparent" : `h-2.5 w-2.5 rounded-full ${old ? "bg-amber-400" : "bg-emerald-400"}`} style={busy ? { animation: "livespin .8s linear infinite" } : undefined} />
        {title}
      </div>
      <b className="mt-1 block text-2xl tabular-nums"><Flash v={value}>{value}</Flash></b>
      <div className="text-xs text-muted">{sub}</div>
    </div>
  );
}

export default function Live() {
  const p = useApi<any>("/api/comments/progress", [], 500);
  const s = useApi<any>("/api/comments/stats", [], 1000);
  const u = useApi<any>("/api/last-update", [], 1000);
  const g = useApi<any>("/api/activity?limit=30", [], 1000);
  const h = useApi<any>("/api/health", [], 30000);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const L = p.data?.like, R = p.data?.reply, st = s.data, lu = u.data;
  const pct = (P: any) => (P && P.done_total + P.queued > 0 ? (P.done_total / (P.done_total + P.queued)) * 100 : 100);
  const lp = pct(L), rp = pct(R);
  const used = L?.limit_per_hour ? (L.rate_per_hour / L.limit_per_hour) * 100 : 0;
  const problems = h.data?.verified_problems?.length ?? 0;
  const stale = (t?: string | null) => !!t && Date.now() - new Date(t).getTime() > 1800000;
  return (
    <Page title="Live Dashboard · لوحة مباشرة" subtitle="Updates about every half second, straight from the app's own records. · تتحدث أقل من ثانية"
      actions={<div className="text-end"><button className="btn-primary rounded-lg bg-accent px-4 py-2 text-sm text-white disabled:opacity-50" disabled={busy}
        onClick={async () => { setBusy(true); try { const r = await post("/api/refresh-all"); setMsg(`✓ checking now: ${(r.queued?.length || 0) + (r.already_running?.length || 0)} jobs · قاعد يفحص`); } catch (e: any) { setMsg(e.message); } setTimeout(() => setBusy(false), 3000); }}>Refresh now · رفرش الحين</button>
        <div className="mt-1 text-xs text-muted">{msg}</div></div>}>
      <style>{"@keyframes livespin{to{transform:rotate(360deg)}}"}</style>
      <div className="space-y-4">
        <div className="grid gap-3 md:grid-cols-3">
          <Card title="Likes · اللايكات">
            <Ring pct={lp} active={!!L?.queued} big={`${lp.toFixed(1)}%`} small="done · انعطى" left={`${n(L?.queued)} left · باقي (${(100 - lp).toFixed(1)}%)`} />
            <div className="mt-3"><Row k="Waiting · باقي" v={n(L?.queued)} /><Row k="Last hour · آخر ساعة" v={n(L?.done_1h)} /><Row k="Time left · الوقت المتبقي" v={hrs(L?.eta_hours)} /></div>
          </Card>
          <Card title="Replies · الردود">
            <Ring pct={rp} active={!!R?.queued} big={`${rp.toFixed(1)}%`} small="sent · انرسل" left={`${n(R?.queued)} left · باقي (${(100 - rp).toFixed(1)}%)`} />
            <div className="mt-3"><Row k="Waiting · باقي" v={n(R?.queued)} /><Row k="Last hour · آخر ساعة" v={n(R?.done_1h)} /><Row k="Time left · الوقت المتبقي" v={hrs(R?.eta_hours)} /></div>
          </Card>
          <Card title="Like speed · سرعة اللايكات">
            <Ring pct={used} active={!!L?.rate_per_hour} big={n(L?.rate_per_hour)} small="per hour · بالساعة" left={`${Math.round(used)}% of limit · من الحد`} />
            <div className="mt-3"><Row k="Limit · الحد" v={n(L?.limit_per_hour)} /><Row k="Used · المستخدم" v={`${Math.round(used)}%`} /><Row k="Failed this hour · فشلت" v={n(L?.failed_1h)} /></div>
          </Card>
        </div>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
          <Tile title="Checks comments · يفحص الكومنتات" value={n(st?.last_24h?.received)} sub={`checked ${ago(lu?.comments?.at)} ago · new in 24h`} busy={lu?.comments?.busy} old={stale(lu?.comments?.at)} />
          <Tile title="New likes sent · لايكات" value={n(st?.last_24h?.liked)} sub={`last like ${ago(lu?.last_like_at)} ago`} busy={lu?.likes_replies?.busy} old={stale(lu?.last_like_at)} />
          <Tile title="Replies sent · ردود" value={n(st?.last_24h?.replied)} sub={`last reply ${ago(lu?.last_reply_at)} ago`} busy={lu?.likes_replies?.busy} old={stale(lu?.last_reply_at)} />
          <Tile title="Checks posts · يفحص البوستات" value={ago(lu?.posts?.at)} sub={lu?.posts?.busy ? "checking now… · يفحص الحين" : "since the last check · من آخر فحص"} busy={lu?.posts?.busy} old={stale(lu?.posts?.at)} />
          <Tile title="Needs you · تحتاجك" value={n(st?.needs_attention)} sub="Left for you to decide · ينتظر قرارك" />
          <Tile title="App health · الصحة" value={problems ? `${problems} problems` : "OK · سليم"} sub="Account Health check" old={!!problems} />
        </div>
        <Card title="Log · السجل" right={<Badge>newest first · الأحدث فوق</Badge>}>
          <div className="font-mono text-[12.5px]">
            {(g.data?.items || []).map((x: any) => (
              <div key={x.id} className="flex gap-3 border-t border-line/50 py-1 first:border-0">
                <span className="whitespace-nowrap text-muted">{bhTime(x.ts)}</span>
                <span className={x.status === "ok" ? "text-emerald-400" : x.status === "failed" ? "text-red-400" : ""}>{x.status}</span>
                <span>{String(x.task || "")}</span>
                <span className="ms-auto whitespace-nowrap text-muted">{x.agent}</span>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </Page>
  );
}
