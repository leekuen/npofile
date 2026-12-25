import Link from "next/link";
import { cloneElement, type ReactElement } from "react";
import { notFound } from "next/navigation";

import { formatNumber } from "@/lib/format";
import { MOHW_CHARITY_SYSTEM } from "@/lib/guides";
import { jsonLdString } from "@/lib/org-seo";
import {
  formatPct,
  formatYi,
  purposeShare,
  reportAmount,
  reportChange,
  reportFindings,
  reportPath,
  reportRows,
  reportStatus,
  reportTitle,
  type YearReport,
} from "@/lib/report";
import { REPORT_PHOTOS } from "@/lib/report-photos";
import { ApiUnavailableError, getYearReport } from "@/lib/server-api";
import { absoluteUrl, PUBLIC_RAISED_HREF } from "@/lib/site";
import { yearReportJsonLd } from "@/lib/structured-data";

import { heroBand } from "./page-hero";
import { QuoteActions, RankMore, ReportStickyBar, ShareReportBar } from "./report-client";
import { ErrorBox, PageLoader, TextLink } from "./ui";

const LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/deed.zh-hant";

/** meta description：第一句結論（已帶日期與來源） */
export function reportDescription(r: YearReport): string {
  const first = reportFindings(r)[0];
  return first.length > 160 ? `${first.slice(0, 159)}…` : first;
}

/** 名稱去掉「財團法人」「社團法人」：手機排行與預覽卡空間小，完整名稱在組織頁 */
export function shortOrgName(name: string): string {
  return name.replace(/^(財團法人|社團法人)/, "");
}

/** 主視覺的狀態標籤：滿一年有增減（▲▼＋文字，不只靠顏色）；未滿一年、申報中各一種說法 */
export function ReportChips({ r, tone = "dark" }: { r: YearReport; tone?: "dark" | "light" }) {
  const status = reportStatus(r);
  const change = reportChange(r);
  const base = "inline-flex min-h-8 items-center gap-1.5 rounded-full px-3 text-[0.8125rem] font-bold";
  const calm =
    tone === "dark" ? "bg-brand-300/15 text-brand-200 ring-1 ring-brand-300/40" : "bg-brand-50 text-brand-800 ring-1 ring-brand-200";
  return (
    <div className="flex flex-wrap items-center gap-2">
      {change && (
        <span className={`${base} ${tone === "dark" ? "bg-white/10 text-[#ffd9b8] ring-1 ring-[#ffd9b8]/35" : "bg-[#fff4ea] text-[#8a4209] ring-1 ring-[#f2d3b0]"}`}>
          <span aria-hidden>{change.up ? "▲" : "▼"}</span>
          較 {change.prevYear} 年{change.up ? "增加" : "減少"} {change.pct}
        </span>
      )}
      <span className={`${base} ${calm}`}>{status.label}</span>
    </div>
  );
}

/** 照片出處：一行，連到原圖頁 */
function PhotoCredits({ className = "" }: { className?: string }) {
  return (
    <p className={className}>
      照片：
      {REPORT_PHOTOS.map((p, i) => (
        <span key={p.code}>
          {i > 0 && "、"}
          <a href={p.url} target="_blank" rel="noopener noreferrer" className="underline-offset-2 hover:underline">
            {p.credit}
          </a>
        </span>
      ))}
      （CC0 公眾領域）
    </p>
  );
}

/** 主視覺的照片：手機是頂端三張並排的色帶、往下淡成深青墨；電腦是右半邊 3×2、往左淡出。照片檔已是黑白，純裝飾 */
function HeroPhotos() {
  return (
    <>
      <div aria-hidden className="relative -mx-4 grid h-36 grid-cols-3 gap-0.5 overflow-hidden sm:-mx-6 md:hidden">
        {REPORT_PHOTOS.slice(0, 3).map((p) => (
          <div key={p.code} className="bg-cover bg-center" style={{ backgroundImage: `url(${p.src})` }} />
        ))}
        <div className="absolute inset-0 bg-gradient-to-b from-brand-900/30 via-brand-900/40 to-brand-900" />
      </div>
      <div
        aria-hidden
        className="pointer-events-none absolute inset-y-0 right-0 left-[46%] -z-10 hidden [mask-image:linear-gradient(to_right,transparent,#000_40%,#000_80%,transparent)] md:block"
      >
        <div className="grid h-full grid-cols-3 grid-rows-2 gap-0.5">
          {REPORT_PHOTOS.map((p) => (
            <div key={p.code} className="bg-cover bg-center" style={{ backgroundImage: `url(${p.src})` }} />
          ))}
        </div>
        <div className="absolute inset-0 bg-brand-900/55" />
      </div>
    </>
  );
}

/** 電腦版主視覺右邊的環圈：前 10 大占比（只有滿一年、有 top_total 才畫） */
function ConcentrationRing({ r }: { r: YearReport }) {
  if (r.top_total === null || r.total <= 0) return null;
  const p = r.top_total / r.total;
  const R = 92;
  const c = 2 * Math.PI * R;
  return (
    <figure className="absolute top-1/2 right-0 hidden w-64 -translate-y-1/2 rounded-3xl bg-brand-950/60 p-4 text-center ring-1 ring-white/15 backdrop-blur lg:block">
      <svg viewBox="0 0 220 220" className="mx-auto w-full" role="img" aria-label={`前 10 大團體占 ${formatPct(r.top_total, r.total)}`}>
        <circle cx="110" cy="110" r={R} fill="none" stroke="rgb(255 255 255 / 0.12)" strokeWidth="22" />
        <circle
          cx="110"
          cy="110"
          r={R}
          fill="none"
          stroke="var(--color-brand-300)"
          strokeWidth="22"
          strokeLinecap="round"
          strokeDasharray={`${(c * p).toFixed(1)} ${c.toFixed(1)}`}
          transform="rotate(-90 110 110)"
        />
        <text x="110" y="112" textAnchor="middle" fill="#fff" fontSize="40" fontWeight="800" className="font-num">
          {formatPct(r.top_total, r.total)}
        </text>
        <text x="110" y="140" textAnchor="middle" fill="var(--color-brand-200)" fontSize="13">
          集中在前 10 個團體
        </text>
      </svg>
    </figure>
  );
}

const tile = "surface p-4 md:p-5";
const tileK = "text-[0.8125rem] font-semibold text-ink-600";
const tileV = "mt-1 font-num text-[1.875rem] leading-none font-extrabold tabular-nums text-ink-900 md:text-4xl";
const tileUnit = "ml-0.5 text-sm font-semibold text-ink-600";
const tileH = "mt-2 text-[0.8125rem] leading-relaxed text-ink-600";

/** 數字卡：手機兩欄、電腦三欄；「和前一年比」是深色大卡。比率卡只有滿一年才出 */
function NumberTiles({ r }: { r: YearReport }) {
  const change = reportChange(r);
  const showTop = r.top_total !== null && r.total > 0;
  const showLate = r.result_due !== null && r.result_late !== null && r.result_due > 0;
  const latePct = showLate ? (r.result_late! / r.result_due!) * 100 : 0;
  const small: ReactElement<{ className?: string }>[] = [];
  if (showTop) {
    small.push(
      <div key="top" className={tile}>
        <div className={tileK}>前 10 大團體占比</div>
        <div className={tileV}>
          {formatPct(r.top_total!, r.total).replace("%", "")}
          <span className={tileUnit}>%</span>
        </div>
        <div className="mt-3 h-2 overflow-clip rounded-full bg-ink-100">
          <div className="reveal-grow h-full rounded-full bg-brand-600" style={{ width: formatPct(r.top_total!, r.total) }} />
        </div>
        <p className={tileH}>前 10 名合計 {formatYi(r.top_total!)}</p>
      </div>,
    );
  }
  if (showLate) {
    const on = Math.round(latePct);
    small.push(
      <div key="late" className={tile}>
        <div className={tileK}>成果備查逾期</div>
        <div className={tileV}>
          {latePct.toFixed(1)}
          <span className={tileUnit}>%</span>
        </div>
        <div aria-hidden className="mt-3 grid grid-cols-20 gap-[2px] md:gap-[3px]">
          {Array.from({ length: 100 }, (_, i) => (
            <i key={i} className={`aspect-square rounded-full ${i < on ? "bg-[#c2610f]" : "bg-ink-200"}`} />
          ))}
        </div>
        <p className={tileH}>
          已到期 {formatNumber(r.result_due!)} 案中 {formatNumber(r.result_late!)} 案被標示逾期（每點 1%）
        </p>
      </div>,
    );
  }
  // 團體數主視覺已經有；只有沒有「和前一年比」大卡時才補這張，讓格子排得滿
  if (!change) {
    small.push(
      <div key="orgs" className={tile}>
        <div className={tileK}>申報實募的團體</div>
        <div className={tileV}>
          {formatNumber(r.org_count)}
          <span className={tileUnit}>個</span>
        </div>
        <p className={tileH}>實募金額大於 0 的團體</p>
      </div>,
    );
  }
  small.push(
    <div key="projects" className={tile}>
      <div className={tileK}>核准勸募活動</div>
      <div className={tileV}>
        {formatNumber(r.project_count)}
        <span className={tileUnit}>案</span>
      </div>
      <p className={tileH}>活動開始於當年、經衛福部核准</p>
    </div>,
    <div key="penalties" className={tile}>
      <div className={tileK}>公益勸募類裁罰</div>
      <div className={tileV}>
        {formatNumber(r.penalty_count)}
        <span className={tileUnit}>件</span>
      </div>
      <p className={tileH}>涉及 {formatNumber(r.penalty_orgs)} 個團體；不含勞動、環保等其他類</p>
    </div>,
  );

  // 手機兩欄：剩單獨一張就佔滿整列
  if (small.length % 2 === 1) {
    const last = small[small.length - 1];
    small[small.length - 1] = cloneElement(last, { className: `${last.props.className ?? ""} col-span-2 md:col-span-1` });
  }
  // 電腦：沒有大卡又剛好 5 張（滿一年但前一年不在範圍內，例如最早那一年）→ 六欄，上排兩張各佔三欄、下排三張各佔兩欄，不留空格
  const six = !change && small.length === 5;
  if (six) {
    small.forEach((el, i) => {
      small[i] = cloneElement(el, { className: `${el.props.className ?? ""} ${i < 2 ? "md:col-span-3" : "md:col-span-2"}` });
    });
  }

  return (
    <section id="numbers" aria-labelledby="numbers-title" className="scroll-mt-28">
      <h2 id="numbers-title" className="sr-only">
        重點數字
      </h2>
      <div className={`grid grid-cols-2 gap-2.5 md:gap-4 ${six ? "md:grid-cols-6" : "md:grid-cols-3"}`}>
        {change && (
          <div className="col-span-2 rounded-2xl bg-brand-900 p-4 text-white md:col-span-1 md:row-span-2 md:p-6">
            <div className="text-[0.8125rem] font-semibold text-brand-200">和前一年比</div>
            <div className="mt-1 font-num text-[2.5rem] leading-none font-extrabold tabular-nums md:text-6xl">
              {change.up ? "+" : "−"}
              {change.pct.replace("%", "")}
              <span className="ml-0.5 text-base font-semibold text-brand-200">%</span>
            </div>
            <dl className="mt-4 space-y-2.5 text-[0.8125rem] md:mt-8 md:space-y-4">
              {[
                { y: change.prevYear, v: change.prevTotal, cur: false },
                { y: r.year, v: r.total, cur: true },
              ].map((x) => (
                <div key={x.y} className="grid grid-cols-[3rem_1fr_auto] items-center gap-2 md:grid-cols-[1fr_auto] md:gap-y-1.5">
                  <dt className="text-brand-200">{x.y} 年</dt>
                  <dd className="h-3 overflow-clip rounded-full bg-white/10 md:col-span-2 md:row-start-2 md:h-4">
                    <div
                      className={`reveal-grow h-full rounded-full ${x.cur ? "bg-gradient-to-r from-brand-400 to-brand-200" : "bg-white/35"}`}
                      style={{ width: `${Math.min((x.v / Math.max(change.prevTotal, r.total)) * 100, 100).toFixed(1)}%` }}
                    />
                  </dd>
                  <dd className="text-right font-num font-bold text-white tabular-nums md:col-start-2 md:row-start-1">{formatYi(x.v)}</dd>
                </div>
              ))}
            </dl>
            <p className="mt-4 text-[0.8125rem] text-brand-200 md:mt-8">兩年都已滿一年、數字定案才比較。</p>
          </div>
        )}
        {small}
      </div>
    </section>
  );
}

/** 前 10 名橫條圖：手機名稱在橫條上方、先給 5 名；電腦名稱、橫條、金額同一列 */
function TopRanking({ r }: { r: YearReport }) {
  if (!r.top.length) return null;
  const max = r.top[0].raised || 1;
  const listId = "top-list";
  return (
    <section id="top" aria-labelledby="top-title" className="scroll-mt-28 space-y-3">
      <h2 id="top-title" className="flex items-baseline gap-2.5 font-display text-xl font-extrabold text-ink-900 md:text-2xl">
        <span className="font-num text-xs font-extrabold tracking-widest text-brand-600">01</span>
        實募金額前 {r.top.length} 名
      </h2>
      <div className="surface px-4 md:px-6">
        <ol id={listId} data-expanded="false" className="group divide-y divide-ink-100">
          {r.top.map((o, i) => (
            <li
              key={o.ubn}
              className={`grid-cols-[1.5rem_minmax(0,1fr)] items-center gap-x-3 gap-y-1.5 py-3 md:grid-cols-[1.75rem_minmax(0,20rem)_minmax(0,1fr)_7rem] md:py-2.5 ${
                i >= 5 ? "hidden group-data-[expanded=true]:grid md:grid" : "grid"
              }`}
            >
              <span className={`text-right font-num font-extrabold tabular-nums ${i < 3 ? "text-brand-600" : "text-ink-400"}`}>{i + 1}</span>
              <span className="min-w-0 text-[0.9375rem] font-semibold text-ink-900 md:truncate md:text-sm">
                <Link href={`/orgs/${o.ubn}`} className="hover:text-brand-800 hover:underline">
                  <span className="md:hidden">{shortOrgName(o.name)}</span>
                  <span className="hidden md:inline">{o.name}</span>
                </Link>
                {o.city ? <span className="ml-1.5 text-xs font-normal text-ink-500">{o.city}</span> : null}
              </span>
              <span aria-hidden className="col-start-2 flex items-center gap-2 md:col-start-3">
                <span
                  className="reveal-grow block h-2.5 min-w-1 rounded-full bg-gradient-to-r from-brand-700 to-brand-400"
                  style={{ width: `${((o.raised / max) * 78).toFixed(1)}%` }}
                />
                <span className="font-num text-[0.8125rem] font-bold whitespace-nowrap tabular-nums text-ink-900 md:hidden">{formatYi(o.raised)}</span>
              </span>
              <span className="hidden text-right font-num text-sm font-bold whitespace-nowrap tabular-nums md:block">{formatYi(o.raised)}</span>
            </li>
          ))}
        </ol>
        {r.top.length > 5 && <RankMore listId={listId} />}
      </div>
      <p className="text-sm">
        <TextLink href={`/rankings/${r.year}`} className="inline-flex min-h-11 items-center md:min-h-0">
          看民國 {r.year} 年完整排行（前 50 名）→
        </TextLink>
      </p>
    </section>
  );
}

/** 善款用在哪些事業（LK-308）：衛福部勸募用途占活動實募合計的比例。橫條長度＝占比本身（滿格是 100%），不是跟第一名比 */
function PurposeBreakdown({ r }: { r: YearReport }) {
  const p = r.purposes;
  if (!p || !p.items.length || p.total <= 0) return null;
  const status = reportStatus(r);
  return (
    <section id="purposes" aria-labelledby="purposes-title" className="scroll-mt-28 space-y-3">
      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
        <h2 id="purposes-title" className="flex items-baseline gap-2.5 font-display text-xl font-extrabold text-ink-900 md:text-2xl">
          <span className="font-num text-xs font-extrabold tracking-widest text-brand-600">02</span>
          善款用在哪些事業
        </h2>
        {!r.settled && (
          <span className="rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-bold text-amber-800 ring-1 ring-amber-200">{status.label}</span>
        )}
      </div>
      <div className="surface px-4 md:px-6">
        <ul className="divide-y divide-ink-100">
          {p.items.map((i) => {
            const unknown = i.key === "未標明";
            return (
              <li
                key={i.key}
                className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1.5 py-3 md:grid-cols-[7rem_minmax(0,1fr)_4.5rem_5rem] md:py-2.5"
              >
                <span className={`text-[0.9375rem] font-semibold md:text-sm ${unknown ? "text-ink-500" : "text-ink-900"}`}>{i.label}</span>
                <span className="text-right font-num text-[0.9375rem] font-extrabold tabular-nums text-ink-900 md:order-3 md:text-sm">
                  {purposeShare(i.raised, p.total)}
                </span>
                <span aria-hidden className="block h-2.5 overflow-clip rounded-full bg-ink-100 md:order-2">
                  <span
                    className={`reveal-grow block h-full min-w-1 rounded-full ${unknown ? "bg-ink-300" : "bg-gradient-to-r from-brand-700 to-brand-400"}`}
                    style={{ width: `${((i.raised / p.total) * 100).toFixed(1)}%` }}
                  />
                </span>
                <span className="text-right text-xs whitespace-nowrap text-ink-500 tabular-nums md:order-4 md:text-sm">{formatNumber(i.count)} 案</span>
              </li>
            );
          })}
        </ul>
      </div>
      <p className="text-xs leading-relaxed text-ink-600 md:text-sm">
        用途是團體向衛福部申請勸募活動時填的；比例以各活動申報的實募金額計算，跟上方年度申報總額的算法略有不同。
        {p.inferred > 0 && (
          <>其中 {purposeShare(p.inferred, p.total)} 的金額是活動沒寫用途，依同一團體登記的用途或它其他活動的用途推回。</>
        )}
      </p>
    </section>
  );
}

/** 可直接引用的重點：手機左右滑的卡片（露出下一張的邊）、電腦兩到三欄 */
function Findings({ findings, cite, url }: { findings: string[]; cite: string; url: string }) {
  return (
    <section id="findings" aria-labelledby="findings-title" className="scroll-mt-28 space-y-3">
      <div className="flex items-baseline gap-2.5">
        <h2 id="findings-title" className="flex items-baseline gap-2.5 font-display text-xl font-extrabold text-ink-900 md:text-2xl">
          <span className="font-num text-xs font-extrabold tracking-widest text-brand-600">03</span>
          可直接引用的重點
        </h2>
        <span aria-hidden className="ml-auto text-xs text-ink-500 md:hidden">
          左右滑 →
        </span>
      </div>
      {/* relative 不能拿掉（LK-318）：卡片裡的 sr-only 是絕對定位，沒有它就不會被這排的 overflow 裁掉，手機整頁會被撐寬 */}
      <ul className="relative -mx-4 flex snap-x snap-mandatory gap-2.5 overflow-x-auto scroll-px-4 px-4 pb-2 [scrollbar-width:none] sm:-mx-6 sm:scroll-px-6 sm:px-6 md:mx-0 md:grid md:grid-cols-2 md:gap-4 md:overflow-visible md:px-0 lg:grid-cols-3">
        {findings.map((s, i) => (
          <li key={s} className="surface flex w-[86%] shrink-0 snap-start flex-col p-4 md:w-auto">
            <span aria-hidden className="grid size-6 place-items-center rounded-full bg-brand-100 font-num text-xs font-extrabold text-brand-800">
              {i + 1}
            </span>
            <p className="mt-2 flex-1 text-[0.9375rem] leading-relaxed text-ink-900">{s}</p>
            <QuoteActions text={s} cite={cite} url={url} />
          </li>
        ))}
      </ul>
    </section>
  );
}

/** 年度公益勸募數據報告（LK-303，LK-306 視覺改版）：主視覺大數字 → 數字卡 → 前 10 名 → 可引用重點 → 數據表。
 *  結論句、表格與 JSON-LD 的內容不變（給 AI 與媒體引用）；數字在伺服器輸出時就是最終值。 */
export async function YearReportView({ params }: { params: Promise<{ year: string }> }) {
  const { year } = await params;
  let r: YearReport | null;
  try {
    r = await getYearReport(year);
  } catch (e) {
    if (e instanceof ApiUnavailableError) {
      return <ErrorBox title="目前讀不到報告資料">資料服務暫時沒有回應，請稍後重新整理。</ErrorBox>;
    }
    throw e;
  }
  if (!r) notFound();
  const title = reportTitle(r.year);
  const path = reportPath(r.year);
  const url = absoluteUrl(path);
  const findings = reportFindings(r);
  const rows = reportRows(r);
  const amount = reportAmount(r.total);
  const cite = `非營利檔案 NPOFile，資料截至 ${r.data_date}，${url}`;

  return (
    <div className="space-y-10 pb-20 md:space-y-14 md:pb-0">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{
          __html: jsonLdString(
            yearReportJsonLd(url, {
              title,
              description: reportDescription(r),
              path,
              year: r.year,
              dataDate: r.data_date,
              findings,
              variables: rows.map((x) => ({ name: x.label, value: x.value, description: x.how })),
              sourceName: MOHW_CHARITY_SYSTEM.label,
              sourceUrl: MOHW_CHARITY_SYSTEM.url,
              licenseUrl: LICENSE_URL,
            }),
          ),
        }}
      />

      <section id="report-hero" aria-labelledby="report-title" className={`${heroBand} relative isolate pb-7 md:pt-10 md:pb-12`}>
        <HeroPhotos />
        <div className="relative">
          <nav aria-label="位置" className="pt-3 text-xs text-brand-200/85 md:pt-0">
            <Link href="/" className="hover:text-white hover:underline">
              組織
            </Link>
            <span aria-hidden className="mx-1.5">
              ›
            </span>
            年度數據報告
          </nav>
          <p className="mt-3 text-xs font-bold tracking-[0.12em] text-brand-300">NPOFILE 年度數據報告</p>
          <h1 id="report-title" className="mt-1.5 font-display text-[1.375rem] leading-snug font-extrabold text-balance md:text-3xl">
            {title}
          </h1>
          <p className="mt-4 text-sm text-brand-100 md:text-base">
            {r.year + 1911} 年向衛福部申報的公益勸募實募金額
          </p>
          <p className="mt-1 font-num leading-none font-extrabold tracking-tight">
            <span className="bg-gradient-to-r from-white to-brand-200 bg-clip-text text-[4.25rem] text-transparent md:text-[7rem]">{amount.num}</span>
            <span className="ml-1 text-2xl text-brand-200 md:text-4xl">{amount.unit}</span>
          </p>
          <p className="mt-3 text-[0.9375rem] leading-relaxed text-brand-100 md:text-base">
            由 <b className="font-num text-white">{formatNumber(r.org_count)}</b> 個團體申報
            <br className="md:hidden" />
            <span className="hidden md:inline">・</span>共 <b className="font-num text-white">{formatNumber(r.project_count)}</b> 案核准活動
          </p>
          <div className="mt-4">
            <ReportChips r={r} />
          </div>
          <nav aria-label="年度" className="-mx-4 mt-5 flex gap-2 overflow-x-auto px-4 [scrollbar-width:none] sm:-mx-6 sm:px-6 md:mx-0 md:flex-wrap md:px-0">
            {r.years.map((y) => (
              <Link
                key={y}
                href={reportPath(y)}
                aria-current={y === r.year ? "page" : undefined}
                className={`inline-flex min-h-11 shrink-0 items-center rounded-full px-4 text-sm font-medium whitespace-nowrap tabular-nums md:min-h-9 ${
                  y === r.year ? "bg-white font-bold text-brand-900" : "text-brand-100 ring-1 ring-white/25 hover:bg-white/10"
                }`}
              >
                民國 {y} 年
              </Link>
            ))}
          </nav>
          <p className="mt-4 text-xs text-brand-200/80">
            資料截至 <time dateTime={r.data_date}>{r.data_date}</time>・來源：{MOHW_CHARITY_SYSTEM.label}
          </p>
          <ConcentrationRing r={r} />
        </div>
      </section>

      <ReportStickyBar watchId="report-hero" years={r.years} current={r.year} />

      <NumberTiles r={r} />
      <TopRanking r={r} />
      <PurposeBreakdown r={r} />
      <Findings findings={findings} cite={cite} url={url} />

      <section id="table" aria-labelledby="table-title" className="scroll-mt-28">
        <details className="surface group">
          <summary className="flex min-h-12 cursor-pointer list-none items-center gap-2 px-4 font-bold text-brand-800 sm:px-5 [&::-webkit-details-marker]:hidden">
            <span aria-hidden className="transition-transform group-open:rotate-90">
              ▸
            </span>
            <h2 id="table-title" className="text-base">
              數據表（指標・數值・怎麼算）
            </h2>
          </summary>
          <div className="px-4 pb-2 sm:px-5">
            <div className="hidden overflow-x-auto md:block">
              <table className="w-full min-w-[32rem] border-collapse text-sm">
                <caption className="sr-only">{title}</caption>
                <thead>
                  <tr className="border-b border-ink-200 text-left text-ink-600">
                    <th scope="col" className="py-2 pr-4 font-medium">指標</th>
                    <th scope="col" className="py-2 pr-4 text-right font-medium">數值</th>
                    <th scope="col" className="py-2 font-medium">怎麼算</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-ink-100">
                  {rows.map((x) => (
                    <tr key={x.key}>
                      <th scope="row" className="py-2 pr-4 text-left font-medium whitespace-nowrap text-ink-900">{x.label}</th>
                      <td className="py-2 pr-4 text-right whitespace-nowrap tabular-nums">{x.value}</td>
                      <td className="py-2 text-ink-700">{x.how}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {/* 手機：一個指標一列，不用左右滑 */}
            <dl className="divide-y divide-ink-100 md:hidden">
              {rows.map((x) => (
                <div key={x.key} className="py-3">
                  <dt className="flex items-baseline justify-between gap-3">
                    <span className="font-medium text-ink-900">{x.label}</span>
                    <span className="tabular-nums text-ink-900">{x.value}</span>
                  </dt>
                  <dd className="pt-1 text-sm text-ink-700">{x.how}</dd>
                </div>
              ))}
            </dl>
          </div>
        </details>
      </section>

      <section aria-labelledby="notes" className="space-y-2 text-sm text-ink-600">
        <h2 id="notes" className="font-semibold text-ink-800">資料說明</h2>
        {!r.settled && (
          <p>
            {r.ongoing ? "這一年還在申報中，數字會再增加。" : "這一年結束還不滿一年，可能還有補申報。"}
            滿一年後才列出增減、前 10 大占比與逾期比率。
          </p>
        )}
        <p>
          金額與案數只算向衛福部公益勸募管理系統申報、由衛福部核准的公益勸募；不含臺北市等地方政府核准的勸募、群眾集資，也不含定期定額、會員、企業等不必申請勸募許可的捐款，不是團體全部的捐款。
          <TextLink href={PUBLIC_RAISED_HREF} className="ml-1">
            說明
          </TextLink>
        </p>
        <p>
          裁罰只算公益勸募類、處分日期在西元 {r.year + 1911} 年，而且已對上本站組織的紀錄。來源：
          <TextLink href={MOHW_CHARITY_SYSTEM.url}>{MOHW_CHARITY_SYSTEM.label}</TextLink>。
          引用請註明「{cite}」。
        </p>
        <PhotoCredits className="text-xs text-ink-500" />
      </section>

      <ShareReportBar title={title} url={url} />
    </div>
  );
}

export function YearReportSkeleton() {
  return <PageLoader />;
}
