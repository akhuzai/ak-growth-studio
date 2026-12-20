import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Check, ExternalLink, Sparkles, X } from "lucide-react";
import { bh, patch, post, useApi } from "../api";
import { Badge, Button, Card, Drawer, Empty, Flag, Loading, Meter, Page, Section, Stat, Tabs, Thumb, Toggle } from "../components/ui";
import { useI18n } from "../i18n";

const TIER_TONE: Record<string, string> = { first_time: "muted", returning: "accent", regular: "ok", superfan: "best" };
const HINT: Record<string, string> = { camera: "The answer, e.g. Insta360 X5", car: "The answer, e.g. Porsche 911 GT3 RS", location: "The answer, e.g. Bahrain International Circuit",
  mount: "The answer, e.g. suction mount on the door", editing: "The answer, e.g. CapCut", race: "The answer, e.g. 9.8 s quarter mile" };
const STYLE: Record<string, string> = { emoji: "Emoji only", short: "Short text", question: "Asks back", long: "Longer text" };

function Switches({ sw, reload }: { sw: any; reload: () => void }) {
  const { t } = useI18n();
  const set = async (k: string, v: boolean) => { await patch("/api/settings", { [`comments.${k}`]: v }); reload(); };
  const rows: [string, string, string][] = [
    ["brain", "Think before replying", "Reads who is talking, the post right now, the whole account and your approved rules before each reply."],
    ["self_check", "Self-check every written reply", "A second careful read before posting: does it answer, is it generic, does it invent anything."],
    ["smart_like_pacing", "Smart like pacing", "Spreads likes over the hour instead of bursts, slows down after an Instagram block and speeds up again on clean days."],
    ["pause_on_negative_spike", "Pause replies during a pile-on", "Many negative comments on one post: no automatic replies there for 6 hours, and you get a notification."],
  ];
  return (
    <div className="grid gap-px overflow-hidden rounded-[10px] border border-line bg-line md:grid-cols-2">
      {rows.map(([k, title, hint]) => (
        <div key={k} className="flex items-start justify-between gap-3 bg-surface px-4 py-3">
          <div><div className="text-[13.5px] font-medium">{t(title)}</div><div className="text-[12.5px] text-muted">{t(hint)}</div></div>
          <Toggle on={!!sw?.[k]} onChange={(v) => set(k, v)} />
        </div>
      ))}
    </div>
  );
}

function TeachMe() {
  const { t } = useI18n();
  const gaps = useApi<any[]>("/api/brain/gaps", []);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [done, setDone] = useState<Record<string, string>>({});
  if (gaps.loading) return <Loading />;
  if (!gaps.data?.length) return <Empty>{t("Nothing to teach right now. When people ask something the brain does not know (the car, the camera, the place), it shows up here.")}</Empty>;
  return (
    <div className="grid gap-3 lg:grid-cols-2">
      {gaps.data.map((g: any) => {
        const key = `${g.media_id}:${g.topic}`;
        return (
          <div key={key} className="card flex gap-3 p-3.5">
            <Thumb src={g.post?.thumbnail_url} className="h-24 w-16 shrink-0 rounded-md" />
            <div className="min-w-0 flex-1 space-y-2">
              <div className="flex flex-wrap items-center gap-2">
                <b className="text-[15px] font-semibold capitalize">{t(g.topic)}</b>
                <Badge tone="warn">{t("{n} asked").replace("{n}", String(g.count))}</Badge>
                {g.per_video && <span className="text-[12px] text-muted">{t("for this post only")}</span>}
              </div>
              <div className="line-clamp-1 text-[12.5px] text-muted" dir="auto">{g.post?.caption || t("Post")}</div>
              <div className="space-y-0.5">{g.examples.map((e: any, i: number) => <div key={i} className="truncate text-[13px]" dir="auto"><span className="text-muted"><bdi>@{e.username}</bdi>:</span> {e.text}</div>)}</div>
              {done[key] ? <div className="text-[13px] text-ok">✓ {done[key]}</div> : (
                <div className="flex gap-2">
                  <input value={answers[key] || ""} onChange={(e) => setAnswers({ ...answers, [key]: e.target.value })} dir="auto"
                    placeholder={t(HINT[g.topic] || "Your answer")} />
                  <Button kind="primary" small disabled={!(answers[key] || "").trim()} onClick={async () => {
                    const r = await post("/api/brain/teach", { topic: g.topic, answer: answers[key], media_id: g.media_id });
                    setDone({ ...done, [key]: t("Saved. {n} comments will be answered again.").replace("{n}", String(r.answered_again)) });
                  }}>{t("Teach")}</Button>
                </div>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function Lessons() {
  const { t } = useI18n();
  const all = useApi<any[]>("/api/brain/lessons", []);
  const [rule, setRule] = useState("");
  const [edit, setEdit] = useState<Record<number, string>>({});
  const list = all.data || [];
  const pending = list.filter((x) => x.state === "pending"), approved = list.filter((x) => x.state === "approved"), rejected = list.filter((x) => x.state === "rejected");
  return (
    <div className="space-y-6">
      <Card title={t("Add your own rule")}>
        <div className="flex gap-2">
          <input value={rule} onChange={(e) => setRule(e.target.value)} dir="auto" placeholder={t("e.g. Never promise a part 2 date")} />
          <Button kind="primary" disabled={rule.trim().length < 4} onClick={async () => { await post("/api/brain/lessons", { text: rule }); setRule(""); all.reload(); }}>{t("Add rule")}</Button>
        </div>
        <p className="mt-1.5 text-[12px] text-muted">{t("Your rules are used in every reply from now on.")}</p>
      </Card>
      <Section title={t("Waiting for your approval")} hint={t("Lessons the brain drew from your corrections and from replies you deleted. Nothing is used until you approve it.")}>
        {!pending.length ? <Empty>{t("No new lessons. They appear after you correct or delete a few replies.")}</Empty> : (
          <div className="space-y-2">
            {pending.map((x) => (
              <div key={x.id} className="card space-y-2 p-3.5">
                <input value={edit[x.id] ?? x.rule} onChange={(e) => setEdit({ ...edit, [x.id]: e.target.value })} dir="auto" className="!text-[14px]" />
                {x.evidence?.why && <div className="text-[12.5px] text-muted" dir="auto">{t("Why")}: {x.evidence.why}{x.evidence.applies_to ? ` (${x.evidence.applies_to})` : ""}</div>}
                <div className="flex gap-2">
                  <Button small kind="primary" onClick={async () => { await post(`/api/brain/lessons/${x.id}/approve`, { text: edit[x.id] ?? null }); all.reload(); }}><Check size={13} /> {t("Approve")}</Button>
                  <Button small onClick={async () => { await post(`/api/brain/lessons/${x.id}/reject`); all.reload(); }}><X size={13} /> {t("Reject")}</Button>
                </div>
              </div>
            ))}
          </div>
        )}
      </Section>
      <Section title={t("Rules in use")} hint={t("Every reply follows these.")}>
        {!approved.length ? <Empty>{t("No rules yet.")}</Empty> : (
          <div className="card divide-y divide-line/60">
            {approved.map((x) => (
              <div key={x.id} className="flex items-center gap-3 px-3.5 py-2.5">
                <Flag state="go" />
                <span className="flex-1 text-[13.5px]" dir="auto">{x.rule}</span>
                <span className="text-[12px] text-muted">{x.evidence?.source === "owner" ? t("yours") : t("learned")}</span>
                <Button small kind="ghost" onClick={async () => { await post(`/api/brain/lessons/${x.id}/reject`); all.reload(); }}>{t("Stop using")}</Button>
              </div>
            ))}
          </div>
        )}
      </Section>
      {!!rejected.length && (
        <details><summary className="cursor-pointer text-[13px] text-muted">{t("Rejected")} ({rejected.length})</summary>
          <div className="mt-2 space-y-1">{rejected.map((x) => <div key={x.id} className="flex items-center justify-between gap-2 text-[13px] text-muted" dir="auto">
            <span>{x.rule}</span><Button small kind="ghost" onClick={async () => { await post(`/api/brain/lessons/${x.id}/approve`); all.reload(); }}>{t("Use it")}</Button></div>)}</div>
        </details>
      )}
    </div>
  );
}

function WhatWorks() {
  const { t } = useI18n();
  const o = useApi<any>("/api/brain/outcomes", []);
  if (o.loading) return <Loading />;
  const d = o.data;
  if (!d) return null;
  const rows = Object.entries(d.by_style || {}) as [string, any][];
  // "wrote back" (the person answered our reply) is the signal; likes are shown too, but Instagram has so far
  // reported 0 likes on every reply, so they cannot rank styles yet
  const comparable = rows.filter(([, v]) => v.n >= d.min_sample && v.talked_back_pct != null);
  const best = comparable.length >= 2 ? comparable.reduce((a, b) => (b[1].talked_back_pct > a[1].talked_back_pct ? b : a))[0] : null;
  const noLikes = (d.overall?.with_like_data || 0) >= d.min_sample && !d.overall?.liked_pct;
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label={t("Automatic replies ({d} days)").replace("{d}", String(d.days))} value={d.overall?.n} />
        <Stat label={t("Liked back")} value={d.overall?.liked_pct != null ? `${d.overall.liked_pct}%` : "N/A"} sub={t("of {n} with like data").replace("{n}", String(d.overall?.with_like_data ?? 0))} />
        <Stat label={t("They wrote back")} value={d.overall?.talked_back_pct != null ? `${d.overall.talked_back_pct}%` : "N/A"} />
        <Stat label={t("You deleted")} value={d.overall?.removed} />
      </div>
      <Card title={t("Which reply style people answer most")} right={<span className="text-[12px] text-muted">{t("measured, not guessed")}</span>}>
        {!rows.length ? <Empty>{t("No automatic replies in this period yet.")}</Empty> : (
          <div className="space-y-3">
            {rows.sort((a, b) => (b[1].talked_back_pct ?? -1) - (a[1].talked_back_pct ?? -1)).map(([k, v]) => {
              return (
                <div key={k}>
                  <div className="mb-1 flex flex-wrap items-baseline justify-between gap-2 text-[13px]">
                    <span className="flex items-center gap-2 font-medium">{t(STYLE[k] || k)}{best === k && <Badge tone="best">{t("best")}</Badge>}</span>
                    <span className="num text-muted">{v.talked_back_pct != null ? `${v.talked_back_pct}% ${t("wrote back")}` : "N/A"} - {v.liked_pct != null ? `${v.liked_pct}% ${t("liked back")}` : "N/A"} - n={v.n}{v.removed ? `, ${v.removed} ${t("deleted")}` : ""}</span>
                  </div>
                  <Meter height={7} parts={[{ value: v.talked_back_pct || 0, tone: best === k ? "best" : v.n >= d.min_sample ? "ok" : "muted" }, { value: Math.max(0, 25 - (v.talked_back_pct || 0)), tone: "muted" }]} />
                  {v.n < d.min_sample && <div className="mt-0.5 text-[12px] text-muted">{t("Needs {n} more replies before it is compared").replace("{n}", String(d.min_sample - v.n))}</div>}
                </div>
              );
            })}
          </div>
        )}
        <p className="mt-3 text-[12px] text-muted">{t("Wrote back means the person answered your reply in the same thread. Liked back means your reply got a like.")}</p>
        {noLikes && <p className="mt-1.5 text-[12px] text-warn">{t("Instagram reports 0 likes on all {n} replies read so far: either people do not like replies, or Instagram does not report likes on them. Until that changes, the brain only learns from who wrote back.").replace("{n}", String(d.overall.with_like_data))}</p>}
      </Card>
    </div>
  );
}

function Person({ username, onClose }: { username: string; onClose: () => void }) {
  const { t } = useI18n();
  const p = useApi<any>(`/api/brain/person/${encodeURIComponent(username)}`, [username]);
  const pr = p.data?.profile;
  return (
    <Drawer open onClose={onClose} title={`@${username}`}>
      {p.loading ? <Loading /> : p.error ? <Empty>{p.error}</Empty> : pr && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={TIER_TONE[pr.tier] || "muted"}>{t(pr.tier.replace("_", " "))}</Badge>
            <span className="text-[13px] text-muted">{t("{n} public comments").replace("{n}", String(pr.earlier_comments))}</span>
            {pr.usual_language && <Badge>{pr.usual_language}</Badge>}
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Stat label={t("First seen")} value={bh(pr.first_seen)} /><Stat label={t("Last seen")} value={bh(pr.last_seen)} />
          </div>
          <Section title={t("Their comments")}>
            <div className="card divide-y divide-line/60">
              {(p.data?.timeline || []).map((c: any) => (
                <div key={c.id} className="flex gap-3 px-3 py-2.5">
                  <Thumb src={c.post?.thumbnail_url} className="h-12 w-8 shrink-0 rounded" />
                  <div className="min-w-0 flex-1">
                    <div className="text-[12px] text-muted">{bh(c.timestamp)}</div>
                    <div className="text-[13.5px]" dir="auto">{c.text || "GIF"}</div>
                    {c.reply && <div className="text-[12.5px] text-muted" dir="auto">↳ {c.reply}</div>}
                  </div>
                </div>
              ))}
            </div>
          </Section>
          <p className="text-[12px] text-muted">{t("Only public comments on your posts. Direct Messages are never read.")}</p>
        </div>
      )}
    </Drawer>
  );
}

function People() {
  const { t } = useI18n();
  const [days, setDays] = useState(0);
  const ppl = useApi<any[]>(`/api/brain/people?limit=50&days=${days}`, [days]);
  const [sp, setSp] = useSearchParams();
  const open = sp.get("person");
  return (
    <div className="space-y-3">
      <Tabs tabs={[{ key: "0", label: t("All time") }, { key: "30", label: t("Last 30 days") }, { key: "7", label: t("Last 7 days") }]} value={String(days)} onChange={(k) => setDays(Number(k))} />
      {ppl.loading ? <Loading /> : (
        <div className="card divide-y divide-line/60">
          {(ppl.data || []).map((x: any, i: number) => (
            <button key={x.username} onClick={() => { const n = new URLSearchParams(sp); n.set("person", x.username); setSp(n); }}
              className="flex w-full items-center gap-3 px-3.5 py-2.5 text-start hover:bg-surface2/50">
              <span className="num w-6 text-end text-[13px] text-muted">{i + 1}</span>
              <span className="flex-1 truncate text-[13.5px] font-medium"><bdi>@{x.username}</bdi></span>
              <Badge tone={TIER_TONE[x.tier] || "muted"}>{t(x.tier.replace("_", " "))}</Badge>
              <span className="num w-14 text-end text-[15px] font-semibold">{x.comments}</span>
              <span className="hidden w-28 text-end text-[12px] text-muted sm:block">{bh(x.last_seen)}</span>
            </button>
          ))}
        </div>
      )}
      {open && <Person username={open} onClose={() => { const n = new URLSearchParams(sp); n.delete("person"); setSp(n); }} />}
    </div>
  );
}

function Posts() {
  const { t } = useI18n();
  const ps = useApi<any[]>("/api/brain/posts?limit=12", []);
  if (ps.loading) return <Loading />;
  return (
    <div className="grid gap-3 lg:grid-cols-2">
      {(ps.data || []).map((m: any) => {
        const mood = m.state?.mood || {};
        const brief = m.brief && Object.entries(m.brief).filter(([, v]) => typeof v === "string" && v).slice(0, 3);
        return (
          <div key={m.id} className="card flex gap-3 p-3.5">
            <Thumb src={m.thumbnail_url} className="h-28 w-[74px] shrink-0 rounded-md" />
            <div className="min-w-0 flex-1 space-y-2">
              <div className="flex items-start justify-between gap-2">
                <div className="line-clamp-2 text-[13.5px]" dir="auto">{m.caption || "–"}</div>
                {m.permalink && <a href={m.permalink} target="_blank" rel="noreferrer" className="shrink-0 text-muted hover:text-fg" aria-label={t("Open on Instagram")}><ExternalLink size={14} /></a>}
              </div>
              <div className="flex flex-wrap gap-x-4 gap-y-1 text-[12.5px] text-muted">
                <span>{bh(m.timestamp)}</span>
                <span><b className="num text-fg">{m.state?.comments_total ?? 0}</b> {t("comments")}</span>
                <span><b className="num text-fg">{m.state?.comments_24h ?? 0}</b> {t("in 24 h")}</span>
                {m.state?.numbers?.views != null && <span><b className="num text-fg">{m.state.numbers.views.toLocaleString("en")}</b> {t("views")}</span>}
                {m.state?.numbers?.reels_skip_rate != null && <span>{t("skip rate")} <b className="num text-fg">{m.state.numbers.reels_skip_rate}%</b></span>}
              </div>
              <Meter parts={[{ value: mood.positive || 0, tone: "ok" }, { value: (mood.neutral || 0) + (mood.mixed || 0), tone: "muted" }, { value: mood.negative || 0, tone: "bad" }]} />
              {!!m.state?.questions?.length && <div className="flex flex-wrap gap-1">{m.state.questions.slice(0, 4).map((q: any) => <Badge key={q.about} tone={q.still_open ? "warn" : "muted"}>{t(q.about)} {q.asked}</Badge>)}</div>}
              {!!Object.keys(m.facts || {}).length && <div className="flex flex-wrap gap-1">{Object.entries(m.facts).slice(0, 5).map(([k, v]: any) => <Badge key={k} tone="ok">{k}: {String(v).slice(0, 28)}</Badge>)}</div>}
              {brief && brief.length > 0 && <div className="space-y-0.5 border-t border-line pt-1.5">{brief.map(([k, v]: any) => <div key={k} className="line-clamp-2 text-[12.5px]" dir="auto"><span className="text-muted">{k.replaceAll("_", " ")}:</span> {v}</div>)}</div>}
            </div>
          </div>
        );
      })}
    </div>
  );
}

export default function BrainPage() {
  const { t } = useI18n();
  const [sp, setSp] = useSearchParams();
  const ov = useApi<any>("/api/brain/overview", [], 60000);
  const [msg, setMsg] = useState("");
  const tab = sp.get("tab") || (sp.get("person") ? "people" : "teach");
  const d = ov.data;
  const setTab = (k: string) => { const n = new URLSearchParams(sp); n.set("tab", k); setSp(n, { replace: true }); };
  return (
    <Page title={t("Brain")} subtitle={t("What the app understands about your account and your comments, what it has learned, and where it needs you.")}
      actions={<div className="flex items-center gap-3">{msg && <span className="text-[12.5px] text-muted">{msg}</span>}
        <Button onClick={async () => { await post("/api/brain/learn-now"); setMsg(t("Learning pass started")); }}><Sparkles size={14} /> {t("Learn now")}</Button></div>}>
      {!d ? <Loading /> : (<>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          <Stat label={t("Waiting to be taught")} value={d.gaps.comments} sub={t("{n} topics").replace("{n}", String(d.gaps.groups))} accent={!!d.gaps.comments} />
          <Stat label={t("Lessons to approve")} value={d.lessons.pending} accent={!!d.lessons.pending} />
          <Stat label={t("Rules in use")} value={d.lessons.approved} />
          <Stat label={t("They wrote back")} value={d.learning.overall?.talked_back_pct != null ? `${d.learning.overall.talked_back_pct}%` : "N/A"} sub={t("of automatic replies, last {d} days").replace("{d}", String(d.learning.days))} />
          <Stat label={t("Like speed now")} value={`${d.pacing.per_hour_now}/h`} sub={d.pacing.learned_pace ? t("slowed after a block") : t("one every {s}s").replace("{s}", String(d.pacing.spacing_seconds))} />
        </div>
        <Switches sw={d.switches} reload={ov.reload} />
      </>)}
      <Tabs value={tab} onChange={setTab} tabs={[
        { key: "teach", label: <>{t("Teach me")}{d?.gaps.groups ? <span className="num ms-1.5 text-[11px] opacity-60">{d.gaps.groups}</span> : null}</> },
        { key: "lessons", label: <>{t("Lessons")}{d?.lessons.pending ? <span className="num ms-1.5 text-[11px] text-warn">{d.lessons.pending}</span> : null}</> },
        { key: "works", label: t("What works") }, { key: "people", label: t("People") }, { key: "posts", label: t("Posts") }]} />
      {tab === "teach" && <TeachMe />}
      {tab === "lessons" && <Lessons />}
      {tab === "works" && <WhatWorks />}
      {tab === "people" && <People />}
      {tab === "posts" && <Posts />}
    </Page>
  );
}
