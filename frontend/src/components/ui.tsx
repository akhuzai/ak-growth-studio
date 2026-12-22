import { Component, useEffect, useRef, useState, type ReactNode } from "react";
import { Info, Loader2, X } from "lucide-react";
import { fmt } from "../api";
import { useI18n } from "../i18n";

/* v3 "Pit wall" components. Same props as before, so every page picks up the new look. */

export function Page({ title, subtitle, actions, children }: { title: string; subtitle?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  return (
    <div className="mx-auto w-full max-w-[1440px] px-4 py-5 md:px-7 md:py-7">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-[24px] font-semibold leading-snug tracking-[-0.02em] md:text-[30px]">{title}</h1>
          {subtitle && <p className="mt-1 max-w-[72ch] text-[13.5px] text-muted">{subtitle}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
      <div className="space-y-5">{children}</div>
    </div>
  );
}

export function Card({ title, right, children, className = "", pad = true }: { title?: ReactNode; right?: ReactNode; children: ReactNode; className?: string; pad?: boolean }) {
  return (
    <section className={`card ${className}`}>
      {(title || right) && (
        <header className="flex items-center justify-between gap-2 px-5 pt-4 pb-3">
          <h2 className="text-[14px] font-semibold">{title}</h2>
          {right}
        </header>
      )}
      <div className={pad ? (title || right ? "px-5 pb-5" : "p-5") : ""}>{children}</div>
    </section>
  );
}

/** A heading for a group of content without a box around it. */
export function Section({ title, right, children, hint }: { title: ReactNode; right?: ReactNode; children: ReactNode; hint?: ReactNode }) {
  return (
    <section>
      <div className="mb-2.5 flex flex-wrap items-baseline justify-between gap-2">
        <div><h2 className="text-[15px] font-semibold">{title}</h2>{hint && <p className="text-[12.5px] text-muted">{hint}</p>}</div>
        {right}
      </div>
      {children}
    </section>
  );
}

export function Stat({ label, value, sub, def, accent, digits = 0 }: { label: string; value: number | null | undefined | string; sub?: ReactNode; def?: string; accent?: boolean; digits?: number }) {
  const v = typeof value === "string" ? value : fmt(value, digits);
  return (
    <div className={`card px-5 py-4 ${accent ? "glow" : ""}`}>
      <div className="flex items-center gap-1 text-[12.5px] text-muted">
        {label}
        {def && <span title={def} className="cursor-help"><Info size={12} /></span>}
      </div>
      <div className={`num mt-0.5 font-semibold ${String(v).length > 12 ? "text-[14px] leading-snug [overflow-wrap:anywhere]" : "text-[30px] leading-tight"} ${v === "N/A" ? "text-muted" : ""}`}><Flash v={v}><bdi>{v}</bdi></Flash></div>
      {sub && <div className="mt-0.5 text-[12px] text-muted">{sub}</div>}
    </div>
  );
}

/** Briefly highlights a value when it changes (live numbers). */
export function Flash({ v, children }: { v: unknown; children: ReactNode }) {
  const [k, setK] = useState(0);
  const prev = useRef(v);
  useEffect(() => { if (prev.current !== v) { prev.current = v; setK((x) => x + 1); } }, [v]);
  return <span key={k} className={k ? "flash rounded-sm" : ""}>{children}</span>;
}

const tones: Record<string, string> = {
  ok: "text-ok bg-ok/12", warn: "text-warn bg-warn/12", bad: "text-bad bg-bad/12", best: "text-best bg-best/14",
  accent: "text-fg bg-surface2 ring-1 ring-inset ring-line", muted: "text-muted bg-surface2",
};
export function Badge({ children, tone = "muted", title }: { children: ReactNode; tone?: keyof typeof tones | string; title?: string }) {
  return <span title={title} className={`inline-flex items-center gap-1 whitespace-nowrap rounded-md px-1.5 py-[1px] text-[11.5px] font-medium ${tones[tone] || tones.muted}`}>{children}</span>;
}

export const statusTone = (s?: string | null) =>
  ({ ok: "ok", done: "ok", liked: "ok", posted: "ok", authorized: "ok", analyzed: "ok", published: "ok", connected: "ok", approved: "ok",
     failed: "bad", unavailable: "bad", requires_reconnection: "bad", needs_reconnect: "bad", rejected: "bad", blocked: "warn", warn: "warn",
     queued: "accent", running: "accent", pending: "warn", requires_permission: "warn", requires_app_review: "warn", rate_limited: "warn",
     unverified: "warn", cancelled: "muted", skipped: "muted" } as Record<string, string>)[s || ""] || "muted";

/** A racing-flag state marker: green running, yellow waiting, red stopped, purple best. */
export function Flag({ state, label, pulse }: { state: "go" | "wait" | "stop" | "best" | "off"; label?: ReactNode; pulse?: boolean }) {
  const c = { go: "bg-ok", wait: "bg-warn", stop: "bg-bad", best: "bg-best", off: "bg-line" }[state];
  return (
    <span className="inline-flex items-center gap-1.5 text-[12.5px]">
      <span className={`inline-block h-2 w-2 rounded-full ${c} ${pulse ? "live-dot" : ""}`} />{label}
    </span>
  );
}

export function Button({ children, onClick, kind = "default", disabled, small, type = "button", title }: { children: ReactNode; onClick?: () => any; kind?: "default" | "primary" | "danger" | "ghost"; disabled?: boolean; small?: boolean; type?: "button" | "submit"; title?: string }) {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  // owner: "I press refresh and nothing shows - did it happen or not?" -> every button says how it went
  const [done, setDone] = useState<null | { ok: boolean; msg?: string }>(null);
  const cls = {
    default: "bg-surface2 hover:bg-line/70 border border-line",
    primary: "bg-ink text-on-ink hover:opacity-90",
    danger: "bg-bad text-white hover:opacity-90",
    ghost: "hover:bg-surface2 text-muted hover:text-fg",
  }[kind];
  return (
    <button type={type} title={title} disabled={disabled || busy}
      onClick={async () => {
        if (!onClick) return;
        setBusy(true); setDone(null);
        try { await onClick(); setDone({ ok: true }); }
        catch (e: any) { setDone({ ok: false, msg: String(e?.message || e) }); }
        finally { setBusy(false); setTimeout(() => setDone(null), 4000); }
      }}
      className={`relative inline-flex shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-[11px] font-medium transition-colors disabled:opacity-50 ${small ? "h-7 px-2.5 text-[12.5px]" : "h-9 px-3.5 text-[13.5px]"} ${cls}`}>
      {busy && <Loader2 size={14} className="spin" />}{children}
      {done && (
        <span dir="auto" title={done.msg}
          className={`absolute -bottom-6 start-0 z-40 whitespace-nowrap rounded-md px-1.5 py-0.5 text-[11px] font-normal ${done.ok ? "bg-ok text-white" : "bg-bad text-white"}`}>
          {done.ok ? `✓ ${t("Done")}` : `✗ ${(done.msg || t("Failed")).slice(0, 60)}`}
        </span>
      )}
    </button>
  );
}

export function Toggle({ on, onChange, label, disabled, big }: { on: boolean; onChange: (v: boolean) => any; label?: ReactNode; disabled?: boolean; big?: boolean }) {
  return (
    <label className={`inline-flex cursor-pointer items-center gap-2 ${disabled ? "opacity-50" : ""}`}>
      <button type="button" role="switch" aria-checked={on} disabled={disabled} onClick={() => onChange(!on)}
        className={`relative shrink-0 rounded-full transition-colors ${big ? "h-7 w-[52px]" : "h-5 w-9"} ${on ? "bg-ok" : "bg-line"}`}>
        <span className={`absolute top-0.5 rounded-full bg-white shadow-sm transition-all ${big ? "h-6 w-6" : "h-4 w-4"} ${on ? (big ? "start-[26px]" : "start-[18px]") : "start-0.5"}`} />
      </button>
      {label && <span className="text-[13.5px]">{label}</span>}
    </label>
  );
}

export function Loading() {
  const { t } = useI18n();
  return <div className="flex items-center gap-2 p-6 text-sm text-muted"><Loader2 className="spin" size={16} /> {t("Loading…")}</div>;
}
export function ErrorBox({ error }: { error: string | null }) {
  if (!error) return null;
  return <div className="rounded-lg border border-bad/40 bg-bad/10 px-3 py-2.5 text-sm text-bad" dir="auto">{error}</div>;
}
export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-[10px] border border-dashed border-line px-6 py-8 text-center text-sm text-muted">{children}</div>;
}

export function Drawer({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title?: ReactNode; children: ReactNode; wide?: boolean }) {
  useEffect(() => {
    if (!open) return;
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/55" onClick={onClose}>
      <div className={`h-full w-full ${wide ? "max-w-3xl" : "max-w-2xl"} overflow-y-auto border-s border-line bg-bg px-4 py-5 md:px-6`} onClick={(e) => e.stopPropagation()}>
        <div className="mb-4 flex items-center justify-between gap-3">
          <h3 className="text-[17px] font-semibold">{title}</h3>
          <button onClick={onClose} className="rounded-lg p-1.5 text-muted hover:bg-surface2 hover:text-fg" aria-label="Close"><X size={18} /></button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function Table({ cols, rows, empty = "Nothing yet" }: { cols: { key: string; label: ReactNode; render?: (r: any) => ReactNode; className?: string }[]; rows: any[]; empty?: string }) {
  if (!rows?.length) return <Empty>{empty}</Empty>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-[13.5px]">
        <thead><tr className="border-b border-line text-[12px] text-muted">{cols.map((c) => <th key={c.key} className={`px-3 py-2 text-start font-medium ${c.className || ""}`}>{c.label}</th>)}</tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={r.id ?? i} className="border-b border-line/50 last:border-0 hover:bg-surface2/40">
              {cols.map((c) => <td key={c.key} className={`px-3 py-2 align-top ${c.className || ""}`}>{c.render ? c.render(r) : r[c.key] ?? "—"}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Tabs({ tabs, value, onChange }: { tabs: { key: string; label: ReactNode }[]; value: string; onChange: (k: string) => void }) {
  return (
    <div className="flex gap-0.5 overflow-x-auto rounded-[10px] border border-line bg-surface p-0.5">
      {tabs.map((t) => (
        <button key={t.key} onClick={() => onChange(t.key)}
          className={`whitespace-nowrap rounded-lg px-3 py-1.5 text-[13px] transition-colors ${value === t.key ? "bg-surface2 font-medium text-fg ring-1 ring-inset ring-line" : "text-muted hover:text-fg"}`}>{t.label}</button>
      ))}
    </div>
  );
}

export function Thumb({ src, alt = "", className = "" }: { src?: string | null; alt?: string; className?: string }) {
  const [bad, setBad] = useState(false);
  if (!src || bad) return <div className={`flex items-center justify-center bg-surface2 text-[10px] text-muted ${className}`}>—</div>;
  return <img src={src} alt={alt} loading="lazy" onError={() => setBad(true)} className={`bg-surface2 object-cover ${className}`} />;
}

export function Field({ label, hint, children }: { label: ReactNode; hint?: ReactNode; children: ReactNode }) {
  return (
    <label className="block space-y-1">
      <span className="text-[12.5px] font-medium text-muted">{label}</span>
      {children}
      {hint && <span className="block text-[11.5px] text-muted">{hint}</span>}
    </label>
  );
}

export function Copy({ text }: { text: string }) {
  const [ok, setOk] = useState(false);
  const { t } = useI18n();
  return <Button small onClick={async () => { try { await navigator.clipboard.writeText(text); } catch {
    const a = document.createElement("textarea"); a.value = text; document.body.appendChild(a); a.select(); document.execCommand("copy"); a.remove();
  } setOk(true); setTimeout(() => setOk(false), 1500); }}>{t(ok ? "Copied" : "Copy")}</Button>;
}

export function JsonView({ value }: { value: unknown }) {
  return <pre className="max-h-80 overflow-auto rounded-lg bg-surface2 p-3 text-[11.5px] leading-relaxed text-muted" dir="ltr">{JSON.stringify(value, null, 2)}</pre>;
}

export class ErrorBoundary extends Component<{ children: ReactNode; resetKey?: string }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  componentDidCatch(error: Error) {
    // the service restarted (update approved) or a new interface was installed: come back by itself once it answers
    if (!/dynamically imported module|Importing a module script failed/i.test(String(error?.message))) return;
    let last = 0;
    try { last = Number(sessionStorage.getItem("akgs-reload") || 0); } catch { /* private mode */ }
    if (Date.now() - last < 60000) return;
    let left = 40;
    const wait = async () => {
      try {
        if ((await fetch("/api/auth/state", { cache: "no-store" })).ok) {
          try { sessionStorage.setItem("akgs-reload", String(Date.now())); } catch { /* private mode */ }
          window.location.reload();
          return;
        }
      } catch { /* still restarting */ }
      if (left-- > 0) window.setTimeout(wait, 1500);
    };
    void wait();
  }
  componentDidUpdate(prev: { resetKey?: string }) { if (prev.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: null }); }
  render() {
    if (this.state.error) return <div className="m-6 rounded-[10px] border border-bad/40 bg-bad/10 p-4 text-sm"><b>This page hit an error.</b> The rest of the app and all background agents keep running.<div className="mt-1 text-xs text-muted">{String(this.state.error.message)}</div></div>;
    return this.props.children;
  }
}

export function ProgressBar({ pct, step }: { pct: number; step?: string }) {
  return (
    <div className="mt-1">
      <div className="h-1.5 w-full overflow-hidden rounded bg-surface2"><div className="h-full bg-ok transition-all" style={{ width: `${Math.max(2, Math.min(100, pct))}%` }} /></div>
      <div className="mt-0.5 text-[10.5px] text-muted" dir="auto">{pct}%{step ? ` - ${step}` : ""}</div>
    </div>
  );
}

/** Horizontal split bar (e.g. comment mood). Parts with value 0 are hidden. */
export function Meter({ parts, height = 8 }: { parts: { value: number; tone: "ok" | "warn" | "bad" | "best" | "muted"; label?: string }[]; height?: number }) {
  const total = parts.reduce((a, p) => a + (p.value || 0), 0) || 1;
  const bg = { ok: "bg-ok", warn: "bg-warn", bad: "bg-bad", best: "bg-best", muted: "bg-line" };
  return (
    <div className="flex w-full overflow-hidden rounded-full bg-surface2" style={{ height }}>
      {parts.filter((p) => p.value > 0).map((p, i) => (
        <div key={i} title={`${p.label || ""} ${p.value}`} className={`${bg[p.tone]} h-full transition-all`} style={{ width: `${(100 * p.value) / total}%` }} />
      ))}
    </div>
  );
}

/**
 * Rev counter: a 270° gauge with tick marks and an optional redline zone.
 * value/max fill the arc; `redline` (0..1) marks where the red zone starts.
 */
export function Gauge({ value, max, label, main, sub, foot, redline, active, tone = "ok" }: {
  value: number; max: number; label: ReactNode; main: ReactNode; sub?: ReactNode; foot?: ReactNode; redline?: number; active?: boolean;
  tone?: "ok" | "warn" | "bad" | "best";
}) {
  const R = 78, CX = 100, CY = 100, SWEEP = 270, START = 135; // degrees, clockwise from +x
  const frac = Math.max(0, Math.min(1, max > 0 ? value / max : 0));
  const len = (2 * Math.PI * R * SWEEP) / 360;
  const pt = (deg: number, r: number) => [CX + r * Math.cos((deg * Math.PI) / 180), CY + r * Math.sin((deg * Math.PI) / 180)];
  const arc = (from: number, to: number, r: number) => {
    const [x1, y1] = pt(from, r), [x2, y2] = pt(to, r);
    return `M ${x1} ${y1} A ${r} ${r} 0 ${to - from > 180 ? 1 : 0} 1 ${x2} ${y2}`;
  };
  const inRed = redline != null && frac >= redline;
  const color = inRed ? "var(--bad)" : `var(--${tone})`;
  const ticks = Array.from({ length: 28 }, (_, i) => START + (SWEEP * i) / 27);
  return (
    <div className="relative mx-auto aspect-square w-full max-w-[230px]">
      <svg viewBox="0 0 200 200" className="h-full w-full" aria-hidden>
        {ticks.map((d, i) => {
          const major = i % 3 === 0;
          const [x1, y1] = pt(d, major ? 92 : 94), [x2, y2] = pt(d, 98);
          const red = redline != null && (d - START) / SWEEP >= redline;
          return <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} strokeWidth={major ? 1.6 : 1} stroke={red ? "var(--bad)" : "var(--line)"} />;
        })}
        <path d={arc(START, START + SWEEP, R)} fill="none" stroke="var(--surface2)" strokeWidth={12} strokeLinecap="round" />
        {redline != null && <path d={arc(START + SWEEP * redline, START + SWEEP, R)} fill="none" stroke="var(--bad)" strokeOpacity={0.22} strokeWidth={12} />}
        <path d={arc(START, START + SWEEP, R)} fill="none" stroke={color} strokeWidth={12} strokeLinecap="round"
          strokeDasharray={len} strokeDashoffset={len * (1 - frac)} className="gauge-arc" />
        <g className="gauge-needle" style={{ transform: `rotate(${START + SWEEP * frac}deg)`, transformOrigin: "100px 100px" }}>
          <line x1={100 + 52} y1={100} x2={100 + 70} y2={100} stroke="var(--fg)" strokeWidth={2.2} strokeLinecap="round" />
        </g>
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center pt-1 text-center">
        <span className="text-[12px] text-muted">{label}</span>
        <span className="num text-[31px] font-semibold leading-none"><Flash v={String(main)}><bdi>{main}</bdi></Flash></span>
        {sub && <span className="mt-1 text-[12px] text-muted">{sub}</span>}
      </div>
      <div className="absolute inset-x-0 bottom-[6%] flex items-center justify-center gap-1.5 text-[12px]">
        {active !== undefined && <span className={`h-1.5 w-1.5 rounded-full ${active ? "live-dot bg-ok" : "bg-line"}`} />}
        {foot}
      </div>
    </div>
  );
}

export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="num rounded border border-line bg-surface2 px-1 text-[11px] text-muted">{children}</kbd>;
}
