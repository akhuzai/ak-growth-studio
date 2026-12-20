import { useState } from "react";
import { patch, post, useApi } from "../api";
import { Badge, Button, Card, ErrorBox, Field, Loading, Page, Table, Toggle } from "../components/ui";
import { useI18n } from "../i18n";

function RelayForm({ url, onSaved }: { url: string; onSaved: () => void }) {
  const [u, setU] = useState(url || "");
  const [sec, setSec] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  return (
    <div className="mt-2 space-y-2">
      <Field label="Relay URL"><input value={u} onChange={(e) => setU(e.target.value)} placeholder="https://your-relay.example.com" /></Field>
      <Field label="Shared secret (RELAY_SHARED_SECRET, 24+ chars)" hint="Stored encrypted. See docs/RELAY.md."><input type="password" value={sec} onChange={(e) => setSec(e.target.value)} /></Field>
      <Button small onClick={async () => { try { await post("/api/setup/relay", { url: u, shared_secret: sec }); setSec(""); setMsg("Relay saved"); onSaved(); } catch (e: any) { setMsg(e.message); } }}>Save relay</Button>
      {msg && <div className="text-xs text-muted">{msg}</div>}
    </div>
  );
}

const TIER: Record<string, string> = { automatic: "ok", separately_authorized: "accent", specific_approval_required: "warn", permanently_prohibited: "bad" };

export default function Automation() {
  const { t } = useI18n();
  const s = useApi<any>("/api/settings");
  const pol = useApi<any>("/api/policy");
  const [err, setErr] = useState<string | null>(null);
  if (s.loading || pol.loading) return <Loading />;
  const st = s.data || {};
  const set = async (k: string, v: any) => { setErr(null); try { await patch("/api/settings", { [k]: v }); s.reload(); pol.reload(); } catch (e: any) { setErr(e.message); } };
  const num = (k: string, label: string, hint?: string) => <Field label={label} hint={hint}><input type="number" defaultValue={st[k]} onBlur={(e) => set(k, Number(e.target.value))} /></Field>;
  const ap = st["publishing.autopilot_policy"] || {};
  return (
    <Page title={t("Automation Settings")} subtitle={pol.data?.dm_access}>
      <ErrorBox error={err} />
      <Card title="Emergency controls">
        <div className="flex flex-wrap items-center gap-6">
          <Toggle big on={!!st["autopilot.enabled"]} onChange={(v) => post("/api/autopilot", { enabled: v }).then(() => s.reload()).catch((e) => setErr(e.message))} label={<b>AUTOPILOT (all external actions)</b>} />
          <Toggle on={!!st["autopilot.read_only_analysis"]} onChange={(v) => set("autopilot.read_only_analysis", v)} label="Read-only analysis continues when autopilot is off" />
          <Button kind="danger" onClick={() => post("/api/emergency-stop").then((r) => { alert(`Stopped. ${r.cancelled} pending external action(s) cancelled.`); s.reload(); })}>EMERGENCY STOP</Button>
        </div>
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Public comments">
          <div className="space-y-3">
            <Toggle on={!!st["comments.autonomous"]} onChange={(v) => set("comments.autonomous", v)} label={<b>AUTONOMOUS COMMENTS</b>} />
            <div className="flex flex-wrap gap-4"><Toggle on={!!st["comments.auto_like"]} onChange={(v) => set("comments.auto_like", v)} label="Auto likes" /><Toggle on={!!st["comments.auto_reply"]} onChange={(v) => set("comments.auto_reply", v)} label="Auto replies" />
              <Toggle on={!!st["comments.follow_up_replies"]} onChange={(v) => set("comments.follow_up_replies", v)} label="Follow-ups" /><Toggle on={!!st["comments.moderation"]} onChange={(v) => set("comments.moderation", v)} label="Hide obvious spam" /></div>
            <div className="grid grid-cols-2 gap-2">
              {num("comments.reply_grace_seconds", "Reply grace (s)", "Waits for your manual reply first")}{num("comments.max_replies_per_thread", "Max AI replies / thread")}
              {num("comments.max_ai_replies_per_hour", "Max AI replies / hour")}{num("comments.max_ai_replies_per_day", "Max AI replies / day")}
              {num("comments.max_likes_per_hour", "Max likes / hour")}{num("comments.max_likes_per_day", "Max likes / day", "Hard daily ceiling for likes")}{num("comments.live_window_hours", "Live window (h)", "Older comments = learning only")}
              {num("comments.old_share", "Old comments' share of the hour (0-1)", "1 = full speed on the old backlog")}
              {num("comments.like_guard_every", "Check likes every (likes)", "Like guard: reads Instagram to confirm likes land; a block stops likes at once")}
            </div>
          </div>
        </Card>
        <Card title="Publishing">
          <div className="space-y-3">
            <Field label="Mode"><select value={st["publishing.mode"]} onChange={(e) => set("publishing.mode", e.target.value)}>
              <option value="prepare_only">A — Prepare only (default): I publish manually</option><option value="approved_queue">B — Approved queue: publish what I approve & schedule</option><option value="restricted_autopilot">C — Restricted autopilot from the approved folder</option></select></Field>
            <Toggle on={!!st["publishing.trial_reels_allowed"]} onChange={(v) => set("publishing.trial_reels_allowed", v)} label="Allow Trial Reel publishing" />
            {st["publishing.mode"] === "restricted_autopilot" && (
              <div className="space-y-2 rounded-lg bg-surface2 p-3">
                <div className="text-xs text-muted">Restricted Autopilot policy — only files in a folder marked “publish folder”, within these limits.</div>
                <div className="grid grid-cols-2 gap-2">
                  <Field label="Max per day"><input type="number" defaultValue={ap.max_per_day} onBlur={(e) => set("publishing.autopilot_policy", { ...ap, max_per_day: Number(e.target.value) })} /></Field>
                  <Field label="Max per week"><input type="number" defaultValue={ap.max_per_week} onBlur={(e) => set("publishing.autopilot_policy", { ...ap, max_per_week: Number(e.target.value) })} /></Field>
                  <Field label="Min quality (0-1)"><input type="number" step="0.05" defaultValue={ap.min_quality} onBlur={(e) => set("publishing.autopilot_policy", { ...ap, min_quality: Number(e.target.value) })} /></Field>
                  <Field label="Categories (comma sep, empty = any)"><input defaultValue={(ap.categories || []).join(",")} onBlur={(e) => set("publishing.autopilot_policy", { ...ap, categories: e.target.value.split(",").map((x) => x.trim()).filter(Boolean) })} /></Field>
                </div>
                <Toggle on={!!ap.require_original_audio} onChange={(v) => set("publishing.autopilot_policy", { ...ap, require_original_audio: v })} label="Require original audio (copyright safety)" />
                <Toggle on={!!ap.allow_sponsored} onChange={(v) => set("publishing.autopilot_policy", { ...ap, allow_sponsored: v })} label="Allow sponsored content" />
              </div>
            )}
          </div>
        </Card>
        <Card title="Webhooks / polling">
          <Field label="Comment monitoring" hint="Polling: no exposure, ~2 min latency on new posts. Relay: near-real-time (seconds) via a tiny HTTPS relay you host; your dashboard stays private."><select value={st["ig.webhook_mode"]} onChange={(e) => set("ig.webhook_mode", e.target.value)}>
            <option value="polling">Option B — adaptive polling (default)</option><option value="relay">Option A — secure webhook relay (pull)</option><option value="direct">Direct webhooks (advanced; requires exposing one path)</option></select></Field>
          {st["ig.webhook_mode"] === "relay" && <RelayForm url={st["ig.relay_url"]} onSaved={() => s.reload()} />}
        </Card>
        <Card title="Media processing">
          <div className="grid grid-cols-2 gap-2">
            <Field label="Idle hours for heavy work (Bahrain)"><input defaultValue={(st["media.idle_hours"] || []).join("-")} onBlur={(e) => set("media.idle_hours", e.target.value.split("-").map(Number))} /></Field>
            <Field label="Proxy height (px)"><input type="number" defaultValue={st["media.proxy_height"]} onBlur={(e) => set("media.proxy_height", Number(e.target.value))} /></Field>
            <Field label="Hardware acceleration"><select value={st["media.hwaccel"]} onChange={(e) => set("media.hwaccel", e.target.value)}><option value="auto">auto (VideoToolbox / D3D11 / CUDA when available)</option><option value="none">CPU only</option></select></Field>
          </div>
          <div className="mt-2"><Toggle on={!!st["media.generate_edit_previews"]} onChange={(v) => set("media.generate_edit_previews", v)} label="Generate edit previews automatically" /></div>
        </Card>
      </div>
      <Card title="Autonomy control matrix (enforced in backend code)" pad={false}>
        <Table rows={pol.data?.matrix || []} cols={[
          { key: "label", label: "Action" }, { key: "tier", label: "Tier", render: (r) => <Badge tone={TIER[r.tier]}>{r.tier.replace(/_/g, " ")}</Badge> },
          { key: "now", label: "Right now", render: (r) => r.currently_allowed ? <Badge tone="ok">allowed</Badge> : <span className="text-xs text-muted">{r.reason}</span> },
          { key: "rev", label: "Reversible", render: (r) => r.reversible == null ? "—" : r.reversible ? "yes" : "no" },
        ]} />
      </Card>
    </Page>
  );
}
