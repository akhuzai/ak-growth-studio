import { useState } from "react";
import { ExternalLink } from "lucide-react";
import { ago, post, useApi } from "../api";
import { Badge, Button, Card, Copy, Empty, Field, Flag, Loading, Page, Section, Thumb, Toggle } from "../components/ui";
import { useI18n } from "../i18n";

type PS = { status?: string; url?: string | null; note?: string | null; error?: string | null; source?: string };

const TONE: Record<string, string> = {
  published: "ok", in_tiktok_inbox: "best", queued: "accent", uploading: "accent", processing: "accent",
  held: "warn", failed: "bad", skipped: "muted",
};
const STATUS_LABEL: Record<string, string> = {
  published: "Posted", in_tiktok_inbox: "In TikTok inbox", queued: "Waiting", uploading: "Uploading", processing: "Processing",
  held: "Needs you", failed: "Failed", skipped: "Skipped",
};

function useAct(reload: () => void) {
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const run = async (key: string, fn: () => Promise<any>) => {
    setBusy(key); setErr(null);
    try { const r = await fn(); reload(); return r; } catch (e: any) { setErr(e?.message || String(e)); } finally { setBusy(null); }
  };
  return { busy, err, run };
}

function Select({ value, options, onChange }: { value: string; options: [string, string][]; onChange: (v: string) => void }) {
  const { t } = useI18n();
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)}
      className="rounded-[8px] border border-line bg-surface px-2.5 py-1.5 text-[13px] focus:outline-none focus:ring-2 focus:ring-ink/30">
      {options.map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}
    </select>
  );
}

function Secret({ label, value, onChange, placeholder }: { label: string; value: string; onChange: (v: string) => void; placeholder?: string }) {
  const { t } = useI18n();
  return (
    <Field label={t(label)}>
      <input type="password" autoComplete="off" value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)}
        className="w-full rounded-[8px] border border-line bg-surface px-2.5 py-1.5 font-mono text-[12.5px] focus:outline-none focus:ring-2 focus:ring-ink/30" />
    </Field>
  );
}

function YouTubeCard({ d, reload }: { d: any; reload: () => void }) {
  const { t } = useI18n();
  const yt = d.youtube;
  const { busy, err, run } = useAct(reload);
  const [id, setId] = useState(""); const [sec, setSec] = useState("");
  const [note, setNote] = useState("");
  const save = (k: string, v: any) => run(k, () => post("/api/crosspost/settings", { [k]: v }));
  const viaUP = d.settings.crosspost_youtube_via === "upload_post";
  return (
    <Card title="YouTube Shorts"
      right={<Toggle on={!!d.settings.crosspost_youtube} onChange={(v) => save("youtube", v)} />}>
      <div className="space-y-3 text-[13px]">
        <div className="flex items-center gap-2">
          {viaUP ? <Flag state={d.upload_post.connected ? "go" : "wait"} label={d.upload_post.connected ? t("Through Upload-Post") : t("Upload-Post not connected")} />
            : yt.connected ? <Flag state="go" label={<>{t("Connected")}: <bdi>{yt.channel}</bdi></>} />
              : yt.expired ? <Flag state="stop" label={t("Connection expired - connect again")} />
                : <Flag state="wait" label={t("Not connected")} />}
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-muted">{t("Route")}</span>
          <Select value={d.settings.crosspost_youtube_via || "youtube_api"} onChange={(v) => save("youtube_via", v)}
            options={[["youtube_api", "YouTube API (free)"], ["upload_post", "Upload-Post"]]} />
          <span className="text-muted">{t("Who can see it")}</span>
          <Select value={d.settings.crosspost_youtube_privacy || "public"} onChange={(v) => save("youtube_privacy", v)}
            options={[["public", "Public"], ["unlisted", "Unlisted"], ["private", "Private"]]} />
        </div>
        {!viaUP && !yt.connected && (
          <div className="space-y-2 rounded-[10px] border border-line p-3">
            <div className="font-medium">{t("Connect your channel")}</div>
            <ol className="list-decimal space-y-1 ps-5 text-muted">
              <li>{t("In Google Cloud: enable YouTube Data API v3, create an OAuth client of type Desktop app, press Download JSON.")}</li>
              <li>{t("Press Import from Downloads (or paste the client id and secret below).")}</li>
              <li>{t("Press Connect YouTube and allow uploads.")}</li>
            </ol>
            <div className="flex flex-wrap gap-2">
              <Button small disabled={busy === "imp"} onClick={() => run("imp", () => post("/api/crosspost/youtube/client/import"))}>
                {t("Import from Downloads")}{yt.client_file_in_downloads ? ` (${yt.client_file_in_downloads})` : ""}
              </Button>
              <Button small kind="primary" disabled={!yt.has_client || busy === "con"}
                onClick={() => run("con", async () => { const r = await post("/api/crosspost/youtube/connect"); window.open(r.url, "_blank"); })}>
                {t("Connect YouTube")}
              </Button>
            </div>
            <details className="text-muted">
              <summary className="cursor-pointer">{t("Paste the client id and secret instead")}</summary>
              <div className="mt-2 grid gap-2 md:grid-cols-2">
                <Secret label="Client ID" value={id} onChange={setId} placeholder="…apps.googleusercontent.com" />
                <Secret label="Client secret" value={sec} onChange={setSec} />
              </div>
              <div className="mt-2"><Button small disabled={!id || !sec || busy === "cli"}
                onClick={() => run("cli", async () => { await post("/api/crosspost/youtube/client", { client_id: id, client_secret: sec }); setId(""); setSec(""); })}>{t("Save")}</Button></div>
            </details>
          </div>
        )}
        {!viaUP && yt.connected && yt.stats && (
          <div className="rounded-[8px] border border-line p-2.5 text-[12.5px]">
            <div className="mb-1 font-medium">{t("Road to YouTube money")}</div>
            <div className="flex flex-wrap gap-x-4 gap-y-1 text-muted">
              <span>{t("Subscribers")}: <b className="text-ink"><bdi>{(yt.stats.subscribers ?? 0).toLocaleString()}</bdi></b> / 500 · 1,000</span>
              <span>{t("Videos")}: <b className="text-ink"><bdi>{yt.stats.videos ?? 0}</bdi></b></span>
              <span>{t("All-time views")}: <b className="text-ink"><bdi>{(yt.stats.views ?? 0).toLocaleString()}</bdi></b></span>
            </div>
            <div className="mt-2 grid gap-1.5">
              {([["Watch hours of long videos (365 days)", "long_form_watch_hours_365d"], ["Shorts views (90 days)", "shorts_views_90d"]] as const).map(([label, key]) => {
                const p = d.ypp?.ads?.progress?.[key];
                return (
                  <div key={key}>
                    <div className="flex justify-between gap-3"><span className="text-muted">{t(label)}</span>
                      <b><bdi>{p?.have == null ? "N/A" : Number(p.have).toLocaleString()} / {p?.need == null ? "-" : Number(p.need).toLocaleString()}</bdi></b></div>
                    <div className="mt-0.5 h-1.5 overflow-hidden rounded-full bg-surface2"><div className="h-full rounded-full bg-accent" style={{ width: `${Math.min(100, p?.percent ?? 0)}%` }} /></div>
                  </div>
                );
              })}
            </div>
            <div className="mt-2 text-[11.5px] text-muted">{t("One of the two is enough, with 1,000 subscribers. Doubles on 1 Feb 2027. Approximate; the Earn page in YouTube Studio is the official number.")}</div>
            {d.pacing && <div className="mt-1 text-[11.5px] text-muted">{t("Uploads in the last 24 hours")}: <bdi>{d.pacing.last_24h} / {d.pacing.hard_cap}</bdi>. {t("More than that in one day and the extra videos get almost no views, so they wait.")}</div>}
          </div>
        )}
        {!viaUP && yt.connected && (
          <div className="space-y-2">
            {yt.can_edit ? (
              <div className="flex flex-wrap items-center gap-2">
                <Button small disabled={busy === "ref"} onClick={() => run("ref", async () => {
                  const r = await post("/api/crosspost/youtube/refresh", { limit: 60 }); setNote(`${t("Updated")}: ${r.updated} · ${t("left")}: ${r.left}`); })}>
                  {t("Update titles on YouTube")}
                </Button>
                {note && <span className="text-[12px] text-muted">{note}</span>}
              </div>
            ) : (
              <div className="rounded-[8px] border border-line p-2 text-[12.5px] text-muted">
                {t("Connect YouTube once more to let the app fix the titles of Shorts already posted.")}
                <div className="mt-1.5"><Button small kind="primary" disabled={busy === "con"}
                  onClick={() => run("con", async () => { const r = await post("/api/crosspost/youtube/connect"); window.open(r.url, "_blank"); })}>{t("Connect YouTube")}</Button></div>
              </div>
            )}
            <Button small kind="ghost" disabled={busy === "dis"} onClick={() => run("dis", () => post("/api/crosspost/youtube/disconnect"))}>{t("Disconnect")}</Button>
          </div>
        )}
        {err && <div className="text-bad">{err}</div>}
      </div>
    </Card>
  );
}

function TikTokCard({ d, reload }: { d: any; reload: () => void }) {
  const { t } = useI18n();
  const tt = d.tiktok;
  const { busy, err, run } = useAct(reload);
  const [key, setKey] = useState(""); const [sec, setSec] = useState("");
  const save = (k: string, v: any) => run(k, () => post("/api/crosspost/settings", { [k]: v }));
  const viaUP = d.settings.crosspost_tiktok_via === "upload_post";
  return (
    <Card title="TikTok" right={<Toggle on={!!d.settings.crosspost_tiktok} onChange={(v) => save("tiktok", v)} />}>
      <div className="space-y-3 text-[13px]">
        <div>
          {viaUP ? <Flag state={d.upload_post.connected ? "go" : "wait"} label={d.upload_post.connected ? t("Through Upload-Post") : t("Upload-Post not connected")} />
            : tt.connected ? <Flag state="go" label={<>{t("Connected")}: <bdi>{tt.account}</bdi></>} />
              : tt.expired ? <Flag state="stop" label={t("Connection expired - connect again")} />
                : <Flag state="wait" label={t("Not connected")} />}
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-muted">{t("Route")}</span>
          <Select value={d.settings.crosspost_tiktok_via || "tiktok_app"} onChange={(v) => save("tiktok_via", v)}
            options={[["tiktok_app", "To your TikTok inbox (free)"], ["upload_post", "Upload-Post (posts by itself)"]]} />
        </div>
        <p className="text-muted">{viaUP
          ? t("Upload-Post posts it publicly with no tap from you. Its TikTok access needs a paid Upload-Post plan.")
          : t("TikTok only lets its approved apps post by themselves. Your own app sends the video to your TikTok inbox: TikTok notifies you, you press Post.")}</p>
        {!viaUP && !tt.connected && (
          <div className="space-y-2 rounded-[10px] border border-line p-3">
            <div className="font-medium">{t("Connect TikTok")}</div>
            <ol className="list-decimal space-y-1 ps-5 text-muted">
              <li>{t("On developers.tiktok.com create an app with Login Kit (Desktop) and the Content Posting API.")}</li>
              <li>{t("Add this redirect URI in Login Kit:")} <span className="inline-flex items-center gap-1 font-mono text-[12px] text-ink"><bdi className="break-all">{tt.redirect_uri}</bdi><Copy text={tt.redirect_uri} /></span></li>
              <li>{t("Paste the client key and secret, then press Connect TikTok.")}</li>
            </ol>
            <div className="grid gap-2 md:grid-cols-2">
              <Secret label="Client key" value={key} onChange={setKey} />
              <Secret label="Client secret" value={sec} onChange={setSec} />
            </div>
            <div className="flex flex-wrap gap-2">
              <Button small disabled={!key || !sec || busy === "cli"}
                onClick={() => run("cli", async () => { await post("/api/crosspost/tiktok/client", { client_key: key, client_secret: sec }); setKey(""); setSec(""); })}>{t("Save")}</Button>
              <Button small kind="primary" disabled={!tt.has_client || busy === "con"}
                onClick={() => run("con", async () => { const r = await post("/api/crosspost/tiktok/connect"); window.open(r.url, "_blank"); })}>{t("Connect TikTok")}</Button>
            </div>
          </div>
        )}
        {!viaUP && tt.connected && (
          <Button small kind="ghost" disabled={busy === "dis"} onClick={() => run("dis", () => post("/api/crosspost/tiktok/disconnect"))}>{t("Disconnect")}</Button>
        )}
        {err && <div className="text-bad">{err}</div>}
      </div>
    </Card>
  );
}

function UploadPostCard({ d, reload }: { d: any; reload: () => void }) {
  const { t } = useI18n();
  const { busy, err, run } = useAct(reload);
  const [key, setKey] = useState(""); const [user, setUser] = useState("");
  const up = d.upload_post;
  const used = d.settings.crosspost_tiktok_via === "upload_post" || d.settings.crosspost_youtube_via === "upload_post";
  if (!used && !up.connected) return null;
  return (
    <Card title="Upload-Post">
      <div className="space-y-3 text-[13px]">
        {up.connected ? (
          <div className="flex items-center gap-3"><Flag state="go" label={<>{t("Connected")}: <bdi>{up.user}</bdi></>} />
            <Button small kind="ghost" disabled={busy === "dis"} onClick={() => run("dis", () => post("/api/crosspost/upload-post/disconnect"))}>{t("Disconnect")}</Button></div>
        ) : (
          <>
            <p className="text-muted">{t("Connect TikTok/YouTube inside your Upload-Post account, then paste its API key and the profile name here.")}</p>
            <div className="grid gap-2 md:grid-cols-2">
              <Secret label="API key" value={key} onChange={setKey} />
              <Field label={t("Profile name")}><input value={user} onChange={(e) => setUser(e.target.value)}
                className="w-full rounded-[8px] border border-line bg-surface px-2.5 py-1.5 text-[13px]" /></Field>
            </div>
            <Button small kind="primary" disabled={!key || !user || busy === "up"}
              onClick={() => run("up", async () => { await post("/api/crosspost/upload-post", { api_key: key, user }); setKey(""); })}>{t("Save")}</Button>
          </>
        )}
        {d.settings.crosspost_tiktok_via === "upload_post" && (
          <div className="flex flex-wrap items-center gap-3">
            <span className="text-muted">{t("TikTok")}</span>
            <Select value={d.settings.crosspost_tiktok_mode || "direct"} onChange={(v) => run("m", () => post("/api/crosspost/settings", { tiktok_mode: v }))}
              options={[["direct", "Post right away"], ["draft", "Send to TikTok drafts"]]} />
          </div>
        )}
        {err && <div className="text-bad">{err}</div>}
      </div>
    </Card>
  );
}

function PlatformCell({ m, p, connected, reload }: { m: any; p: "youtube" | "tiktok"; connected: boolean; reload: () => void }) {
  const { t } = useI18n();
  const ps: PS = m.platforms[p] || {};
  const { busy, err, run } = useAct(reload);
  const s = ps.status;
  const canSend = connected && !m.deleted && (!s || ["held", "failed", "skipped"].includes(s));
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap items-center gap-1.5">
        {s ? <Badge tone={TONE[s] || "muted"} title={ps.error || ps.note || ""}>{t(STATUS_LABEL[s] || s)}</Badge> : <span className="text-[12px] text-muted">—</span>}
        {ps.url && <a href={ps.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-0.5 text-[12px] underline">{t("Open")}<ExternalLink size={11} /></a>}
      </div>
      {(ps.error || (s === "held" && ps.note)) && <div className="max-w-[260px] text-[11.5px] text-muted">{t(ps.error || ps.note || "")}</div>}
      {(canSend || s === "held") && (
        <div className="flex gap-1.5">
          {canSend && <Button small disabled={busy === "s"} onClick={() => run("s", () => post(`/api/crosspost/items/${m.id}/${p}/send`))}>{t("Post now")}</Button>}
          {s === "held" && <Button small kind="ghost" disabled={busy === "k"} onClick={() => run("k", () => post(`/api/crosspost/items/${m.id}/${p}/skip`))}>{t("Skip")}</Button>}
        </div>
      )}
      {err && <div className="text-[11.5px] text-bad">{err}</div>}
    </div>
  );
}

export default function CrossPost() {
  const { t } = useI18n();
  const { data: d, loading, reload } = useApi<any>("/api/crosspost", [], 15000);
  const { busy, err, run } = useAct(reload);
  const [arm, setArm] = useState(false);
  if (loading && !d) return <Loading />;
  if (!d) return <Empty>{t("Could not load cross-post.")}</Empty>;
  const ytOk = d.settings.crosspost_youtube_via === "upload_post" ? d.upload_post.connected : d.youtube.connected;
  const ttOk = d.settings.crosspost_tiktok_via === "upload_post" ? d.upload_post.connected : d.tiktok.connected;
  const save = (k: string, v: any) => run(k, () => post("/api/crosspost/settings", { [k]: v }));
  const master = async () => {
    if (d.enabled) return save("enabled", false);
    if (!arm) { setArm(true); return; }
    setArm(false); await save("enabled", true);
  };
  return (
    <Page title={t("Cross-post")} subtitle={t("Every Reel you post on Instagram also goes to your YouTube (as a Short) and TikTok.")}
      actions={<Button small onClick={() => run("scan", () => post("/api/crosspost/scan-now"))} disabled={busy === "scan"}>{t("Check for new Reels")}</Button>}>
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="flex items-center gap-2 text-[15px] font-semibold">
              <Flag state={d.enabled ? (d.autopilot ? "go" : "stop") : "off"} pulse={d.enabled && d.autopilot} />
              {d.enabled ? t("Cross-post is on") : t("Cross-post is off")}
            </div>
            <div className="text-[12.5px] text-muted">
              {d.enabled ? <>{t("New Reels since")} <bdi>{ago(d.since)}</bdi> · {t("waits {n} min after you post").replace("{n}", String(d.settings.crosspost_delay_min))}</>
                : t("When on, Reels you post from now on go out by themselves. Older Reels: press Post now on each.")}
            </div>
            {d.enabled && !d.autopilot && <div className="text-[12.5px] text-bad">{t("Autopilot is off: nothing is sent")}</div>}
          </div>
          <Button kind={d.enabled ? "default" : "primary"} onClick={master} disabled={busy === "enabled"}>
            {d.enabled ? t("Turn off") : arm ? t("Press again to turn on") : t("Turn on")}
          </Button>
        </div>
        {err && <div className="mt-2 text-[12.5px] text-bad">{err}</div>}
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <YouTubeCard d={d} reload={reload} />
        <TikTokCard d={d} reload={reload} />
      </div>
      <UploadPostCard d={d} reload={reload} />

      <Section title={t("Rules")}>
        <div className="grid gap-px overflow-hidden rounded-[10px] border border-line bg-line md:grid-cols-2 xl:grid-cols-4">
          <div className="space-y-1 bg-surface px-4 py-3">
            <div className="text-[13.5px] font-medium">{t("Wait after you post")}</div>
            <div className="text-[12.5px] text-muted">{t("Time to delete a mistake before it goes out.")}</div>
            <Select value={String(d.settings.crosspost_delay_min ?? 15)} onChange={(v) => save("delay_min", Number(v))}
              options={[["0", "No wait"], ["5", "5 min"], ["15", "15 min"], ["30", "30 min"], ["60", "1 hour"]]} />
          </div>
          <div className="space-y-1 bg-surface px-4 py-3">
            <div className="text-[13.5px] font-medium">{t("Reels with Instagram music")}</div>
            <div className="text-[12.5px] text-muted">{t("Instagram gives no file for them, and that music is not licensed for YouTube/TikTok.")}</div>
            <Select value={d.settings.crosspost_music || "hold"} onChange={(v) => save("music", v)}
              options={[["hold", "Wait for me"], ["skip", "Skip them"], ["post", "Send anyway"]]} />
          </div>
          <div className="space-y-1 bg-surface px-4 py-3">
            <div className="text-[13.5px] font-medium">{t("Older Reels to YouTube each day")}</div>
            <div className="text-[12.5px] text-muted">{t("Most liked first, quietly (no notification to subscribers).")}</div>
            <Select value={String(d.settings.crosspost_backfill_per_day ?? 0)} onChange={(v) => save("backfill_per_day", Number(v))}
              options={[["0", "Off"], ["5", "5 a day"], ["10", "10 a day"], ["15", "15 a day"], ["20", "20 a day"]]} />
          </div>
          <div className="flex items-start justify-between gap-3 bg-surface px-4 py-3">
            <div><div className="text-[13.5px] font-medium">{t("Trial reels too")}</div>
              <div className="text-[12.5px] text-muted">{t("Off: only Reels your followers see.")}</div></div>
            <Toggle on={!!d.settings.crosspost_include_trials} onChange={(v) => save("include_trials", v)} />
          </div>
        </div>
      </Section>

      <Section title={t("Your Reels")} hint={t("Newest first. Each Reel shows where it went.")}>
        {!d.items.length ? <Empty>{t("No Reels yet.")}</Empty> : (
          <div className="overflow-hidden rounded-[10px] border border-line">
            {d.items.map((m: any) => (
              <div key={m.id} className="grid grid-cols-[56px_1fr] gap-3 border-b border-line bg-surface px-3 py-3 last:border-b-0 md:grid-cols-[56px_1fr_200px_200px]">
                <Thumb src={m.thumbnail_url} className="h-[72px] w-[56px] rounded-[6px] object-cover" />
                <div className="min-w-0 space-y-1">
                  <div className="line-clamp-2 text-[13px]"><bdi>{m.caption || t("(no caption)")}</bdi></div>
                  <div className="flex flex-wrap items-center gap-1.5 text-[11.5px] text-muted">
                    <span>{ago(m.timestamp)}</span>
                    {m.music && <Badge tone="warn">{t("Instagram music")}</Badge>}
                    {m.trial && <Badge>{t("Trial")}</Badge>}
                    {m.deleted && <Badge tone="bad">{t("deleted on Instagram")}</Badge>}
                    {m.has_library_original && <Badge tone="best" title={t("Your original file is in the Library")}>{t("Original file")}</Badge>}
                    {!m.auto && m.why_not_auto && !m.deleted && <span>· {t(m.why_not_auto)}</span>}
                    {m.permalink && <a href={m.permalink} target="_blank" rel="noreferrer" className="underline">Instagram</a>}
                  </div>
                </div>
                <div className="col-start-2 md:col-start-auto"><div className="mb-0.5 text-[11px] uppercase tracking-wide text-muted">YouTube</div>
                  <PlatformCell m={m} p="youtube" connected={ytOk} reload={reload} /></div>
                <div className="col-start-2 md:col-start-auto"><div className="mb-0.5 text-[11px] uppercase tracking-wide text-muted">TikTok</div>
                  <PlatformCell m={m} p="tiktok" connected={ttOk} reload={reload} /></div>
              </div>
            ))}
          </div>
        )}
      </Section>
    </Page>
  );
}
