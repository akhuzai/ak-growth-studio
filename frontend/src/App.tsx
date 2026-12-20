import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { HashRouter, NavLink, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import {
  Activity, BarChart3, Bell, Bot, Brain, Building2, CalendarDays, Camera, ClipboardList, Cpu, Dna, DollarSign, Film, FlaskConical, Gauge,
  HardDrive, Home, LayoutGrid, Lock, LogOut, Megaphone, MessageCircle, MessagesSquare, Moon, Network, Radar, RefreshCw, Repeat2, Rocket,
  Search, Settings, Shield, Smartphone, Sparkles, Stethoscope, Sun, Target, TrendingUp, Type, Users, Wand2, Wrench,
} from "lucide-react";
import { api, post, setCsrf, useApi } from "./api";
import { useI18n } from "./i18n";
import { ErrorBoundary, Kbd, Loading } from "./components/ui";
import Login from "./pages/Login";
import Pair from "./pages/Pair";

const P = (f: () => Promise<any>) => lazy(f);
const pages = {
  today: P(() => import("./pages/Today")), live: P(() => import("./pages/Live")), analytics: P(() => import("./pages/Analytics")), viral: P(() => import("./pages/Viral")), doctor: P(() => import("./pages/Doctor")),
  reels: P(() => import("./pages/Reels")), library: P(() => import("./pages/Library")), next: P(() => import("./pages/PublishNext")),
  editor: P(() => import("./pages/Editor")), captions: P(() => import("./pages/Captions")), dna: P(() => import("./pages/Dna")),
  calendar: P(() => import("./pages/Calendar")), trial: P(() => import("./pages/TrialReels")),
  comments: P(() => import("./pages/Comments")), crosspost: P(() => import("./pages/CrossPost")), brain: P(() => import("./pages/Brain")), audience: P(() => import("./pages/Audience")), requests: P(() => import("./pages/Requests")),
  voice: P(() => import("./pages/Voice")), chat: P(() => import("./pages/Chat")), trends: P(() => import("./pages/Trends")),
  competitors: P(() => import("./pages/Competitors")), experiments: P(() => import("./pages/Experiments")),
  planner: P(() => import("./pages/Planner")), sponsors: P(() => import("./pages/Sponsors")), reports: P(() => import("./pages/Reports")),
  activity: P(() => import("./pages/ActivityPage")), agents: P(() => import("./pages/Agents")), health: P(() => import("./pages/Health")),
  automation: P(() => import("./pages/Automation")), costs: P(() => import("./pages/Costs")), security: P(() => import("./pages/Security")),
  backup: P(() => import("./pages/Backup")), network: P(() => import("./pages/NetworkPage")), setup: P(() => import("./pages/Setup")),
  notifications: P(() => import("./pages/Notifications")), dev: P(() => import("./pages/Dev")), studio: P(() => import("./pages/Studio")),
};

type NavItem = { to: string; label: string; icon: any; page: keyof typeof pages; extra?: boolean; hint?: string };
// Grouped by what the owner is doing, not by how the app is built. Rarely used pages sit under "More tools".
const NAV: { group: string; items: NavItem[] }[] = [
  { group: "Overview", items: [
    { to: "/", label: "Live", icon: Activity, page: "live", hint: "rings, speed, live log" },
    { to: "/today", label: "Today", icon: Home, page: "today", hint: "what to do today" },
    { to: "/analytics", label: "Analytics", icon: BarChart3, page: "analytics", hint: "followers, reach, views" }] },
  { group: "Comments", items: [
    { to: "/comments", label: "Inbox", icon: MessageCircle, page: "comments", hint: "public comments, replies, likes" },
    { to: "/brain", label: "Brain", icon: Brain, page: "brain", hint: "what it understands and learned, teach it" },
    { to: "/voice", label: "Brand voice", icon: MessagesSquare, page: "voice", hint: "your examples and rules" },
    { to: "/requests", label: "Requests", icon: Megaphone, page: "requests", hint: "what the audience asks for" },
    { to: "/audience", label: "Audience", icon: Users, page: "audience" }] },
  { group: "Content", items: [
    { to: "/studio", label: "Studio", icon: Building2, page: "studio" },
    { to: "/reels", label: "Reels", icon: Film, page: "reels", hint: "hook, skip rate, watch time" },
    { to: "/library", label: "Library", icon: LayoutGrid, page: "library" },
    { to: "/crosspost", label: "Cross-post", icon: Repeat2, page: "crosspost", hint: "Instagram to YouTube and TikTok" },
    { to: "/captions", label: "Captions", icon: Type, page: "captions" },
    { to: "/trial", label: "Trial reels", icon: FlaskConical, page: "trial" },
    { to: "/viral", label: "Viral radar", icon: Radar, page: "viral" },
    { to: "/doctor", label: "Video doctor", icon: Stethoscope, page: "doctor" },
    { to: "/next", label: "Publish next", icon: Rocket, page: "next", extra: true },
    { to: "/calendar", label: "Calendar", icon: CalendarDays, page: "calendar", extra: true },
    { to: "/editor", label: "Editor", icon: Wand2, page: "editor", extra: true },
    { to: "/dna", label: "Content DNA", icon: Dna, page: "dna", extra: true }] },
  { group: "Plan & grow", items: [
    { to: "/chat", label: "AI chat", icon: Sparkles, page: "chat" },
    { to: "/trends", label: "Trends", icon: TrendingUp, page: "trends", extra: true },
    { to: "/competitors", label: "Competitors", icon: Target, page: "competitors", extra: true },
    { to: "/experiments", label: "Experiments", icon: FlaskConical, page: "experiments", extra: true },
    { to: "/planner", label: "Planner", icon: Camera, page: "planner", extra: true },
    { to: "/sponsors", label: "Sponsors", icon: DollarSign, page: "sponsors", extra: true },
    { to: "/reports", label: "Reports", icon: ClipboardList, page: "reports", extra: true }] },
  { group: "System", items: [
    { to: "/automation", label: "Automation", icon: Settings, page: "automation", hint: "limits and switches" },
    { to: "/health", label: "Account health", icon: Gauge, page: "health" },
    { to: "/activity", label: "Activity", icon: Activity, page: "activity" },
    { to: "/costs", label: "AI costs", icon: Cpu, page: "costs" },
    { to: "/setup", label: "Setup", icon: Wrench, page: "setup" },
    { to: "/dev", label: "Developer", icon: Settings, page: "dev", hint: "updates waiting for approval" },
    { to: "/agents", label: "Agents", icon: Bot, page: "agents", extra: true },
    { to: "/security", label: "Security", icon: Shield, page: "security", extra: true },
    { to: "/backup", label: "Backup", icon: HardDrive, page: "backup", extra: true },
    { to: "/network", label: "Network", icon: Network, page: "network", extra: true }] },
];
const ALL = NAV.flatMap((g) => g.items);
const MOBILE = [
  { to: "/", label: "Live", icon: Activity }, { to: "/comments", label: "Inbox", icon: MessageCircle },
  { to: "/brain", label: "Brain", icon: Brain }, { to: "/analytics", label: "Analytics", icon: BarChart3 },
];

function Shell({ mode, onLogout, appName = "AK Growth Studio" }: { mode: string; onLogout: () => void; appName?: string }) {
  const { t, lang, setLang, theme, setTheme } = useI18n();
  useEffect(() => { document.title = appName; }, [appName]);
  const loc = useLocation();
  const [more, setMore] = useState(false);
  const [palette, setPalette] = useState(false);
  const [tools, setTools] = useState(() => { try { return localStorage.getItem("akgs.tools") === "1"; } catch { return false; } });
  const status = useApi<any>("/api/setup/status", [loc.pathname], 30000);
  const notes = useApi<any[]>("/api/notifications?unread=true", [], 30000);
  useEffect(() => setMore(false), [loc.pathname]);
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPalette((v) => !v); } };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, []);
  const current = ALL.find((i) => (i.to === "/" ? loc.pathname === "/" || loc.pathname === "/live" : loc.pathname.startsWith(i.to)));
  const link = (i: NavItem) => (
    <NavLink key={i.to} to={i.to} end={i.to === "/"}
      className={({ isActive }) => `group relative flex items-center gap-2.5 rounded-lg px-3 py-[7px] text-[13.5px] transition-colors ${isActive || (i.to === "/" && loc.pathname === "/live") ? "bg-surface2 font-medium text-fg" : "text-muted hover:bg-surface2/60 hover:text-fg"}`}>
      {({ isActive }) => (<>
        {(isActive || (i.to === "/" && loc.pathname === "/live")) && <span className="absolute inset-y-1.5 start-0 w-[3px] rounded-full bg-accent" />}
        <i.icon size={16} className="shrink-0" />{t(i.label)}
      </>)}
    </NavLink>
  );
  const navList = (
    <nav className="space-y-5">
      {NAV.map((g) => g.items.some((i) => !i.extra) && (
        <div key={g.group}>
          <div className="mb-1 px-3 text-[12px] font-medium text-muted/80">{t(g.group)}</div>
          <div className="space-y-px">{g.items.filter((i) => !i.extra).map(link)}</div>
        </div>
      ))}
      <div>
        <button onClick={() => { setTools(!tools); try { localStorage.setItem("akgs.tools", tools ? "0" : "1"); } catch { /* storage may be off */ } }}
          className="mb-1 flex w-full items-center justify-between px-3 text-[12px] font-medium text-muted/80 hover:text-fg">
          <span>{t("More tools")}</span><span className="num">{tools ? "−" : "+"}</span>
        </button>
        {(tools || ALL.some((i) => i.extra && loc.pathname === i.to)) && <div className="space-y-px">{ALL.filter((i) => i.extra).map(link)}</div>}
      </div>
    </nav>
  );
  const needsSetup = status.data && !status.data.completed && !loc.pathname.startsWith("/setup");
  return (
    <div className="flex h-full">
      <aside className="hidden w-[232px] shrink-0 flex-col border-e border-line bg-surface lg:flex">
        <div className="flex items-center gap-2.5 px-4 pt-4 pb-3">
          <img src="/icon.svg" className="h-8 w-8 rounded-md" alt="" />
          <div className="min-w-0 leading-tight">
            <div className="truncate text-[14px] font-semibold">{appName}</div>
            <div className="truncate text-[12px] text-muted">{status.data?.instagram ? `@${status.data.instagram.username}` : t("not connected")}</div>
          </div>
        </div>
        <button onClick={() => setPalette(true)} className="mx-3 mb-3 flex items-center gap-2 rounded-lg border border-line bg-bg/40 px-2.5 py-1.5 text-[13px] text-muted hover:text-fg">
          <Search size={14} /><span className="flex-1 text-start">{t("Search pages")}</span><Kbd>⌘K</Kbd>
        </button>
        <div className="flex-1 overflow-y-auto px-2 pb-4">{navList}</div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        {mode === "demo" && <div className="bg-warn px-4 py-1 text-center text-xs font-semibold text-black">DEMO MODE: synthetic data in a separate database. Nothing here is your real account.</div>}
        <header className="flex h-[52px] items-center justify-between gap-3 border-b border-line bg-bg/85 px-3 backdrop-blur md:px-5">
          <div className="flex min-w-0 items-center gap-2">
            <img src="/icon.svg" className="h-7 w-7 rounded-md lg:hidden" alt="" />
            <span className="truncate text-[14px] font-medium">{current ? t(current.label) : ""}</span>
            {status.data?.instagram && <span className="hidden truncate text-[12.5px] text-muted xl:inline">{t("Connected as")} @{status.data.instagram.username}</span>}
          </div>
          <div className="flex items-center gap-1.5 md:gap-2.5">
            <Autopilot on={!!status.data?.autopilot} onChanged={status.reload} />
            <RefreshAll />
            <button onClick={() => setPalette(true)} className="rounded-lg p-2 text-muted hover:bg-surface2 hover:text-fg lg:hidden" aria-label={t("Search pages")}><Search size={17} /></button>
            <NavLink to="/network" className="hidden rounded-lg p-2 text-muted hover:bg-surface2 hover:text-fg sm:block" title={t("Open on your phone")} aria-label={t("Open on your phone")}><Smartphone size={17} /></NavLink>
            <NavLink to="/notifications" className="relative rounded-lg p-2 text-muted hover:bg-surface2 hover:text-fg" aria-label={t("Notifications")}>
              <Bell size={17} />
              {!!notes.data?.length && <span className="num absolute -end-0.5 top-0.5 min-w-[16px] rounded-full bg-accent px-1 text-center text-[10px] font-semibold leading-4 text-white">{notes.data.length > 99 ? "99+" : notes.data.length}</span>}
            </NavLink>
            <button className="rounded-lg px-2 py-1.5 text-[12.5px] font-medium text-muted hover:bg-surface2 hover:text-fg" onClick={() => setLang(lang === "en" ? "ar" : "en")} title="English / العربية">{lang === "en" ? "عربي" : "EN"}</button>
            <button className="hidden rounded-lg p-2 text-muted hover:bg-surface2 hover:text-fg sm:block" onClick={() => setTheme(theme === "dark" ? "light" : "dark")} aria-label={t("Theme")}>{theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}</button>
            <button className="hidden rounded-lg p-2 text-muted hover:bg-surface2 hover:text-fg sm:block" onClick={onLogout} title={t("Sign out")} aria-label={t("Sign out")}><LogOut size={17} /></button>
          </div>
        </header>
        {needsSetup && <NavLink to="/setup" className="block bg-warn/15 px-4 py-2 text-center text-[13px] text-warn">{t("Finish the one-time setup to start autonomous operation")}</NavLink>}
        <main className="min-h-0 flex-1 overflow-y-auto pb-20 lg:pb-0">
          <ErrorBoundary resetKey={loc.pathname}><Suspense fallback={<Loading />}>
            <Routes>
              {ALL.map((i) => { const C = pages[i.page]; return <Route key={i.to} path={i.to} element={<C />} />; })}
              <Route path="/live" element={<pages.live />} />
              <Route path="/setup" element={<pages.setup />} />
              <Route path="/notifications" element={<pages.notifications />} />
              <Route path="*" element={<Navigate to="/" />} />
            </Routes>
          </Suspense></ErrorBoundary>
        </main>
        <nav className="safe-bottom fixed inset-x-0 bottom-0 z-40 flex border-t border-line bg-surface/95 backdrop-blur lg:hidden">
          {MOBILE.map((m) => (
            <NavLink key={m.to} to={m.to} end={m.to === "/"} className={({ isActive }) => `flex flex-1 flex-col items-center gap-0.5 py-2 text-[11px] ${isActive ? "text-fg" : "text-muted"}`}>
              <m.icon size={20} />{t(m.label)}
            </NavLink>
          ))}
          <button onClick={() => setMore(true)} className="flex flex-1 flex-col items-center gap-0.5 py-2 text-[11px] text-muted"><LayoutGrid size={20} />{t("More")}</button>
        </nav>
        {more && (
          <div className="fixed inset-0 z-50 bg-black/60 lg:hidden" onClick={() => setMore(false)}>
            <div className="safe-bottom absolute inset-x-0 bottom-0 max-h-[80vh] overflow-y-auto rounded-t-2xl border-t border-line bg-bg p-4" onClick={(e) => e.stopPropagation()}>
              {navList}
              <button onClick={onLogout} className="mt-4 flex w-full items-center justify-center gap-2 rounded-lg bg-surface2 py-2 text-sm"><Lock size={14} /> {t("Sign out")}</button>
            </div>
          </div>
        )}
        {palette && <Palette onClose={() => setPalette(false)} />}
      </div>
    </div>
  );
}

/** Master switch. Turning it ON needs a second press (desktop webviews may not show browser dialogs). */
function Autopilot({ on, onChanged }: { on: boolean; onChanged: () => void }) {
  const { t } = useI18n();
  const [arm, setArm] = useState(false);
  const [busy, setBusy] = useState(false);
  const flip = async () => {
    if (!on && !arm) { setArm(true); setTimeout(() => setArm(false), 5000); return; }
    setBusy(true); setArm(false);
    try { await post("/api/autopilot", { enabled: !on }); } finally { setBusy(false); onChanged(); }
  };
  return (
    <button onClick={flip} disabled={busy} title={t("Master switch for all actions on Instagram (emergency stop)")}
      className={`flex h-8 items-center gap-2 rounded-full border px-3 text-[12.5px] font-medium transition-colors ${on ? "border-ok/40 bg-ok/12 text-ok" : arm ? "border-warn/50 bg-warn/12 text-warn" : "border-line bg-surface2 text-muted"}`}>
      <span className={`h-2 w-2 rounded-full ${on ? "live-dot bg-ok" : arm ? "bg-warn" : "bg-bad"}`} />
      <span className="hidden sm:inline">{t("Autopilot")}</span>
      <span>{arm ? t("Press again to turn on") : on ? t("On") : t("Off")}</span>
    </button>
  );
}

function Palette({ onClose }: { onClose: () => void }) {
  const { t } = useI18n();
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const [i, setI] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => { input.current?.focus(); }, []);
  const items = useMemo(() => {
    const s = q.trim().toLowerCase();
    const list = [...ALL.map((n) => ({ key: n.to, label: t(n.label), en: n.label, hint: n.hint ? t(n.hint) : "", icon: n.icon, go: () => nav(n.to) })),
      { key: "refresh", label: t("Refresh everything now"), en: "refresh everything now", hint: t("ask Instagram for new posts, comments and numbers"), icon: RefreshCw,
        go: async () => { await post("/api/refresh-all"); window.dispatchEvent(new Event("akgs:refresh")); } }];
    return s ? list.filter((x) => `${x.label} ${x.en} ${x.hint}`.toLowerCase().includes(s)) : list;
  }, [q, t, nav]);
  const run = (k: number) => { const it = items[k]; if (it) { it.go(); onClose(); } };
  return (
    <div className="fixed inset-0 z-[60] flex items-start justify-center bg-black/55 px-4 pt-[12vh]" onClick={onClose}>
      <div className="w-full max-w-lg overflow-hidden rounded-xl border border-line bg-surface" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-2 border-b border-line px-3">
          <Search size={16} className="text-muted" />
          <input ref={input} value={q} onChange={(e) => { setQ(e.target.value); setI(0); }} placeholder={t("Go to a page or run an action")}
            className="!border-0 !bg-transparent !px-1 py-3 text-[15px]"
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") { e.preventDefault(); setI((v) => Math.min(items.length - 1, v + 1)); }
              if (e.key === "ArrowUp") { e.preventDefault(); setI((v) => Math.max(0, v - 1)); }
              if (e.key === "Enter") run(i);
              if (e.key === "Escape") onClose();
            }} />
          <Kbd>Esc</Kbd>
        </div>
        <div className="max-h-[50vh] overflow-y-auto p-1">
          {items.length ? items.map((x, k) => (
            <button key={x.key} onMouseEnter={() => setI(k)} onClick={() => run(k)}
              className={`flex w-full items-center gap-3 rounded-lg px-3 py-2 text-start ${k === i ? "bg-surface2" : ""}`}>
              <x.icon size={16} className="shrink-0 text-muted" />
              <span className="text-[14px]">{x.label}</span>
              {x.hint && <span className="ms-auto truncate text-[12px] text-muted">{x.hint}</span>}
            </button>
          )) : <div className="px-3 py-6 text-center text-sm text-muted">{t("Nothing matches")}</div>}
        </div>
      </div>
    </div>
  );
}

export default function App() {
  const [auth, setAuth] = useState<any>(null);
  const refresh = async () => {
    const s = await api("/api/auth/state");
    setCsrf(s.csrf);
    setAuth(s);
  };
  useEffect(() => {
    refresh().catch(() => setAuth({ error: true }));
    const h = () => refresh();
    window.addEventListener("akgs-unauthorized", h);
    if ("serviceWorker" in navigator && window.isSecureContext) navigator.serviceWorker.register("/sw.js").catch(() => {});
    return () => window.removeEventListener("akgs-unauthorized", h);
  }, []);
  if (!auth) return <Loading />;
  if (auth.error) return <div className="p-8 text-center text-sm text-muted">Can't reach the AK Growth Studio service on this computer. Is it running?</div>;
  const pairCode = location.hash.match(/^#\/pair\/([\w-]{16,100})/)?.[1];
  if (pairCode && !auth.logged_in && auth.has_owner) return <Pair token={pairCode} onDone={refresh} />;
  if (!auth.logged_in) return <Login hasOwner={auth.has_owner} onDone={refresh} />;
  return (
    <HashRouter>
      <Shell mode={auth.mode} appName={auth.app_name} onLogout={async () => { await post("/api/auth/logout"); refresh(); }} />
    </HashRouter>
  );
}

// Top-bar "refresh everything" button with the time of the last update from Instagram (owner request).
function RefreshAll() {
  const { t } = useI18n();
  const lu = useApi<any>("/api/last-update", [], 15000);
  const [open, setOpen] = useState(false);
  const [state, setState] = useState<"" | "sending" | "working" | "done" | "error">("");
  const [msg, setMsg] = useState("");
  const d = lu.data;
  const ago = (ts?: string | null) => {
    if (!ts) return "—";
    const s = Math.max(0, Math.round((Date.now() - new Date(ts).getTime()) / 1000));
    return s < 60 ? `${s}s` : s < 3600 ? `${Math.round(s / 60)}m` : `${Math.round(s / 3600)}h`;
  };
  const KEYS = ["posts", "comments", "likes_replies", "post_metrics", "account"];
  const busy = d && KEYS.some((k) => d[k]?.busy);
  const rows: [string, string | null | undefined][] = d ? [
    ["Comments checked", d.comments?.at], ["Likes and replies sent", d.likes_replies?.at], ["New posts checked", d.posts?.at],
    ["Post numbers", d.post_metrics?.at], ["Account numbers", d.account?.at], ["Last like", d.last_like_at],
    ["Last reply", d.last_reply_at], ["Last new comment", d.last_comment_at],
  ] : [];
  // owner: "the refresh button doesn't react and doesn't really refresh" - show each step, wait for the
  // Instagram checks to finish, then reload every open page
  const refresh = async () => {
    if (state === "sending" || state === "working") return;
    setOpen(true); setState("sending"); setMsg(t("Asking Instagram…"));
    try {
      await post("/api/refresh-all");
      setState("working"); setMsg(t("Checking posts, comments and numbers…"));
      const started = Date.now();
      let last: any = null;
      while (Date.now() - started < 90000) {
        await new Promise((r) => setTimeout(r, 2000));
        last = await api<any>("/api/last-update");
        lu.setData(last);
        if (!KEYS.some((k) => last[k]?.busy)) break;
      }
      window.dispatchEvent(new Event("akgs:refresh"));
      const still = last && KEYS.some((k) => last[k]?.busy);
      setState("done");
      setMsg(still ? t("Still working in the background - pages update by themselves") : `✓ ${t("Updated")}`);
    } catch (e: any) {
      setState("error"); setMsg(`✗ ${e?.message || e}`);
    }
  };
  const spinning = busy || state === "sending" || state === "working";
  return (
    <div className="relative flex items-center">
      <button className={`flex h-8 items-center gap-1.5 rounded-lg px-2 text-[12.5px] hover:bg-surface2 ${state === "error" ? "text-bad" : state === "done" ? "text-ok" : "text-muted hover:text-fg"}`}
        title={t("Refresh everything now")} onClick={refresh} disabled={state === "sending"}
        onContextMenu={(e) => { e.preventDefault(); setOpen(!open); }}>
        <RefreshCw size={16} className={spinning ? "spin" : ""} />
        <span className="num hidden text-[13px] sm:inline">{state === "working" || state === "sending" ? "…" : ago(d?.comments?.at)}</span>
      </button>
      <button className="h-8 px-1 text-[10px] text-muted hover:text-fg" onClick={() => setOpen(!open)} aria-label={t("Last update from Instagram")}>{open ? "▲" : "▼"}</button>
      {open && (
        <div className="absolute end-0 top-10 z-50 w-72 rounded-xl border border-line bg-surface p-3 text-[12.5px]" dir="auto">
          <div className="mb-2 font-semibold">{t("Last update from Instagram")}</div>
          {msg && <div className={`mb-2 rounded-md px-2 py-1 ${state === "error" ? "bg-bad/15 text-bad" : state === "done" ? "bg-ok/15 text-ok" : "bg-surface2"}`}>{msg}</div>}
          {rows.map(([k, ts]) => <div key={k} className="flex justify-between gap-2 py-0.5"><span className="text-muted">{t(k)}</span><span className="num">{ts ? `${ago(ts)}` : "—"}</span></div>)}
          {d && <div className="mt-1 flex justify-between text-muted"><span>{t("Waiting to send")}</span><span className="num">{d.pending_actions}</span></div>}
          {d?.waiting_reasons?.map((r: string) => <div key={r} className={`mt-0.5 ${/limit reached|paused/.test(r) ? "text-warn" : "text-muted"}`} dir="ltr">• {r}</div>)}
          <button className="mt-2.5 h-8 w-full rounded-lg bg-ink px-2 text-on-ink disabled:opacity-50" disabled={spinning} onClick={refresh}>
            {spinning ? t("Updating…") : t("Refresh everything now")}
          </button>
        </div>
      )}
    </div>
  );
}
