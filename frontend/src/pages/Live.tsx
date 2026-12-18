import { useEffect, useRef, useState } from "react";
import { useApi } from "../api";
import { Badge, Card, Page } from "../components/ui";

const n = (v: any) => (v == null ? "–" : Number(v).toLocaleString("en"));
const hrs = (h: number | null | undefined) => {
  if (h == null) return "–";
  if (h < 1) return `${Math.max(1, Math.round(h * 60))} min · دقيقة`;
  if (h < 48) return `${h.toFixed(1)} h · ساعة`;
  return `${(h / 24).toFixed(1)} days · يوم`;
};

// A number that counts up or down smoothly to its new value, so the page visibly moves.
function Count({ value }: { value: number | null | undefined }) {
  const [shown, setShown] = useState<number>(value ?? 0);
  const from = useRef(shown);
  useEffect(() => {
    if (value == null) return;
    const start = from.current, t0 = performance.now(), dur = 1200;
    let raf = 0;
    const step = (t: number) => {
      const k = Math.min(1, (t - t0) / dur);
      const v = Math.round(start + (value - start) * (1 - Math.pow(1 - k, 3)));
      setShown(v); from.current = v;
      if (k < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [value]);
  return <>{n(shown)}</>;
}

function Big({ label, value, note, tone }: { label: string; value: number | null | undefined; note: string; tone?: string }) {
  return (
    <div className={`card p-4 ${tone === "accent" ? "glow" : ""}`}>
      <div className="text-xs text-muted">{label}</div>
      <div className="mt-1 text-3xl font-semibold tabular-nums"><Count value={value} /></div>
      <div className="mt-2 text-xs leading-relaxed text-muted">{note}</div>
    </div>
  );
}

function Bar({ pct }: { pct: number }) {
  return (
    <div className="h-3 w-full overflow-hidden rounded-full bg-black/30">
      <div className="h-full rounded-full bg-accent transition-all duration-1000" style={{ width: `${Math.max(0.5, Math.min(100, pct))}%` }} />
    </div>
  );
}

export default function Live() {
  const p = useApi<any>("/api/comments/progress", [], 5000);
  const s = useApi<any>("/api/comments/stats", [], 5000);
  const h = useApi<any>("/api/health", [], 30000);
  const L = p.data?.like, R = p.data?.reply, st = s.data;
  const likePct = L && L.done_total + L.queued > 0 ? (L.done_total / (L.done_total + L.queued)) * 100 : 100;
  const replyPct = R && R.done_total + R.queued > 0 ? (R.done_total / (R.done_total + R.queued)) * 100 : 100;
  const problems = h.data?.verified_problems?.length ?? 0;
  return (
    <Page title="Live Dashboard · لوحة مباشرة" subtitle="Updates every 5 seconds. Everything here is read from the app's own records. · تتحدث كل ٥ ثواني وكل الأرقام من سجلات البرنامج نفسه">
      <div className="space-y-4">
        <Card title="Likes · اللايكات" right={<Badge tone={L?.failed_1h ? "bad" : "ok"}>{L?.failed_1h ? `${L.failed_1h} failed this hour` : "no failures this hour"}</Badge>}>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Big label="Waiting · باقي" value={L?.queued} tone="accent" note="Likes still in the queue. This number goes down while the app works. · لايكات ما انعطت للحين" />
            <Big label="Done, total · انعطى كله" value={L?.done_total} note="Every like the app has sent since it started. · كل اللايكات من بداية البرنامج" />
            <Big label="Last hour · آخر ساعة" value={L?.done_1h} note="Likes sent in the past 60 minutes. · اللي انرسل بآخر ٦٠ دقيقة" />
            <Big label="Speed now · السرعة الحين" value={L?.rate_per_hour} note={`Likes per hour right now (limit ${n(L?.limit_per_hour)}/h). · لايك بالساعة، والحد ${n(L?.limit_per_hour)}`} />
          </div>
          <div className="mt-4">
            <div className="mb-1 flex justify-between text-xs text-muted"><span>Progress of the whole batch · تقدم الدفعة كلها</span><span>{likePct.toFixed(1)}%</span></div>
            <Bar pct={likePct} />
            <div className="mt-2 text-sm">Time left, roughly · الوقت المتبقي تقريباً: <b>{hrs(L?.eta_hours)}</b>
              <span className="ms-2 text-xs text-muted">(waiting ÷ current speed; it changes if the speed changes · المتبقي ÷ السرعة الحالية)</span></div>
          </div>
        </Card>

        <Card title="Replies · الردود">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Big label="Waiting · باقي" value={R?.queued} tone="accent" note="Replies in the queue. · ردود تنتظر" />
            <Big label="Sent, total · انرسل كله" value={R?.done_total} note="Every reply sent so far. · كل الردود المرسلة" />
            <Big label="Last hour · آخر ساعة" value={R?.done_1h} note="Replies sent in the past 60 minutes. · آخر ٦٠ دقيقة" />
            <Big label="Speed now · السرعة" value={R?.rate_per_hour} note={`Replies per hour (limit ${n(R?.limit_per_hour)}/h). · رد بالساعة`} />
          </div>
          <div className="mt-4"><Bar pct={replyPct} /></div>
          <div className="mt-2 text-xs text-muted">Without Anthropic credit the app sends emoji replies only; it does not write words. · بدون رصيد Anthropic يرد بإيموجي بس</div>
        </Card>

        <Card title="Comments overview · نظرة على الكومنتات">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Big label="Received 24h · وصلت" value={st?.last_24h?.received} note="New comments from people in the last day. · كومنتات جديدة" />
            <Big label="Needs you · تحتاجك" value={st?.needs_attention} tone="accent" note="Comments the app left for you to decide. · ينتظرون قرارك" />
            <Big label="Questions · أسئلة" value={st?.counts?.questions} note="Comments that ask something. · كومنتات فيها سؤال" />
            <Big label="Failed 24h · فشلت" value={st?.failed_24h} note="Actions that Instagram refused or that errored. · عمليات فشلت" />
          </div>
        </Card>

        <Card title="App health · صحة البرنامج">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <Badge tone={problems ? "bad" : "ok"}>{problems ? `${problems} verified problems` : "No verified problems · ما فيه مشاكل مؤكدة"}</Badge>
            <span className="text-xs text-muted">From the Account Health check. Open that page for details. · من صفحة Account Health</span>
          </div>
        </Card>
      </div>
    </Page>
  );
}
