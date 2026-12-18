import { useEffect, useRef, useState } from "react";
import { ApiError, bh, patch, post, useApi } from "../api";
import { Badge, Button, Card, Empty, Loading, Page, ProgressBar, Thumb } from "../components/ui";

// owner 2026-12-15: "I just give it the videos. It analyses and understands them, finds the strongest cut, the best
// caption, the tags and the collaborators, and uploads with my approval. The video keeps 100% of its quality."
const STAGE: Record<string, [string, "ok" | "bad" | "muted" | "accent" | "warn"]> = {
  queued: ["Received · وصل", "muted"], analyzing: ["Watching · يحلل", "accent"], editing: ["Cutting · يمنتج", "accent"],
  writing: ["Writing · يكتب", "accent"], collabs: ["Collabs · التعاون", "accent"], scheduling: ["Timing · التوقيت", "accent"],
  ready: ["Needs your OK · ينتظر موافقتك", "warn"], approved: ["Approved · موافق عليه", "ok"], published: ["Published · انتشر", "ok"],
  rejected: ["Skipped · تخطيته", "muted"], failed: ["Problem · مشكلة", "bad"],
};
const mb = (b?: number) => (b ? `${(b / 1e6).toFixed(0)} MB` : "");
const mbps = (b?: number) => (b ? `${(b / 1e6).toFixed(0)} Mbps` : "");

export default function Studio() {
  const { data, loading, reload } = useApi<any>("/api/company", [], 5000);
  const [open, setOpen] = useState<number | null>(null);
  const [msg, setMsg] = useState("");
  if (loading) return <Loading />;
  const prods = data?.productions || [];
  const waiting = prods.filter((p: any) => p.stage === "ready");
  return (
    <Page title="Studio · الشركة"
      subtitle="Your AI team turns each raw video into a ready Reel: analysis, strongest cut, caption, tags, Collab ideas, posting time. Nothing is uploaded until you approve it. Quality: the original file is uploaded untouched; a cut is made at the same resolution, frame rate and colour, visually lossless."
      actions={data?.inbox ? <Badge tone="ok" title={data.inbox.path}>Inbox · المجلد: {data.inbox.path}</Badge>
        : <Button kind="primary" onClick={async () => { const r = await post("/api/company/inbox"); setMsg(`✓ Drop your videos in: ${r.path} · حط فيديوهاتك في هالمجلد`); reload(); }}>Create my studio folder · سوّ لي مجلد</Button>}>
      {msg && <Card><div className="text-sm text-ok" dir="auto">{msg}</div></Card>}
      <Footer d={data} />
      <Card title="The team · الموظفين">
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {(data?.team || []).map((e: any) => (
            <div key={e.key} className="rounded-lg bg-surface2 p-3">
              <div className="flex items-center justify-between">
                <div className="font-medium">{e.title} · <span dir="rtl">{e.title_ar}</span></div>
                {e.working ? <Badge tone="accent">● working</Badge> : <Badge>idle</Badge>}
              </div>
              <div className="mt-1 text-xs text-muted">{e.does}</div>
              <div className="mt-1 text-xs text-muted">{e.steps_24h} step(s) in 24 h</div>
            </div>
          ))}
        </div>
      </Card>
      <Card title={`Waiting for you · ينتظر موافقتك (${waiting.length})`}>
        {!waiting.length ? <Empty>Nothing to approve. Drop a video in your studio folder, or press "Send to studio" on any video in Media Library.</Empty> :
          <div className="space-y-2">{waiting.map((p: any) => <Row key={p.id} p={p} onOpen={() => setOpen(open === p.id ? null : p.id)} />)}</div>}
        {waiting.map((p: any) => open === p.id && <ApprovalCard key={`c${p.id}`} id={p.id} mode={data?.publishing_mode} done={() => { setOpen(null); reload(); }} />)}
      </Card>
      <Card title="All videos · كل الفيديوهات">
        {!prods.length ? <Empty>No videos yet.</Empty> : <div className="space-y-2">{prods.filter((p: any) => p.stage !== "ready").map((p: any) => <Row key={p.id} p={p} onOpen={() => setOpen(open === p.id ? null : p.id)} />)}</div>}
        {prods.filter((p: any) => p.stage !== "ready").map((p: any) => open === p.id && <Timeline key={`t${p.id}`} id={p.id} reload={reload} />)}
      </Card>
    </Page>
  );
}

function Row({ p, onOpen }: { p: any; onOpen: () => void }) {
  const [label, tone] = STAGE[p.stage] || [p.stage, "muted"];
  return (
    <button onClick={onOpen} className="flex w-full items-center gap-3 rounded-lg bg-surface2 p-2 text-left">
      <Thumb src={p.thumb} className="h-14 w-10 shrink-0" />
      <div className="min-w-0 flex-1">
        <div className="truncate font-medium">{p.filename}</div>
        <div className="truncate text-xs text-muted" dir="auto">{p.last_step?.step}{p.last_step?.note ? ` — ${p.last_step.note}` : ""}</div>
        <div className="text-xs text-muted">{p.probe?.width}×{p.probe?.height} · {p.probe?.fps} fps · {mbps(p.probe?.bit_rate)} · {mb(p.probe?.size)}</div>
        {p.error && p.stage !== "published" && <div className="text-xs text-bad" dir="auto">{p.error}</div>}
        {p.progress && p.progress.pct < 100 && !["failed", "rejected", "published"].includes(p.stage) && <ProgressBar pct={p.progress.pct} step={p.progress.step} />}
      </div>
      <Badge tone={tone}>{label}</Badge>
    </button>
  );
}

function Timeline({ id, reload }: { id: number; reload: () => void }) {
  const { data } = useApi<any>(`/api/company/productions/${id}`, [id]);
  if (!data) return null;
  return (
    <div className="mt-2 rounded-lg border border-line p-3 text-sm">
      {(data.steps || []).map((s: any, i: number) => (
        <div key={i} className="flex gap-2" dir="auto"><span className="text-muted">{bh(s.at)}</span><b>{s.employee}</b><span>{s.step}</span>{s.note && <span className="text-muted">— {s.note}</span>}</div>
      ))}
      {["failed", "rejected"].includes(data.stage) && <div className="mt-2"><Button small onClick={async () => { await post(`/api/company/productions/${id}/retry`); reload(); }}>Try again · جرب مرة ثانية</Button></div>}
    </div>
  );
}

function ApprovalCard({ id, mode, done }: { id: number; mode: string; done: () => void }) {
  const { data } = useApi<any>(`/api/company/productions/${id}`, [id]);
  const [cut, setCut] = useState<number | null>(null);
  const [caption, setCaption] = useState("");
  const [collabs, setCollabs] = useState("");
  const [tags, setTags] = useState("");
  const [when, setWhen] = useState("");
  const [trial, setTrial] = useState(false);
  const [cover, setCover] = useState<string>("");
  const [err, setErr] = useState("");
  const [needEnable, setNeedEnable] = useState(mode === "prepare_only");
  const inited = useRef<number | null>(null);
  useEffect(() => {
    // Fill the form once per video. The page auto-refreshes, and re-filling here used to wipe the owner's edits
    // (time, "Now", caption, cut) back to the suggestions every refresh.
    if (!data || inited.current === id) return;
    inited.current = id;
    setCut(data.best_preview_id ?? null);
    const best = (data.options || []).find((o: any) => o.preview_id === (data.best_preview_id ?? null));
    if (best?.cover_s != null) setCover(String(best.cover_s));
    setCaption(data.captions?.[0]?.text || "");
    setCollabs((data.collaborators || []).map((c: any) => "@" + c.username).join(" "));
    setTags((data.user_tags || []).map((c: any) => "@" + c.username).join(" "));
    if (data.suggested_time) {
      // iso() may already carry "Z" or an offset; only add "Z" to a naive timestamp, and never crash on a bad one
      const raw = String(data.suggested_time);
      const t = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(raw) ? raw : raw + "Z").getTime();
      if (!Number.isNaN(t)) setWhen(new Date(t + 3 * 3600e3).toISOString().slice(0, 16));
    }
  }, [data]);
  if (!data) return <Loading />;
  const send = async (enable: boolean) => {
    setErr("");
    try {
      await post(`/api/company/productions/${id}/approve`, { preview_id: cut, caption, collaborators: collabs.split(/[\s,]+/).filter(Boolean),
        user_tags: tags.split(/[\s,]+/).filter(Boolean), scheduled_for: when || null, trial, enable_publishing: enable,
        cover_s: cover === "" ? null : Number(cover) });
      done();
    } catch (e: any) {
      if (e instanceof ApiError && e.status === 409) setNeedEnable(true); else setErr(e.message || String(e));
    }
  };
  return (
    <div className="mt-3 space-y-3 rounded-xl border border-accent p-3">
      <div className="text-sm font-medium">1 · Which version · أي نسخة</div>
      <div className="grid gap-2 sm:grid-cols-2">
        {(data.options || []).map((o: any) => (
          <label key={String(o.preview_id)} className={`block cursor-pointer rounded-lg p-2 ${cut === o.preview_id ? "bg-accent/20 ring-1 ring-accent" : "bg-surface2"}`}>
            <input type="radio" className="mr-2" checked={cut === o.preview_id} onChange={() => { setCut(o.preview_id); if (o.cover_s != null) setCover(String(o.cover_s)); }} />
            <b>{o.label}</b> {o.duration ? <span className="text-xs text-muted">{o.duration}s</span> : null}
            {o.preview_id === null && <Badge tone="ok">100% original</Badge>}
            <div className="text-xs text-muted" dir="auto">{o.why}</div>
            {o.url && <video src={o.url} controls preload="metadata" className="mt-1 max-h-72 w-full rounded" />}
          </label>
        ))}
      </div>
      <div className="flex items-center gap-2 text-sm"><b>Cover · الغلاف</b> at second
        <input type="number" min={0} step={0.1} value={cover} onChange={(e) => setCover(e.target.value)} className="w-20 rounded-lg bg-surface2 p-1" />
        <span className="text-xs text-muted">suggested: the strongest moment · أقوى لحظة</span></div>
      <div className="text-sm font-medium">2 · Caption · الكابشن</div>
      <div className="flex flex-wrap gap-1">{(data.captions || []).map((c: any, i: number) => <Button key={i} small onClick={() => setCaption(c.text)}>Option {i + 1}</Button>)}</div>
      <textarea dir="auto" value={caption} onChange={(e) => setCaption(e.target.value)} rows={6} className="w-full rounded-lg bg-surface2 p-2 text-sm" />
      <div className="text-xs text-muted">{caption.length}/2200</div>
      <div className="grid gap-2 sm:grid-cols-2">
        <div><div className="text-sm font-medium">3 · Collab (max 3) · تعاون</div>
          <input value={collabs} onChange={(e) => setCollabs(e.target.value)} placeholder="@username" className="w-full rounded-lg bg-surface2 p-2 text-sm" />
          {(data.collaborators || []).map((c: any) => <div key={c.username} className="text-xs text-muted" dir="auto">@{c.username}: {c.why}</div>)}
          <div className="text-xs text-muted">Each person gets an invite in their app and must accept.</div></div>
        <div><div className="text-sm font-medium">4 · Tag people · منشن</div>
          <input value={tags} onChange={(e) => setTags(e.target.value)} placeholder="@username" className="w-full rounded-lg bg-surface2 p-2 text-sm" />
          {(data.user_tags || []).map((c: any) => <div key={c.username} className="text-xs text-muted" dir="auto">@{c.username}: {c.why}</div>)}</div>
      </div>
      <div className="text-sm font-medium">5 · When · متى</div>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <input type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} className="rounded-lg bg-surface2 p-2" />
        <Button small onClick={() => setWhen("")}>Now · الحين</Button>
        <label className="flex items-center gap-1"><input type="checkbox" checked={trial} onChange={(e) => setTrial(e.target.checked)} /> Trial Reel</label>
        {trial && <div className="text-xs text-red-400">Not available through the API: Instagram would post it to everyone. Post Trial Reels from the Instagram app. · غير متاح من البرنامج، انشره كـ Trial من تطبيق إنستقرام</div>}
      </div>
      <div className="text-xs text-muted" dir="auto">{data.time_note} · Bahrain time</div>
      {err && <div className="text-sm text-bad" dir="auto">{err}</div>}
      {needEnable ? (
        <div className="rounded-lg bg-surface2 p-2 text-sm" dir="auto">
          Publishing is set to "prepare only". Allow uploads <b>only with your approval</b>? (nothing ever goes out without a card like this) ·
          تسمح بالرفع بس بموافقتك؟
          <div className="mt-2"><Button kind="primary" onClick={() => send(true)}>Yes, approve and upload · وافق وارفع</Button></div>
        </div>
      ) : (
        <div className="flex gap-2">
          <Button kind="primary" onClick={() => send(false)}>Approve · وافق {when ? "(scheduled)" : "and upload now"}</Button>
          <Button onClick={async () => { await post(`/api/company/productions/${id}/retry`); done(); }}>Make new options · سوّ خيارات جديدة</Button>
          <Button kind="ghost" onClick={async () => { await post(`/api/company/productions/${id}/reject`); done(); }}>Skip · تخطى</Button>
        </div>
      )}
    </div>
  );
}

function Footer({ d }: { d: any }) {
  const [txt, setTxt] = useState<string>(d?.caption_footer || "");
  const [n, setN] = useState<number>(d?.extra_hashtags ?? 4);
  const [ok, setOk] = useState(false);
  return (
    <Card title="Caption ending · نهاية الكابشن">
      <div className="text-xs text-muted">Every studio caption ends with exactly this, plus a few hashtags picked for each video. · كل كابشن ينتهي بهذا، وبعده هاشتاقات تناسب الفيديو</div>
      <textarea dir="ltr" rows={5} value={txt} onChange={(e) => { setTxt(e.target.value); setOk(false); }} className="mt-2 w-full rounded-lg bg-surface2 p-2 text-sm" />
      <div className="mt-1 flex items-center gap-2 text-sm">Extra hashtags per video
        <input type="number" min={0} max={10} value={n} onChange={(e) => { setN(Number(e.target.value)); setOk(false); }} className="w-16 rounded-lg bg-surface2 p-1" />
        <Button small kind="primary" onClick={async () => { await patch("/api/settings", { "company.caption_footer": txt, "company.extra_hashtags": n }); setOk(true); }}>Save · حفظ</Button>
        {ok && <span className="text-ok">✓</span>}</div>
    </Card>
  );
}
