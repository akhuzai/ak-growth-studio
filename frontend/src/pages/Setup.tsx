import { useEffect, useState } from "react";
import { Check, ExternalLink } from "lucide-react";
import { api, patch, post, put, useApi } from "../api";
import { Badge, Button, Card, ErrorBox, Field, Loading, Page, Toggle } from "../components/ui";

function Step({ n, title, done, children }: { n: number; title: string; done?: boolean; children: React.ReactNode }) {
  return (
    <Card title={<span className="flex items-center gap-2"><span className={`flex h-6 w-6 items-center justify-center rounded-full text-xs ${done ? "bg-ok text-black" : "bg-surface2"}`}>{done ? <Check size={13} /> : n}</span>{title}</span>}>
      {children}
    </Card>
  );
}

export default function Setup() {
  const st = useApi<any>("/api/setup/status");
  const settings = useApi<any>("/api/settings");
  const [err, setErr] = useState<string | null>(null);
  // The redirect URI comes from the server (it knows its own port; http://localhost works while the Meta app is in Development mode).
  const [app, setApp] = useState({ app_id: "", app_secret: "", login_type: "facebook", redirect_uri: "", webhook_verify_token: "" });
  const [prefilled, setPrefilled] = useState(false);
  const [saveMsg, setSaveMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [oauthErr, setOauthErr] = useState<string | null>(null);
  const [oauth, setOauth] = useState<{ url: string; state: string } | null>(null);
  const [code, setCode] = useState("");
  const [key, setKey] = useState("");
  const [folder, setFolder] = useState("");
  const [budget, setBudget] = useState({ daily: 2, monthly: 30 });
  const [confirmed, setConfirmed] = useState(false);
  useEffect(() => {
    const d = st.data;
    if (d && !prefilled) {
      setApp((a) => ({ ...a, app_id: d.app_id || "", login_type: d.login_type || "facebook", redirect_uri: d.redirect_uri || "" }));
      setPrefilled(true);
    }
  }, [st.data]);
  // While Instagram authorization is open (in the browser), refresh until the account shows as connected.
  useEffect(() => {
    if (!oauth || st.data?.instagram?.status === "connected") return;
    const id = setInterval(() => st.reload(), 4000);
    return () => clearInterval(id);
  }, [oauth, st.data?.instagram?.status]);
  if (st.loading && !st.data) return <Loading />;
  if (!st.data) return <Loading />;
  const s = st.data;
  const onComputer = ["127.0.0.1", "localhost", "::1", "[::1]"].includes(location.hostname);
  const saveMeta = async () => {
    setSaveMsg(null);
    try {
      await post("/api/setup/meta-app", app);
      setApp((a) => ({ ...a, app_secret: "" }));
      setSaveMsg({ ok: true, text: "Saved ✓ · تم الحفظ. Now go to step 3." });
      st.reload();
    } catch (e: any) { setSaveMsg({ ok: false, text: e.message }); }
  };
  const startOauth = async () => {
    setOauthErr(null);
    try {
      const r = await api("/api/ig/oauth/start");
      setOauth(r);
      window.open(r.url, "_blank"); // the desktop app opens this in your normal browser
    } catch (e: any) { setOauthErr(e.message); }
  };
  const go = async (fn: () => Promise<any>) => { setErr(null); try { await fn(); st.reload(); settings.reload(); } catch (e: any) { setErr(e.message); } };
  return (
    <Page title="One-time setup" subtitle="About 15 minutes. After this the agents run on their own while this computer is on. You will never be asked for your Instagram password.">
      <ErrorBox error={err} />
      <Step n={1} title="App password" done><div className="text-sm text-muted">Set. Change it any time in Security.</div></Step>

      <Step n={2} title="Meta Developer app (official API)" done={s.meta_app}>
        <ol className="mb-3 list-decimal space-y-1 ps-5 text-sm text-muted">
          <li>Go to <a className="text-accent2" href="https://developers.facebook.com/apps" target="_blank" rel="noreferrer">developers.facebook.com/apps <ExternalLink size={11} className="inline" /></a> (log in to Facebook first) → Create app → “Other” → type <b>Business</b>.</li>
          <li>Add product <b>Instagram</b> → “API setup with Facebook login” (enables comment likes, Audio API, competitor Business Discovery), and add <b>Facebook Login for Business</b>.</li>
          <li>Redirect URI: nothing to add while the Meta app is in Development mode. Meta allows <code>http://localhost</code> automatically.</li>
          <li>Make sure the Instagram account is a Professional (Creator/Business) account linked to a Facebook Page (Instagram → Settings → Account type / Accounts Center).</li>
          <li>Copy the App ID and App Secret (App settings → Basic) here. Development mode works for your own account; App Review is only needed for Advanced Access (see docs/META_APP_REVIEW.md).</li>
        </ol>
        <div className="grid gap-2 md:grid-cols-2">
          <Field label="Login type"><select value={app.login_type} onChange={(e) => setApp({ ...app, login_type: e.target.value })}><option value="facebook">Instagram API with Facebook Login (recommended)</option><option value="instagram">Instagram API with Instagram Login (no likes / audio / discovery)</option></select></Field>
          <Field label="Redirect URI" hint="Leave as is. http://localhost works automatically while the Meta app is in Development mode."><input value={app.redirect_uri} onChange={(e) => setApp({ ...app, redirect_uri: e.target.value })} /></Field>
          <Field label="App ID" hint="A number, e.g. 1234567890123456"><input inputMode="numeric" value={app.app_id} onChange={(e) => setApp({ ...app, app_id: e.target.value.trim() })} /></Field>
          <Field label="App Secret" hint={s.app_secret_saved ? "Saved ✓ (encrypted). Leave empty to keep it." : "Meta app → App settings → Basic → App secret → Show. Stored encrypted; never shown again."}><input type="password" autoComplete="off" placeholder={s.app_secret_saved ? "•••••••• saved" : ""} value={app.app_secret} onChange={(e) => setApp({ ...app, app_secret: e.target.value.trim() })} /></Field>
          <Field label="Webhook verify token (optional, for the relay)"><input value={app.webhook_verify_token} onChange={(e) => setApp({ ...app, webhook_verify_token: e.target.value })} /></Field>
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-3"><Button kind="primary" onClick={saveMeta}>Save Meta app</Button>
          {saveMsg && <span className={`text-sm ${saveMsg.ok ? "text-ok" : "text-bad"}`}>{saveMsg.text}</span>}</div>
      </Step>

      <Step n={3} title="Connect Instagram (official OAuth)" done={!!s.instagram && s.instagram.status === "connected"}>
        {s.instagram ? (
          <div className="space-y-1 text-sm">
            <div>Connected <b>@{s.instagram.username}</b> via {s.instagram.login_type} login <Badge tone="ok">{s.instagram.status}</Badge></div>
            <div className="text-xs text-muted">Granted: {s.instagram.granted_scopes.join(", ")}</div>
            {!!s.instagram.declined_scopes?.length && <div className="text-xs text-warn">Declined: {s.instagram.declined_scopes.join(", ")} — the matching features show as “requires permission”.</div>}
            <Button small kind="ghost" onClick={() => go(() => post("/api/ig/disconnect"))}>Disconnect</Button>
          </div>
        ) : (
          <div className="space-y-2 text-sm">
            <div className="text-xs text-muted">Permissions requested: {s.scopes_requested.join(", ")}. No messaging permission is ever requested.</div>
            {!onComputer && <div className="rounded-lg bg-warn/15 p-2 text-xs text-warn">Do this step on the computer where AK Growth Studio runs, not on the phone. · سوّ هذي الخطوة من الكمبيوتر (الماك)، مو من التلفون.</div>}
            {!s.meta_app && <div className="text-xs text-muted">Save the Meta app in step 2 first. · احفظ بيانات تطبيق Meta في الخطوة 2 أول.</div>}
            <Button kind="primary" disabled={!s.meta_app || !onComputer} onClick={startOauth}>Open Instagram authorization</Button>
            {oauthErr && <ErrorBox error={oauthErr} />}
            {s.oauth_error && !oauth && <div className="space-y-1"><ErrorBox error={`Last attempt failed: ${s.oauth_error.message}`} />
              {/Page|instagram_business_account/i.test(s.oauth_error.message) && <div className="text-xs text-muted" dir="rtl">حساب إنستقرام لازم يكون احترافي ومربوط بصفحة فيسبوك: Instagram ← Edit profile ← Page ← Connect.</div>}</div>}
            {oauth && <div className="text-xs text-muted">A browser window opened. Log in to Facebook, choose your Page and Instagram account, and allow everything. This page updates by itself when it's done. · انفتحت صفحة في المتصفح: سجّل دخول فيسبوك، اختر صفحتك وحساب @Akhuzai، ووافق على الصلاحيات. هالصفحة تتحدّث بروحها لما يخلص.</div>}
            {oauth && <div className="space-y-1"><div className="text-xs text-muted">If the browser couldn't return here automatically (e.g. self-signed HTTPS), paste the full address you were redirected to:</div>
              <div className="flex gap-2"><input value={code} onChange={(e) => setCode(e.target.value)} placeholder="https://…/callback?code=…" /><Button onClick={() => go(() => post("/api/ig/oauth/manual", { code, state: oauth.state }))}>Finish</Button></div></div>}
          </div>
        )}
      </Step>

      <Step n={4} title="AI provider (optional — the app works without it, with reduced reasoning)" done={s.ai_configured}>
        <div className="text-xs text-muted">Recommended: Anthropic API key (console.anthropic.com → API keys). Consumer Claude/ChatGPT subscriptions do not include API credits. Or use a local Ollama model in AI Costs.</div>
        <div className="mt-2 flex gap-2"><input type="password" placeholder="Anthropic API key" value={key} onChange={(e) => setKey(e.target.value)} />
          <Button onClick={() => go(async () => { await put("/api/ai/providers/anthropic", { enabled: true, api_key: key }); setKey(""); })}>Save & enable</Button></div>
      </Step>

      <Step n={5} title="Media folders (optional)" done={s.folders > 0}>
        <div className="flex gap-2"><input placeholder="e.g. D:\Footage or /Volumes/T7/Insta360 Exports" value={folder} onChange={(e) => setFolder(e.target.value)} />
          <Button onClick={() => go(async () => { await post("/api/folders", { path: folder }); setFolder(""); })}>Authorize</Button></div>
        <div className="mt-1 text-[11px] text-muted">Only these folders are ever read. Originals are never modified or deleted. Insta360 .insv files must be exported to MP4 first.</div>
      </Step>

      <Step n={6} title="Background startup" done>
        <div className="text-sm text-muted">The desktop app installs a login service (tray/menu-bar icon → “Start at login”). From a terminal: <code>akgs service install</code>. The computer must stay on and awake for background work and phone access.</div>
      </Step>

      <Step n={7} title="AI spending limit" done={s.budget.daily != null}>
        <div className="flex flex-wrap items-end gap-2"><Field label="Daily USD"><input type="number" value={budget.daily} onChange={(e) => setBudget({ ...budget, daily: Number(e.target.value) })} /></Field>
          <Field label="Monthly USD"><input type="number" value={budget.monthly} onChange={(e) => setBudget({ ...budget, monthly: Number(e.target.value) })} /></Field>
          <Button onClick={() => go(() => patch("/api/settings", { "ai.daily_budget_usd": budget.daily, "ai.monthly_budget_usd": budget.monthly }))}>Save</Button></div>
      </Step>

      <Step n={8} title="Confirm prohibited actions" done={s.prohibited_confirmed}>
        <ul className="grid gap-1 text-sm md:grid-cols-2">{s.prohibited.map((p: string) => <li key={p} className="text-bad">✕ {p}</li>)}</ul>
        <label className="mt-3 flex items-center gap-2 text-sm"><input type="checkbox" checked={confirmed || s.prohibited_confirmed} onChange={(e) => setConfirmed(e.target.checked)} /> I understand these are permanently blocked in code and cannot be enabled.</label>
        <Button small disabled={!confirmed && !s.prohibited_confirmed} onClick={() => go(() => post("/api/setup/confirm-prohibited", { confirmed: true }))}>Confirm</Button>
      </Step>

      <Step n={9} title="Enable authorized comment automation" done={s.autonomous_comments && s.autopilot}>
        <div className="flex flex-wrap gap-4">
          <Toggle on={!!settings.data?.["comments.autonomous"]} onChange={(v) => go(() => patch("/api/settings", { "comments.autonomous": v }))} label="Autonomous public comments (likes + safe replies)" />
          <Toggle on={s.autopilot} disabled={!s.prohibited_confirmed} onChange={(v) => go(() => post("/api/autopilot", { enabled: v }))} label="AUTOPILOT" />
        </div>
        <div className="mt-1 text-[11px] text-muted">Historical comments are used only for learning — no mass retroactive engagement. Fine-tune limits in Automation Settings.</div>
      </Step>

      <Step n={10} title="Start the initial account analysis" done={s.completed}>
        {!(s.instagram && s.instagram.status === "connected") && <div className="mb-2 text-xs text-warn">Connect Instagram in step 3 first. · اربط إنستقرام في الخطوة 3 أول.</div>}
        <Button kind="primary" disabled={!s.prohibited_confirmed || !(s.instagram && s.instagram.status === "connected")} onClick={() => go(() => post("/api/setup/complete"))}>{s.completed ? "Running — re-run checks" : "Start autonomous operation"}</Button>
      </Step>
    </Page>
  );
}
