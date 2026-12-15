import { Component, useState, type ReactNode } from "react";
import { Info, Loader2, X } from "lucide-react";
import { fmt } from "../api";

export function Page({ title, subtitle, actions, children }: { title: string; subtitle?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  return (
    <div className="mx-auto w-full max-w-[1400px] p-4 md:p-6">
      <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight md:text-2xl">{title}</h1>
          {subtitle && <p className="mt-1 text-sm text-muted">{subtitle}</p>}
        </div>
        {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
      </div>
      <div className="space-y-4">{children}</div>
    </div>
  );
}

export function Card({ title, right, children, className = "", pad = true }: { title?: ReactNode; right?: ReactNode; children: ReactNode; className?: string; pad?: boolean }) {
  return (
    <section className={`card ${className}`}>
      {(title || right) && (
        <header className="flex items-center justify-between gap-2 border-b border-line px-4 py-3">
          <h2 className="text-sm font-semibold">{title}</h2>
          {right}
        </header>
      )}
      <div className={pad ? "p-4" : ""}>{children}</div>
    </section>
  );
}

export function Stat({ label, value, sub, def, accent, digits = 0 }: { label: string; value: number | null | undefined | string; sub?: ReactNode; def?: string; accent?: boolean; digits?: number }) {
  const v = typeof value === "string" ? value : fmt(value, digits);
  return (
    <div className={`card p-4 ${accent ? "glow" : ""}`}>
      <div className="flex items-center gap-1 text-xs text-muted">
        {label}
        {def && <span title={def} className="cursor-help"><Info size={12} /></span>}
      </div>
      <div className={`num mt-1 text-2xl font-semibold ${v === "N/A" ? "text-muted" : ""}`}>{v}</div>
      {sub && <div className="mt-1 text-xs text-muted">{sub}</div>}
    </div>
  );
}

const tones: Record<string, string> = {
  ok: "bg-ok/15 text-ok", warn: "bg-warn/15 text-warn", bad: "bg-bad/15 text-bad", accent: "bg-accent/15 text-accent2",
  muted: "bg-surface2 text-muted",
};
export function Badge({ children, tone = "muted", title }: { children: ReactNode; tone?: keyof typeof tones | string; title?: string }) {
  return <span title={title} className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${tones[tone] || tones.muted}`}>{children}</span>;
}

export const statusTone = (s?: string | null) =>
  ({ ok: "ok", done: "ok", liked: "ok", posted: "ok", authorized: "ok", analyzed: "ok", published: "ok", connected: "ok",
     failed: "bad", unavailable: "bad", requires_reconnection: "bad", needs_reconnect: "bad", blocked: "warn", warn: "warn",
     queued: "accent", running: "accent", requires_permission: "warn", requires_app_review: "warn", rate_limited: "warn",
     unverified: "warn", cancelled: "muted", skipped: "muted" } as Record<string, string>)[s || ""] || "muted";

export function Button({ children, onClick, kind = "default", disabled, small, type = "button", title }: { children: ReactNode; onClick?: () => any; kind?: "default" | "primary" | "danger" | "ghost"; disabled?: boolean; small?: boolean; type?: "button" | "submit"; title?: string }) {
  const [busy, setBusy] = useState(false);
  // owner: "I press refresh and nothing shows - did it happen or not?" -> every button says how it went
  const [done, setDone] = useState<null | { ok: boolean; msg?: string }>(null);
  const cls = {
    default: "bg-surface2 hover:bg-line border border-line",
    primary: "bg-accent hover:bg-accent2 text-white",
    danger: "bg-bad/90 hover:bg-bad text-white",
    ghost: "hover:bg-surface2",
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
      className={`relative inline-flex items-center justify-center gap-1.5 rounded-lg font-medium transition disabled:opacity-50 ${small ? "px-2.5 py-1 text-xs" : "px-3.5 py-2 text-sm"} ${cls}`}>
      {busy && <Loader2 size={14} className="animate-spin" />}{children}
      {done && (
        <span dir="auto" title={done.msg}
          className={`absolute -bottom-6 start-0 z-40 whitespace-nowrap rounded-md px-1.5 py-0.5 text-[11px] font-normal shadow ${done.ok ? "bg-ok text-white" : "bg-bad text-white"}`}>
          {done.ok ? "✓ Done · تم" : `✗ ${(done.msg || "Failed · ما صار").slice(0, 60)}`}
        </span>
      )}
    </button>
  );
}

export function Toggle({ on, onChange, label, disabled, big }: { on: boolean; onChange: (v: boolean) => any; label?: ReactNode; disabled?: boolean; big?: boolean }) {
  return (
    <label className={`inline-flex cursor-pointer items-center gap-2 ${disabled ? "opacity-50" : ""}`}>
      <button type="button" role="switch" aria-checked={on} disabled={disabled} onClick={() => onChange(!on)}
        className={`relative rounded-full transition ${big ? "h-7 w-14" : "h-5 w-9"} ${on ? "bg-accent" : "bg-line"}`}>
        <span className={`absolute top-0.5 rounded-full bg-white transition-all ${big ? "h-6 w-6" : "h-4 w-4"} ${on ? (big ? "start-7" : "start-4.5") : "start-0.5"}`} />
      </button>
      {label && <span className="text-sm">{label}</span>}
    </label>
  );
}

export function Loading() {
  return <div className="flex items-center gap-2 p-6 text-sm text-muted"><Loader2 className="animate-spin" size={16} /> Loading…</div>;
}
export function ErrorBox({ error }: { error: string | null }) {
  if (!error) return null;
  return <div className="rounded-lg border border-bad/40 bg-bad/10 p-3 text-sm text-bad">{error}</div>;
}
export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-xl border border-dashed border-line p-6 text-center text-sm text-muted">{children}</div>;
}

export function Drawer({ open, onClose, title, children }: { open: boolean; onClose: () => void; title?: ReactNode; children: ReactNode }) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/50" onClick={onClose}>
      <div className="h-full w-full max-w-2xl overflow-y-auto border-s border-line bg-bg p-4 md:p-6" onClick={(e) => e.stopPropagation()}>
        <div className="mb-4 flex items-center justify-between">
          <h3 className="text-lg font-semibold">{title}</h3>
          <button onClick={onClose} className="rounded-lg p-1 hover:bg-surface2" aria-label="Close"><X size={18} /></button>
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
      <table className="w-full text-sm">
        <thead><tr className="border-b border-line text-start text-xs text-muted">{cols.map((c) => <th key={c.key} className={`px-3 py-2 text-start font-medium ${c.className || ""}`}>{c.label}</th>)}</tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={r.id ?? i} className="border-b border-line/60 last:border-0 hover:bg-surface2/50">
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
    <div className="flex gap-1 overflow-x-auto rounded-xl bg-surface p-1">
      {tabs.map((t) => (
        <button key={t.key} onClick={() => onChange(t.key)}
          className={`whitespace-nowrap rounded-lg px-3 py-1.5 text-sm ${value === t.key ? "bg-accent text-white" : "text-muted hover:text-fg"}`}>{t.label}</button>
      ))}
    </div>
  );
}

export function Thumb({ src, alt = "", className = "" }: { src?: string | null; alt?: string; className?: string }) {
  if (!src) return <div className={`flex items-center justify-center bg-surface2 text-[10px] text-muted ${className}`}>no preview</div>;
  return <img src={src} alt={alt} loading="lazy" className={`bg-surface2 object-cover ${className}`} />;
}

export function Field({ label, hint, children }: { label: ReactNode; hint?: ReactNode; children: ReactNode }) {
  return (
    <label className="block space-y-1">
      <span className="text-xs font-medium text-muted">{label}</span>
      {children}
      {hint && <span className="block text-[11px] text-muted">{hint}</span>}
    </label>
  );
}

export function Copy({ text }: { text: string }) {
  const [ok, setOk] = useState(false);
  return <Button small onClick={async () => { await navigator.clipboard.writeText(text); setOk(true); setTimeout(() => setOk(false), 1500); }}>{ok ? "Copied" : "Copy"}</Button>;
}

export function JsonView({ value }: { value: unknown }) {
  return <pre className="max-h-80 overflow-auto rounded-lg bg-surface2 p-3 text-[11px] leading-relaxed text-muted">{JSON.stringify(value, null, 2)}</pre>;
}

export class ErrorBoundary extends Component<{ children: ReactNode; resetKey?: string }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  componentDidUpdate(prev: { resetKey?: string }) { if (prev.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: null }); }
  render() {
    if (this.state.error) return <div className="m-6 rounded-xl border border-bad/40 bg-bad/10 p-4 text-sm"><b>This page hit an error.</b> The rest of the app and all background agents keep running.<div className="mt-1 text-xs text-muted">{String(this.state.error.message)}</div></div>;
    return this.props.children;
  }
}

export function ProgressBar({ pct, step }: { pct: number; step?: string }) {
  return (
    <div className="mt-1">
      <div className="h-1.5 w-full overflow-hidden rounded bg-surface2"><div className="h-full bg-accent transition-all" style={{ width: `${Math.max(2, Math.min(100, pct))}%` }} /></div>
      <div className="mt-0.5 text-[10px] text-muted" dir="auto">{pct}%{step ? ` · ${step}` : ""}</div>
    </div>
  );
}
