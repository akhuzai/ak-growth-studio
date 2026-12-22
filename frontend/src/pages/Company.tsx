import { useState } from "react";
import { ExternalLink, X } from "lucide-react";
import { ago, bh, del, fmt, post, useApi } from "../api";
import { Copy, Loading, Tabs } from "../components/ui";
import { KIND } from "../components/Proposal";
import { useI18n } from "../i18n";

const STATUS: Record<string, [string, string]> = { failing: ["Failing", "text-bad"], working: ["Produced today", "text-ok"], no_result: ["No result this week", "text-warn"], quiet: ["Nothing new today", "text-muted"], guarding: ["Checking, no problem", "text-muted"], on_call: ["On call", "text-muted"], new: ["Not started", "text-muted"] };
const ORDER = ["failing", "no_result", "working", "guarding", "quiet", "on_call", "new"];
const DO: Record<string, string> = { recovered: "Recovered", retried: "Tried again", rescheduled: "Moved the time", reassigned: "Changed the pace", assigned: "Gave work to", hired: "Hired", dismissed: "Let go" };
const H = ({ children }: { children: any }) => <h2 className="mb-3 mt-10 text-[17px] font-semibold first:mt-0">{children}</h2>;

/** What the company really did, from its job log. Nothing here is typed by hand. */
export default function Company() {
  const { t } = useI18n();
  const [tab, setTab] = useState("team");
  const c = useApi<any>("/api/office/company", [], 15000);
  if (!c.data) return c.error ? <div className="p-8 text-center text-muted">{c.error}</div> : <Loading />;
  const d = c.data;
  const n = (s: string) => d.team.filter((x: any) => x.status === s).length;
  const hired = d.hired.filter((e: any) => e.status === "active");
  return (
    <div className="mx-auto w-full max-w-[1080px] px-4 pb-12 pt-2 md:px-7">
      <h1 className="text-[24px] font-semibold tracking-[-0.02em] md:text-[34px]">{t("The company")}</h1>
      <p className="mb-5 mt-1 text-[14px] text-muted">
        {t("{n} of {a} employees produced something in 24 hours").replace("{n}", String(n("working"))).replace("{a}", String(d.team.length))}
        {n("failing") > 0 && <b className="text-bad"> · {t("{n} failing").replace("{n}", String(n("failing")))}</b>}
      </p>
      <Tabs value={tab} onChange={setTab} tabs={[{ key: "team", label: t("Team") }, { key: "memory", label: t("What it learned") }, { key: "market", label: t("Market and business") }, { key: "log", label: t("Log and costs") }]} />
      <div className="mt-6">
        {tab === "team" && <>
          {d.report && <><H>{t("Report of the day")}</H><p className="max-w-[70ch] whitespace-pre-wrap text-[15px] leading-[1.8]" dir="auto">{d.report.text}</p></>}
          <H>{t("Hired by the company")}</H>
          {hired.length ? <ul className="grid gap-3 md:grid-cols-2">{hired.map((e: any) => (
            <li key={e.id} className="rounded-[18px] bg-surface p-4" dir="auto">
              <div className="flex items-start justify-between gap-2"><b className="text-[15px]">{e.title}</b>
                <button onClick={async () => { await post(`/api/office/staff/${e.id}/dismiss`); c.reload(); }} aria-label={t("Let go")} title={t("Let go")} className="p-1 text-muted hover:text-fg"><X size={15} /></button></div>
              <p className="mt-1 text-[13px] text-muted">{e.why}</p>
              {e.last && <p className="mt-2 text-[13.5px]">{e.last}</p>}
              <p className="num mt-2 text-[12px] text-muted">{t("{n} rounds, {a} useful").replace("{n}", e.runs).replace("{a}", e.useful)} · ${e.cost} · {t("Next round")} {bh(e.next)}</p>
            </li>))}</ul> : <p className="text-[13.5px] text-muted">{t("Nobody yet. The director hires when it finds a proven gap.")}</p>}
          <H>{t("Employees")}</H>
          <ul className="divide-y divide-line/60">{[...d.team].sort((a: any, b: any) => ORDER.indexOf(a.status) - ORDER.indexOf(b.status) || b.output_24h - a.output_24h).map((e: any) => (
            <li key={e.key} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5 py-3">
              <span className="min-w-0 flex-1 text-[14.5px] font-medium" title={e.does}>{t(e.title)}</span>
              <span className={`text-[13px] ${STATUS[e.status][1]}`}>{t(STATUS[e.status][0])}{e.output_24h > 0 && <b className="num"> {fmt(e.output_24h)}</b>}</span>
              {e.note && e.status !== "working" && e.status !== "quiet" && <span className="w-full text-[12.5px] text-muted" dir="auto">{e.note}</span>}
            </li>))}</ul>
          <p className="mt-3 text-[12.5px] text-muted">{t("The number is what came out of their work in 24 hours: items made, read or analysed.")}</p>
        </>}
        {tab === "memory" && <MemoryTab />}
        {tab === "market" && <Market />}
        {tab === "log" && <>
          <H>{t("AI spending")}</H>
          <p className="num text-[15px]"><bdi>${d.budget.spent_today.toFixed(2)}</bdi> {t("today of")} <bdi>${d.budget.daily_budget}</bdi>، <bdi>${d.budget.spent_month.toFixed(2)}</bdi> {t("this month of")} <bdi>${d.budget.monthly_budget}</bdi></p>
          <p className="mt-1 text-[13px] text-muted">{t("Model for talking")}: <bdi>{d.routing?.chat || "—"}</bdi>. <a href="#/setup" className="underline">{t("Change the provider")}</a> · <a href="#/costs" className="underline">{t("All costs")}</a></p>
          <H>{t("What the director did")}</H>
          {d.actions.length ? <ul className="space-y-2.5">{d.actions.map((a: any, i: number) => <li key={i} className="text-[13.5px]" dir="auto"><b>{t(DO[a.do] || a.do)}: {t(d.team.find((x: any) => x.key === a.who)?.title || a.who)}</b> <span className="text-muted">{a.why} · {ago(a.at)}</span></li>)}</ul>
            : <p className="text-[13.5px] text-muted">{t("No action was needed.")}{d.last_round && ` ${t("Last check")}: ${bh(d.last_round)}`}</p>}
          <H>{t("Decided or stopped")}</H>
          <ul className="space-y-2.5">{d.done.map((p: any) => <li key={p.id} className="text-[13.5px]" dir="auto"><b>{p.title}</b> <span className={p.status === "failed" ? "text-bad" : "text-muted"}>{t(KIND[p.kind] || p.kind)}، {p.status === "blocked" ? p.reviews.filter((r: any) => !r.ok).map((r: any) => r.note).join("، ") : p.result || t("Rejected")}</span></li>)}</ul>
          <p className="mt-6 text-[13.5px]"><a href="#/activity" className="underline">{t("Every step and error")}</a></p>
        </>}
      </div>
    </div>
  );
}

const TOPIC: Record<string, string> = { rule: "Your rules", style: "Your style", person: "About you", content: "What works", caption: "Captions", business: "Business", market: "Market", system: "The app" };
const FROM: Record<string, string> = { owner: "you said it", chat: "from a chat", decision: "from your decisions", measured: "measured", review: "daily review" };

function MemoryTab() {
  const { t } = useI18n();
  const m = useApi<any>("/api/office/memory");
  const [q, setQ] = useState("");
  const [err, setErr] = useState<string | null>(null);
  if (!m.data) return <Loading />;
  const add = async () => { try { await post("/api/office/memory", { text: q }); setQ(""); setErr(null); m.reload(); } catch (e: any) { setErr(e?.message || String(e)); } };
  return <>
    <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (q.trim().length > 5) add(); }}>
      <input value={q} onChange={(e) => setQ(e.target.value)} dir="auto" placeholder={t("Tell it something to always remember")} /><button className="h-11 shrink-0 rounded-[14px] bg-ink px-5 text-[14px] font-medium text-on-ink">{t("Save")}</button>
    </form>
    {err && <p className="mt-2 text-[13px] text-bad">{err}</p>}
    {Object.keys(TOPIC).map((k) => { const xs = m.data.lines.filter((x: any) => x.topic === k); return xs.length ? <div key={k} className="mt-8"><H>{t(TOPIC[k])}</H>
      <ul className="divide-y divide-line/60">{xs.map((x: any) => <li key={x.id} className="flex items-start gap-3 py-2.5" dir="auto"><span className="min-w-0 flex-1 text-[14px]">{x.text} <span className="text-[12px] text-muted">({t(FROM[x.source] || x.source)})</span></span>
        <button onClick={async () => { await del(`/api/office/memory/${x.id}`); m.reload(); }} aria-label={t("Forget")} title={t("Forget")} className="p-1.5 text-muted hover:text-fg"><X size={15} /></button></li>)}</ul></div> : null; })}
    {!!m.data.decisions.length && <><H>{t("Your last decisions")}</H><ul className="space-y-1.5 text-[13.5px]">{m.data.decisions.map((x: any) => <li key={x.id} dir="auto">{t(x.verdict === "approved" ? "Approved" : x.verdict === "edited" ? "Approved after a change" : "Rejected")}: {x.about || t(KIND[x.kind] || x.kind)} {x.note && <span className="text-muted">({t(REASON[x.note] || x.note)})</span>}</li>)}</ul></>}
  </>;
}
export const REASON: Record<string, string> = { clip: "The clip", caption: "The caption", car: "The car", duplicate: "Repeated", quality: "The quality" };

function Market() {
  const { t } = useI18n();
  const m = useApi<any>("/api/office/market");
  if (!m.data) return <Loading />;
  const d = m.data, found = (d.why?.found || []).filter((x: any) => x.clear);
  const link = (u: string, l: string) => <a href={u} target="_blank" rel="noreferrer" className="inline-flex p-1.5 align-middle text-muted hover:text-fg" aria-label={l}><ExternalLink size={14} /></a>;
  return <>
    <H>{t("Business offers")}</H>
    {d.offers.length ? <ul className="space-y-3">{d.offers.map((p: any) => <li key={p.id} className="flex flex-wrap items-center gap-3 text-[14px]" dir="auto"><b>{p.title}</b><span className="text-[13px] text-muted">{t(p.status === "pending" ? "Waits for your approval" : p.status === "done" ? "Ready to send" : p.status === "rejected" ? "Rejected" : "being checked by two employees")}</span>
      {p.status === "done" && <><Copy text={p.body} />{p.payload?.username && link(`https://instagram.com/${p.payload.username}`, p.title)}</>}</li>)}</ul> : <p className="text-[13.5px] text-muted">{t("None yet.")}</p>}
    <H>{t("What wins in your library")}</H>
    {found.length ? <><ul className="space-y-2">{found.map((x: any) => <li key={x.trait} className="text-[14px]" dir="auto"><b className={`num ${x.ratio > 1 ? "text-ok" : "text-bad"}`}><bdi>×{x.ratio}</bdi></b> {x.text} <span className="text-[12.5px] text-muted">({x.n})</span></li>)}</ul>
      <p className="mt-2 text-[12.5px] text-muted">{t("Views against your other Reels of the same months, from {n} Reels. A link, not a proven cause.").replace("{n}", d.why.reels)}</p></> : <p className="text-[13.5px] text-muted">{t(d.why ? "No clear difference yet." : "Not measured yet.")}</p>}
    <H>{t("Posts that exploded at similar accounts")}</H>
    {d.hot_posts.length ? <ul className="space-y-2">{d.hot_posts.map((o: any) => <li key={o.url} className="text-[14px]"><b className="num">×{o.times}</b> <bdi>@{o.account}</bdi> <span className="text-muted" dir="auto">{o.caption.slice(0, 80)}</span>{o.url && link(o.url, o.account)}</li>)}</ul> : <p className="text-[13.5px] text-muted">{t("None yet.")} {t("Accounts watched")}: <b className="num">{d.accounts.length}</b></p>}
    <H>{t("Popular car videos on YouTube")}</H>
    {d.youtube.length ? <ul className="space-y-2">{d.youtube.map((v: any) => <li key={v.url} className="text-[14px]"><bdi>{v.title}</bdi> <span className="num text-[12.5px] text-muted">{v.country} · {fmt(v.views)}</span>{link(v.url, v.title)}</li>)}</ul> : <p className="text-[13.5px] text-muted">{t("None yet.")}</p>}
    {!!d.news.length && <><H>{t("News")}</H><ul className="space-y-2">{d.news.map((v: any) => <li key={v.url} className="text-[14px]"><bdi>{v.title}</bdi> <span className="text-[12.5px] text-muted">{v.source}</span>{link(v.url, v.title)}</li>)}</ul></>}
  </>;
}
