import { lazy, Suspense, useEffect, useState } from "react";
import { HashRouter, NavLink, Navigate, Route, Routes, useLocation } from "react-router-dom";
import {
  Activity, BarChart3, RefreshCw, Bell, Bot, Brain, CalendarDays, Camera, ClipboardList, Cpu, Dna, DollarSign, Film, FlaskConical, Gauge, HardDrive, Home, Languages, LayoutGrid, LineChart, Lock, LogOut, Megaphone, MessageCircle, MessagesSquare, Moon, Network, Radar, Rocket, Settings, Shield, Smartphone, Sparkles, Sun, Target, TrendingUp, Type, Users, Video, Wand2, Stethoscope, Building2,
} from "lucide-react";
import { api, post, setCsrf, useApi } from "./api";
import { useI18n } from "./i18n";
import { ErrorBoundary, Loading, Toggle } from "./components/ui";
import Login from "./pages/Login";
import Pair from "./pages/Pair";

const P = (f: () => Promise<any>) => lazy(f);
const pages = {
  today: P(() => import("./pages/Today")), live: P(() => import("./pages/Live")), analytics: P(() => import("./pages/Analytics")), viral: P(() => import("./pages/Viral")), doctor: P(() => import("./pages/Doctor")),
  reels: P(() => import("./pages/Reels")), library: P(() => import("./pages/Library")), next: P(() => import("./pages/PublishNext")),
  editor: P(() => import("./pages/Editor")), captions: P(() => import("./pages/Captions")), dna: P(() => import("./pages/Dna")),
  calendar: P(() => import("./pages/Calendar")), trial: P(() => import("./pages/TrialReels")),
  comments: P(() => import("./pages/Comments")), audience: P(() => import("./pages/Audience")), requests: P(() => import("./pages/Requests")),
  voice: P(() => import("./pages/Voice")), chat: P(() => import("./pages/Chat")), trends: P(() => import("./pages/Trends")),
  competitors: P(() => import("./pages/Competitors")), experiments: P(() => import("./pages/Experiments")),
  planner: P(() => import("./pages/Planner")), sponsors: P(() => import("./pages/Sponsors")), reports: P(() => import("./pages/Reports")),
  activity: P(() => import("./pages/ActivityPage")), agents: P(() => import("./pages/Agents")), health: P(() => import("./pages/Health")),
  automation: P(() => import("./pages/Automation")), costs: P(() => import("./pages/Costs")), security: P(() => import("./pages/Security")),
  backup: P(() => import("./pages/Backup")), network: P(() => import("./pages/NetworkPage")), setup: P(() => import("./pages/Setup")),
  notifications: P(() => import("./pages/Notifications")), dev: P(() => import("./pages/Dev")), studio: P(() => import("./pages/Studio")),
};

type NavItem = { to: string; label: string; icon: any; page: keyof typeof pages; extra?: boolean };
const NAV: { group: string; items: NavItem[] }[] = [
  { group: "Overview", items: [
    { to: "/live", label: "Live Dashboard · لوحة مباشرة", icon: Activity, page: "live" },
    { to: "/", label: "Daily Command Center", icon: Home, page: "today" },
    { to: "/analytics", label: "Account Analytics", icon: BarChart3, page: "analytics" },
    { to: "/viral", label: "Viral Radar", icon: Radar, page: "viral" },
    { to: "/doctor", label: "Video Doctor · دكتور الفيديو", icon: Stethoscope, page: "doctor" }] },
  { group: "Content", items: [
    { to: "/studio", label: "Studio · الشركة", icon: Building2, page: "studio" },
    { to: "/reels", label: "Reels Intelligence", icon: Film, page: "reels" },
    { to: "/library", label: "Media Library", icon: LayoutGrid, page: "library" },
    { to: "/next", label: "Publish Next", icon: Rocket, page: "next", extra: true },
    { to: "/editor", label: "Video Editor", icon: Wand2, page: "editor", extra: true },
    { to: "/captions", label: "Caption Studio", icon: Type, page: "captions" },
    { to: "/dna", label: "Content DNA", icon: Dna, page: "dna", extra: true },
    { to: "/calendar", label: "Content Calendar", icon: CalendarDays, page: "calendar", extra: true },
    { to: "/trial", label: "Trial Reels", icon: FlaskConical, page: "trial" }] },
  { group: "Community", items: [
    { to: "/comments", label: "Public Comment Center", icon: MessageCircle, page: "comments" },
    { to: "/audience", label: "Audience Intelligence", icon: Users, page: "audience" },
    { to: "/requests", label: "Audience Requests", icon: Megaphone, page: "requests" },
    { to: "/voice", label: "Brand Voice", icon: MessagesSquare, page: "voice" }] },
  { group: "Strategy", items: [
    { to: "/chat", label: "AI Chat", icon: Sparkles, page: "chat" },
    { to: "/trends", label: "Trends", icon: TrendingUp, page: "trends", extra: true },
    { to: "/competitors", label: "Competitor Intelligence", icon: Target, page: "competitors", extra: true },
    { to: "/experiments", label: "Experiments", icon: Brain, page: "experiments", extra: true },
    { to: "/planner", label: "Shooting Planner", icon: Camera, page: "planner", extra: true },
    { to: "/sponsors", label: "Sponsorships", icon: DollarSign, page: "sponsors", extra: true },
    { to: "/reports", label: "Reports", icon: ClipboardList, page: "reports", extra: true }] },
  { group: "System", items: [
    { to: "/setup", label: "Setup · الإعداد", icon: Wand2, page: "setup" },
    { to: "/activity", label: "Autonomous Activity", icon: Activity, page: "activity" },
    { to: "/agents", label: "Agent Management", icon: Bot, page: "agents", extra: true },
    { to: "/health", label: "Account Health", icon: Gauge, page: "health" },
    { to: "/automation", label: "Automation Settings", icon: Settings, page: "automation" },
    { to: "/costs", label: "AI Costs", icon: Cpu, page: "costs" },
    { to: "/security", label: "Security", icon: Shield, page: "security", extra: true },
    { to: "/backup", label: "Backup", icon: HardDrive, page: "backup", extra: true },
    { to: "/network", label: "Network Access", icon: Network, page: "network", extra: true },
    { to: "/dev", label: "Developer · المطوّر", icon: Settings, page: "dev" }] },
];
const MOBILE = [
  { to: "/", label: "Today", icon: Home }, { to: "/comments", label: "Comments", icon: MessageCircle },
  { to: "/library", label: "Library", icon: Video }, { to: "/analytics", label: "Analytics", icon: LineChart },
];

function Shell({ mode, onLogout, appName = "AK Growth Studio" }: { mode: string; onLogout: () => void; appName?: string }) {
  const { t, lang, setLang, theme, setTheme } = useI18n();
  useEffect(() => { document.title = appName; }, [appName]);
  const loc = useLocation();
  const [more, setMore] = useState(false);
  const [tools, setTools] = useState(() => { try { return localStorage.getItem("akgs.tools") === "1"; } catch { return false; } });
  const link = (i: NavItem) => (
    <NavLink key={i.to} to={i.to} end={i.to === "/"}
      className={({ isActive }) => `flex items-center gap-2.5 rounded-lg px-3 py-1.5 text-[13px] ${isActive ? "bg-accent/15 font-medium text-fg" : "text-muted hover:bg-surface2 hover:text-fg"}`}>
      <i.icon size={15} className="shrink-0" />{t(i.label)}
    </NavLink>
  );
  const status = useApi<any>("/api/setup/status", [loc.pathname], 30000);
  const notes = useApi<any[]>("/api/notifications?unread=true", [], 30000);
  const autopilot = !!status.data?.autopilot;
  useEffect(() => setMore(false), [loc.pathname]);
  const toggleAutopilot = async (v: boolean) => {
    if (!v || confirm("Turn AUTOPILOT ON? Automatic likes/replies will run within your Automation Settings.")) {
      await post("/api/autopilot", { enabled: v });
      status.reload();
    }
  };
  const needsSetup = status.data && !status.data.completed && !loc.pathname.startsWith("/setup");
  const navList = (
    <nav className="space-y-5">
      {NAV.map((g) => g.items.some((i) => !i.extra) && (
        <div key={g.group}>
          <div className="mb-1 px-3 text-[10px] font-semibold uppercase tracking-widest text-muted">{t(g.group)}</div>
          {g.items.filter((i) => !i.extra).map(link)}
        </div>
      ))}
      {/* owner: "many pages are useless or don't work" - pages that need extra setup or are rarely used live here */}
      <div>
        <button onClick={() => { setTools(!tools); try { localStorage.setItem("akgs.tools", tools ? "0" : "1"); } catch { /* storage may be off */ } }}
          className="mb-1 flex w-full items-center justify-between px-3 text-[10px] font-semibold uppercase tracking-widest text-muted hover:text-fg">
          <span>More tools · أدوات ثانية</span><span>{tools ? "−" : "+"}</span>
        </button>
        {(tools || NAV.some((g) => g.items.some((i) => i.extra && loc.pathname === i.to))) &&
          NAV.flatMap((g) => g.items.filter((i) => i.extra)).map(link)}
      </div>
    </nav>
  );
  return (
    <div className="flex h-full">
      <aside className="hidden w-60 shrink-0 flex-col border-e border-line bg-surface/60 lg:flex">
        <div className="flex items-center gap-2 px-4 py-4">
          <img src="/icon.svg" className="h-8 w-8" alt="" />
          <div><div className="text-sm font-semibold">{appName}</div><div className="text-[10px] text-muted">{status.data?.instagram ? `@${status.data.instagram.username}` : "not connected"} · Bahrain</div></div>
        </div>
        <div className="flex-1 overflow-y-auto px-2 pb-4">{navList}</div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        {mode === "demo" && <div className="bg-warn px-4 py-1 text-center text-xs font-semibold text-black">DEMO MODE — synthetic data in a separate database. Nothing here is your real account.</div>}
        <header className="flex items-center justify-between gap-3 border-b border-line bg-bg/80 px-4 py-2.5 backdrop-blur">
          <div className="flex items-center gap-2 lg:hidden"><img src="/icon.svg" className="h-7 w-7" alt="" /><span className="hidden text-sm font-semibold sm:inline">AK Growth</span></div>
          <div className="hidden text-xs text-muted lg:block">
            {status.data?.instagram ? <>Connected as <b className="text-fg">@{status.data.instagram.username}</b> · {status.data.instagram.login_type} login</> : <NavLink to="/setup" className="text-accent2">Connect Instagram →</NavLink>}
          </div>
          <div className="flex items-center gap-3">
            <div className={`flex items-center gap-2 rounded-full px-3 py-1 ${autopilot ? "bg-accent/20" : "bg-surface2"}`} title="Master switch for all external actions (emergency stop)">
              <span className="text-[11px] font-bold tracking-wider">{t("AUTOPILOT")}</span>
              <Toggle on={autopilot} onChange={toggleAutopilot} />
              <span className={`text-[11px] font-bold ${autopilot ? "text-accent2" : "text-muted"}`}>{autopilot ? t("ON") : t("OFF")}</span>
            </div>
            <RefreshAll />
            <NavLink to="/network" className="rounded-lg p-1.5 hover:bg-surface2" title="Open on your phone (QR) · افتح من التلفون" aria-label="Open on your phone"><Smartphone size={17} /></NavLink>
            <NavLink to="/notifications" className="relative rounded-lg p-1.5 hover:bg-surface2" aria-label="Notifications">
              <Bell size={17} />
              {!!notes.data?.length && <span className="absolute -end-0.5 -top-0.5 rounded-full bg-accent px-1 text-[9px] font-bold text-white">{notes.data.length}</span>}
            </NavLink>
            <button className="rounded-lg p-1.5 hover:bg-surface2" onClick={() => setLang(lang === "en" ? "ar" : "en")} title="English / العربية"><Languages size={17} /></button>
            <button className="hidden rounded-lg p-1.5 hover:bg-surface2 sm:block" onClick={() => setTheme(theme === "dark" ? "light" : "dark")} title="Theme">{theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}</button>
            <button className="hidden rounded-lg p-1.5 hover:bg-surface2 sm:block" onClick={onLogout} title={t("Sign out")}><LogOut size={17} /></button>
          </div>
        </header>
        {needsSetup && <NavLink to="/setup" className="block bg-accent/15 px-4 py-2 text-center text-sm text-accent2">Finish the one-time setup to start autonomous operation →</NavLink>}
        <main className="min-h-0 flex-1 overflow-y-auto pb-20 lg:pb-0">
          <ErrorBoundary resetKey={loc.pathname}><Suspense fallback={<Loading />}>
            <Routes>
              {NAV.flatMap((g) => g.items).map((i) => { const C = pages[i.page]; return <Route key={i.to} path={i.to} element={<C />} />; })}
              <Route path="/setup" element={<pages.setup />} />
              <Route path="/notifications" element={<pages.notifications />} />
              <Route path="*" element={<Navigate to="/" />} />
            </Routes>
          </Suspense></ErrorBoundary>
        </main>
        {/* Mobile: purpose-built bottom bar, not a shrunk sidebar */}
        <nav className="safe-bottom fixed inset-x-0 bottom-0 z-40 flex border-t border-line bg-surface/95 backdrop-blur lg:hidden">
          {MOBILE.map((m) => (
            <NavLink key={m.to} to={m.to} end={m.to === "/"} className={({ isActive }) => `flex flex-1 flex-col items-center gap-0.5 py-2 text-[10px] ${isActive ? "text-accent2" : "text-muted"}`}>
              <m.icon size={20} />{t(m.label)}
            </NavLink>
          ))}
          <button onClick={() => setMore(true)} className="flex flex-1 flex-col items-center gap-0.5 py-2 text-[10px] text-muted"><LayoutGrid size={20} />{t("More")}</button>
        </nav>
        {more && (
          <div className="fixed inset-0 z-50 bg-black/60 lg:hidden" onClick={() => setMore(false)}>
            <div className="safe-bottom absolute inset-x-0 bottom-0 max-h-[80vh] overflow-y-auto rounded-t-2xl border-t border-line bg-bg p-4" onClick={(e) => e.stopPropagation()}>
              {navList}
              <button onClick={onLogout} className="mt-4 flex w-full items-center justify-center gap-2 rounded-lg bg-surface2 py-2 text-sm"><Lock size={14} /> {t("Sign out")}</button>
            </div>
          </div>
        )}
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
  const lu = useApi<any>("/api/last-update", [], 15000);
  const [open, setOpen] = useState(false);
  const [state, setState] = useState<"" | "sending" | "working" | "done" | "error">("");
  const [msg, setMsg] = useState("");
  const d = lu.data;
  const ago = (t?: string | null) => {
    if (!t) return "—";
    const s = Math.max(0, Math.round((Date.now() - new Date(t).getTime()) / 1000));
    return s < 60 ? `${s}s` : s < 3600 ? `${Math.round(s / 60)}m` : `${Math.round(s / 3600)}h`;
  };
  const busy = d && ["posts", "comments", "likes_replies", "post_metrics", "account"].some((k) => d[k]?.busy);
  const rows: [string, string | null | undefined][] = d ? [
    ["Comments checked · الكومنتات", d.comments?.at], ["Likes & replies sent · اللايكات والردود", d.likes_replies?.at],
    ["New posts checked · البوستات", d.posts?.at], ["Post numbers · أرقام البوستات", d.post_metrics?.at], ["Account numbers · أرقام الحساب", d.account?.at],
    ["Last like · آخر لايك", d.last_like_at], ["Last reply · آخر رد", d.last_reply_at], ["Last new comment · آخر كومنت", d.last_comment_at],
  ] : [];
  // owner: "the refresh button doesn't react and doesn't really refresh" - show each step, wait for the
  // Instagram checks to finish, then reload every open page
  const refresh = async () => {
    if (state === "sending" || state === "working") return;
    setOpen(true); setState("sending"); setMsg("Asking Instagram… · قاعد يطلب من إنستقرام");
    try {
      await post("/api/refresh-all");
      setState("working"); setMsg("Checking posts, comments and numbers… · قاعد يحدّث");
      const started = Date.now();
      let last: any = null;
      while (Date.now() - started < 90000) {
        await new Promise((r) => setTimeout(r, 2000));
        last = await api<any>("/api/last-update");
        lu.setData(last);
        if (!["posts", "comments", "likes_replies", "post_metrics", "account"].some((k) => last[k]?.busy)) break;
      }
      window.dispatchEvent(new Event("akgs:refresh"));
      const still = last && ["posts", "comments", "likes_replies", "post_metrics", "account"].some((k) => last[k]?.busy);
      setState("done");
      setMsg(still ? "Still working in the background - pages will update by themselves · لا زال يشتغل" : "✓ Updated · تم التحديث");
    } catch (e: any) {
      setState("error"); setMsg(`✗ ${e?.message || e}`);
    }
  };
  const spinning = busy || state === "sending" || state === "working";
  return (
    <div className="relative flex items-center">
      <button className={`flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs hover:bg-surface2 ${state === "error" ? "text-bad" : state === "done" ? "text-ok" : "text-muted"}`}
        title="Refresh everything now · حدّث كل شي" onClick={refresh} disabled={state === "sending"}
        onContextMenu={(e) => { e.preventDefault(); setOpen(!open); }}>
        <RefreshCw size={18} className={spinning ? "animate-spin" : ""} />
        <span className="hidden sm:inline">{state === "working" || state === "sending" ? "…" : ago(d?.comments?.at)}</span>
      </button>
      <button className="px-1 text-[10px] text-muted hover:text-fg" onClick={() => setOpen(!open)}>{open ? "▲" : "▼"}</button>
      {open && (
        <div className="absolute end-0 top-10 z-50 w-72 rounded-xl border border-line bg-surface p-3 text-xs shadow-xl" dir="auto">
          <div className="mb-2 font-semibold">Last update from Instagram · آخر تحديث</div>
          {msg && <div className={`mb-2 rounded-md px-2 py-1 ${state === "error" ? "bg-bad/15 text-bad" : state === "done" ? "bg-ok/15 text-ok" : "bg-surface2"}`}>{msg}</div>}
          {rows.map(([k, t]) => <div key={k} className="flex justify-between gap-2 py-0.5"><span className="text-muted">{k}</span><span className="num">{t ? `${ago(t)} ago` : "—"}</span></div>)}
          {d && <div className="mt-1 text-muted">Waiting to send · ينتظر: <span className="num">{d.pending_actions}</span></div>}
          {d?.waiting_reasons?.map((r: string) => <div key={r} className={`mt-0.5 ${/limit reached|paused/.test(r) ? "text-bad" : "text-muted"}`}>• {r}</div>)}
          <button className="mt-2 w-full rounded-lg bg-accent px-2 py-1.5 text-white disabled:opacity-50" disabled={spinning} onClick={refresh}>
            {spinning ? "Updating… · قاعد يحدّث" : "Refresh everything now · حدّث الحين"}
          </button>
        </div>
      )}
    </div>
  );
}
