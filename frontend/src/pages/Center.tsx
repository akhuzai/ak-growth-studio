import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowUp, ExternalLink } from "lucide-react";
import { ago, fmt, post, useApi } from "../api";
import { ProposalCard } from "../components/Proposal";
import { Loading } from "../components/ui";
import { useI18n } from "../i18n";

const H = ({ children, to, more }: { children: any; to?: string; more?: string }) => (
  <div className="mb-3 flex items-baseline justify-between gap-3"><h2 className="text-[17px] font-semibold">{children}</h2>{to && <Link to={to} className="text-[13px] text-muted hover:text-fg">{more}</Link>}</div>
);

/** The page he opens every day. One question at the top: what needs you? Under it: what the company did meanwhile, what is next, and what it learned. */
export default function Center() {
  const { t, lang } = useI18n();
  const nav = useNavigate();
  const c = useApi<any>("/api/office/center?seen=true", [], 20000);
  const [q, setQ] = useState("");
  const [err, setErr] = useState<string | null>(null);
  if (!c.data) return c.error ? <div className="p-8 text-center text-muted">{c.error}</div> : <Loading />;
  const d = c.data, w = d.waiting, total = w.videos + w.proposals;
  const vids = d.first.filter((x: any) => x.kind === "video"), props = d.first.filter((x: any) => x.reviews);
  const ask = async () => { if (!q.trim()) return; try { await post("/api/office/chat", { text: q }); nav("/assistant"); } catch (e: any) { setErr(e?.message || String(e)); } };
  const when = (iso: string) => new Date(iso).toLocaleString(lang === "ar" ? "ar-BH-u-nu-latn" : "en-GB", { timeZone: "Asia/Bahrain", weekday: "long", hour: "numeric", minute: "2-digit" });
  const n = d.numbers || {}, last = d.strategy.last;
  return (
    <div className="mx-auto w-full max-w-[1120px] px-4 pb-12 pt-2 md:px-7">
      <h1 className="text-[27px] font-semibold leading-tight tracking-[-0.02em] md:text-[42px]">
        {total ? t(total === 1 ? "One decision waits for you" : total > 10 ? "{n}+ decisions wait for you" : "{n} decisions wait for you").replace("{n}+", String(total)).replace("{n}", String(total)) : t("Nothing needs you now")}
      </h1>
      <p className="mt-1.5 text-[14.5px] text-muted">{d.did.length ? t("Since your last visit the company did {n} things by itself.").replace("{n}", String(d.did.length)) : t("The company is working. New work appears here by itself.")}</p>

      <form className="mt-5 flex max-w-[640px] items-center gap-1.5 rounded-[24px] bg-surface p-1.5" onSubmit={(e) => { e.preventDefault(); ask(); }}>
        <input dir="auto" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("Tell the assistant what you want")} aria-label={t("Tell the assistant what you want")} className="flex-1 !border-0 !bg-transparent !px-4 !py-2.5 !text-[16px]" />
        <button disabled={!q.trim()} aria-label={t("Send")} className="grid h-11 w-11 shrink-0 place-items-center rounded-full bg-ink text-on-ink disabled:opacity-40"><ArrowUp size={20} /></button>
      </form>
      {err && <p className="mt-2 text-[13px] text-bad">{err}</p>}

      <div className="mt-9 grid items-start gap-10 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)] lg:gap-14">
        <div className="space-y-10">
          {total > 0 && <section>
            <H to="/approvals" more={t("All approvals")}>{t("Decide now")}</H>
            {vids.length > 0 && <Link to="/approvals" className="mb-4 flex gap-2.5">
              {vids.map((v: any) => <video key={v.id} src={`/api/studio/recuts/${v.id}/file#t=0.1`} preload="metadata" muted playsInline aria-label={v.title} className="aspect-[9/16] w-[88px] rounded-[14px] bg-surface2 object-cover md:w-[112px]" />)}
            </Link>}
            <div className="space-y-4">{props.slice(0, 2).map((p: any) => <ProposalCard key={p.id} p={p} onDone={c.reload} />)}</div>
          </section>}
          {d.did.length > 0 && <section>
            <H to="/company" more={t("The company")}>{t("While you were away")}</H>
            <ul className="space-y-2.5">{d.did.map((a: any, i: number) => <li key={i} className="flex gap-3 text-[14px]" dir="auto"><span className="min-w-0 flex-1">{a.why}</span><span className="shrink-0 text-[12.5px] text-muted">{ago(a.at)}</span></li>)}</ul>
          </section>}
          {d.results.length > 0 && <section>
            <H to="/reels" more={t("All videos")}>{t("How your last videos did")}</H>
            <ul className="space-y-3">{d.results.map((r: any) => (
              <li key={r.title + r.url} className="flex items-baseline gap-3 text-[14px]">
                <b className={`num w-[52px] shrink-0 text-[16px] ${r.ratio >= 1.3 ? "text-ok" : r.ratio <= 0.6 ? "text-bad" : ""}`}><bdi>×{r.ratio}</bdi></b>
                <span className="min-w-0 flex-1"><bdi className="line-clamp-1">{r.title}</bdi>{r.causes[0] && <span className="block text-[12.5px] text-muted" dir="auto">{r.causes[0]}</span>}</span>
                {r.url && <a href={r.url} target="_blank" rel="noreferrer" aria-label={r.title} className="p-1 text-muted hover:text-fg"><ExternalLink size={14} /></a>}
              </li>))}</ul>
            <p className="mt-2 text-[12.5px] text-muted">{t("×1 is your usual at the same age.")}</p>
          </section>}
        </div>
        <div className="space-y-10">
          <section>
            <H>{t("Going up next")}</H>
            {d.next.length ? <ul className="space-y-2.5">{d.next.map((p: any) => <li key={p.at} className="text-[14px]"><bdi className="font-medium">{p.title}</bdi><div className="text-[12.5px] text-muted">{t("Instagram")} · {when(p.at)}</div></li>)}</ul>
              : <p className="text-[14px] text-muted">{t("Nothing is approved for Instagram.")} {w.videos > 0 && <Link to="/approvals" className="underline underline-offset-4">{t("Pick one")}</Link>}</p>}
          </section>
          <section>
            <H to="/analytics" more={t("Numbers")}>{t("This week")}</H>
            <p className="text-[14.5px] leading-[1.9]">
              <b className="num"><bdi>{typeof n.followers === "number" ? fmt(n.followers) : "N/A"}</bdi></b> {t("followers")}، <b className="num"><bdi>{fmt(n.views_of_those_posts)}</bdi></b> {t("views on {n} new posts").replace("{n}", String(n.posts ?? 0))}، <b className="num"><bdi>{fmt(n.new_comments)}</bdi></b> {t("comments")}
              {n.youtube?.subscribers != null && <><br />{t("YouTube")}: <b className="num"><bdi>{fmt(n.youtube.subscribers)}</bdi></b> {t("subscribers")}، <b className="num"><bdi>{fmt(n.youtube.views)}</bdi></b> {t("views")}</>}
            </p>
          </section>
          {last && <section>
            <H>{t("The strategy changed")}</H>
            <ul className="space-y-2 text-[14px]">{last.changes.slice(0, 4).map((x: any) => <li key={x.trait} dir="auto"><b className={x.to > x.from ? "text-ok" : "text-bad"}>{t(x.to > x.from ? "More" : "Less")}</b> {x.text} <span className="text-[12.5px] text-muted">({x.why})</span></li>)}</ul>
          </section>}
          {d.learned.length > 0 && <section>
            <H to="/company" more={t("What it learned")}>{t("New in its memory")}</H>
            <ul className="space-y-2 text-[14px]">{d.learned.slice(0, 4).map((x: any) => <li key={x.text} dir="auto">{x.text}</li>)}</ul>
          </section>}
          {d.report && <section><H>{t("Report of the day")}</H><p className="whitespace-pre-wrap text-[14px] leading-[1.8]" dir="auto">{d.report.text}</p></section>}
          <p className="text-[12.5px] text-muted">{d.ai.model ? <>{t("Thinks with")} <bdi>{d.ai.model}</bdi> {t("on your computer")}، </> : <>{t("Your own AI is being prepared")}، </>}{t("AI spending today")} <bdi className="num">${d.ai.spent_today}</bdi></p>
        </div>
      </div>
    </div>
  );
}
