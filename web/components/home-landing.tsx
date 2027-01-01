import Link from "next/link";
import { type ReactNode, Suspense } from "react";

import { FIELD_PHOTOS } from "@/lib/field-about";
import { getGuide, guidePath, GUIDES_TITLE } from "@/lib/guides";
import { formatNumber } from "@/lib/format";
import { pressDate } from "@/lib/press";
import { FUNDER_LIST_EDITION, FUNDER_LIST_NAME } from "@/lib/funder-list";
import { formatPct, formatYi, reportAmount, purposeShare,
  reportPath, reportTitle, type YearReport } from "@/lib/report";
import { REPORT_PHOTOS } from "@/lib/report-photos";
import { ApiUnavailableError, getFunderLists, getPressIndex, getStats, getYearReport, latestReportYear, listPoliticians } from "@/lib/server-api";
import { SITE_INSTAGRAM_URL } from "@/lib/site";
import type { FunderLists } from "@/lib/types";

import { CountUp } from "./count-up";
import { FieldIcon } from "./field-icon";
import { FunderListPriceTag } from "./funder-list-promo";
import { HeroCarousel, type HeroSlide } from "./hero-carousel";
import { InstagramIcon } from "./instagram-icon";
import { order, Skeleton } from "./ui";
import { ReportChips, shortOrgName } from "./year-report";
import { RecentOrgs } from "./recent-orgs";

/**
 * 首頁登陸頁（LK-123）：第一次進站的人先看到「這個站在做什麼」，再分流。
 * 這個檔只放登陸頁新造的區塊；領域方塊仍是 home-guide.tsx 的 FieldTile。
 * 整條色帶用 globals.css 的 `bleed`（往左右鋪滿視窗、不改版面寬度）。
 */

/** 主視覺：一句話講這站在做什麼＋主要動作「幫我挑」＋搜尋；右邊是功能輪播（LK-307：電腦版在右欄、手機版在搜尋框下面） */
export function LandingHero() {
  return (
    <section
      aria-labelledby="landing-title"
      className="bleed landing-hero -mt-8 pt-10 pb-24 text-white [--bleed:var(--color-brand-900)] max-md:pb-10 sm:-mt-10 md:pt-16 md:pb-28"
    >
      <div className="grid grid-cols-[minmax(0,1fr)] items-center gap-10 md:grid-cols-[minmax(0,1.08fr)_minmax(0,0.92fr)] md:gap-12">
        <div className="animate-rise">
          <FunderListStripMobile />
          <p className="flex items-center gap-2 text-xs font-bold tracking-[0.14em] text-brand-400">
            <span aria-hidden className="h-0.5 w-6 bg-brand-400" />
            公益組織的公開紀錄
          </p>
          <h1
            id="landing-title"
            className="mt-4 font-display text-[2.1rem] leading-[1.18] font-extrabold text-balance sm:text-5xl md:text-[3.5rem]"
          >
            捐款之前，
            <br />
            先翻翻它的
            <span className="relative isolate inline-block text-brand-400">
              <span aria-hidden className="animate-grow-x absolute inset-x-0 bottom-[0.06em] -z-10 h-[0.32em] origin-left rounded-sm bg-brand-400/25 [animation-delay:0.5s]" />
              檔案
            </span>
            。
          </h1>
          <p className="mt-4 max-w-[33rem] text-[1.0625rem] leading-[1.8] text-white/85 md:text-lg md:leading-[1.8]">
            NPOFile 把政府公開的資料，整理成每個公益組織的一份檔案：收到多少捐款、錢花到哪裡、有沒有被裁罰。
          </p>
          {/* LK-310：手機不放「幫我挑 ↓」，領域直接列在搜尋框下面（MobileFieldPicker） */}
          <div className="mt-7 flex flex-wrap items-center gap-x-5 gap-y-3 max-md:hidden">
            <a
              href="#fields"
              className="inline-flex min-h-12 items-center gap-2 rounded-full bg-brand-400 px-7 text-base font-bold text-brand-900 shadow-[0_14px_30px_-14px_rgb(86_194_176/0.9)] transition-colors hover:bg-brand-300"
            >
              幫我挑
              <span aria-hidden>↓</span>
            </a>
            <span className="text-sm text-white/75">不知道捐給誰？從關心的領域開始。</span>
          </div>
          <form action="/" method="get" role="search" className="mt-6 max-w-[33rem]">
            <label htmlFor="landing-q" className="text-sm font-medium text-white/85">
              已經有想查的組織
            </label>
            <div className="mt-2 flex rounded-2xl border border-white/25 bg-white/10 p-1.5 backdrop-blur focus-within:border-brand-400">
              <input
                id="landing-q"
                type="search"
                name="q"
                placeholder="組織名稱或統一編號"
                className="w-0 min-w-0 flex-1 bg-transparent px-3 py-2.5 text-base text-white placeholder:text-white/60 focus:outline-none"
              />
              <button
                type="submit"
                className="shrink-0 rounded-xl bg-white px-5 text-base font-bold text-brand-900 transition-colors hover:bg-brand-100"
              >
                搜尋
              </button>
            </div>
          </form>
          <RecentOrgs />
          <MobileFieldPicker />
        </div>
        {/* LK-310：手機不出功能輪播，同樣的內容改到下面的「最新整理」「更多查法」 */}
        <Suspense fallback={<HeroFeaturesSkeleton />}>
          <HeroFeatures />
        </Suspense>
      </div>
    </section>
  );
}

/**
 * 主視覺右邊的功能輪播（LK-307）：取代原本的範例檔案卡——第一次來的人多半不看範例，改成站上其他可以看的東西，自己選了跳過去。
 * 每張要讀的資料各自接住錯誤：讀不到就少那一張（或改放不帶數字的版本），主視覺不會因為後端沒回應而壞掉。
 * 這裡也會在 HomeGuide 的「資料服務沒回應」畫面出現，所以一定要能在全部讀不到時照樣畫出來（領域、指南兩張不讀資料）。
 */
async function HeroFeatures() {
  const [report, politicians, press, lists] = await Promise.all([
    latestReportYear()
      .then(latestReport)
      .catch(() => null),
    listPoliticians().catch(() => null),
    getPressIndex()
      .then((p) => p.releases[0] ?? null)
      .catch(() => null),
    getFunderLists()
      .then((d) => d?.lists ?? [])
      .catch(() => []),
  ]);
  const slides: HeroSlide[] = [{ key: "funder-list", label: FUNDER_LIST_NAME, node: <FunderListSlide lists={lists} /> }];
  if (report) slides.push({ key: "report", label: "年度數據報告", node: <ReportSlide r={report} /> });
  const giving = (politicians ?? []).filter((p) => p.fund_total > 0);
  if (giving.length) {
    const total = giving.reduce((sum, p) => sum + p.fund_total, 0);
    slides.push({ key: "politicians", label: "政治人物捐款", node: <PoliticianSlide count={giving.length} total={total} /> });
  }
  slides.push({ key: "fields", label: "依領域挑", node: <FieldSlide /> });
  slides.push({ key: "guides", label: GUIDES_TITLE, node: <GuideSlide /> });
  slides.push({ key: "press", label: "新聞室", node: <PressSlide release={press} /> });
  return <HeroCarousel slides={slides} className="max-md:hidden" />;
}

/** 載入中：同樣大小的資料夾，避免換成輪播時主視覺跳動 */
function HeroFeaturesSkeleton() {
  return (
    <div aria-hidden className="relative mx-auto w-full max-w-[26rem] max-md:hidden">
      <div className="folder relative h-[22rem] bg-white px-5 pt-6">
        <Skeleton className="h-5 w-3/4" />
        <Skeleton className="mt-4 h-12 w-1/2" />
        <Skeleton className="mt-4 h-4 w-2/3" />
      </div>
      <div className="mt-3 h-9" />
    </div>
  );
}

const slideTitle = "font-display text-xl leading-snug font-extrabold text-ink-900";
const slideCta = "mt-auto pt-4 text-[0.9375rem] font-bold text-brand-700";
const slideBody = "flex h-full min-h-[22rem] flex-col px-5 pt-5 pb-5";

function Cta({ children }: { children: ReactNode }) {
  return (
    <span className={slideCta}>
      {children}{" "}
      <span aria-hidden className="inline-block transition-transform group-hover:translate-x-1">
        →
      </span>
    </span>
  );
}

/** 企業捐款名單（LK-383）：放第一張；讀不到家數就只列領域 */
function FunderListSlide({ lists }: { lists: FunderLists["lists"] }) {
  const top = lists.slice(0, 4);
  const max = Math.max(...top.map((x) => x.total), 1);
  return (
    <Link href="/funder-list" className={`group ${slideBody}`}>
      <p className={slideTitle}>找企業贊助？先看誰捐過你們這個領域</p>
      {top.length > 0 ? (
        <ul className="mt-4 space-y-2.5">
          {top.map((x) => (
            <li key={x.key} className="text-sm">
              <span className="flex justify-between gap-2">
                <span className="font-bold text-ink-900">{x.label}</span>
                <span className="text-ink-600 tabular-nums">{formatNumber(x.total)} 家</span>
              </span>
              <span aria-hidden className="mt-1 block h-2 rounded-full bg-ink-100">
                <span className="block h-full rounded-full bg-brand-400" style={{ width: `${(x.total / max) * 100}%` }} />
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-4 text-sm leading-relaxed text-ink-600">兒童少年、身心障礙、長者等 8 個領域，各一份名單。</p>
      )}
      <p className="mt-4 text-sm text-ink-600">{FUNDER_LIST_EDITION}：各挑好 50 家，附推薦原因與查證過的聯絡窗口</p>
      <Suspense fallback={null}>
        <FunderListPriceTag className="mt-2" />
      </Suspense>
      <Cta>看名單能幫你做什麼</Cta>
    </Link>
  );
}

/** 手機沒有輪播（LK-310），改在主視覺最上面放一條（LK-383） */
function FunderListStripMobile() {
  return (
    <Link
      href="/funder-list"
      className="mb-6 flex min-h-11 items-center gap-3 rounded-2xl border border-white/20 bg-white/10 px-4 py-2.5 md:hidden"
    >
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-bold text-white">找企業贊助？看誰捐過你們這個領域</span>
        <Suspense fallback={null}>
          <FunderListPriceTag dark className="mt-1" />
        </Suspense>
      </span>
      <span aria-hidden className="shrink-0 font-bold text-brand-400">→</span>
    </Link>
  );
}

function ReportSlide({ r }: { r: YearReport }) {
  const amount = reportAmount(r.total);
  return (
    <Link href={reportPath(r.year)} className="group flex h-full min-h-[22rem] flex-col">
      <div aria-hidden className="grid h-24 shrink-0 grid-cols-3 gap-0.5 overflow-hidden rounded-tr-[1.5rem]">
        {REPORT_PHOTOS.slice(0, 3).map((p) => (
          <div key={p.code} className="bg-cover bg-center" style={{ backgroundImage: `url(${p.src})` }} />
        ))}
      </div>
      <div className="flex flex-1 flex-col px-5 pt-4 pb-5">
        <p className={slideTitle}>民國 {r.year} 年，大家透過公益勸募捐了多少？</p>
        <p className="mt-3 font-num leading-none font-extrabold tracking-tight text-brand-800">
          <span className="text-5xl">{amount.num}</span>
          <span className="ml-1 text-xl">{amount.unit}</span>
        </p>
        <p className="mt-2 text-sm text-ink-600">
          {formatNumber(r.org_count)} 個團體・{formatNumber(r.project_count)} 案活動
        </p>
        <Cta>看年度報告</Cta>
      </div>
    </Link>
  );
}

function PoliticianSlide({ count, total }: { count: number; total: number }) {
  return (
    <Link href="/politicians" className={`group ${slideBody}`}>
      <p className={slideTitle}>政治獻金用不完，捐給了哪些公益團體？</p>
      <p className="mt-5 font-num leading-none font-extrabold tracking-tight text-brand-800">
        <span className="text-5xl">{formatNumber(count)}</span>
        <span className="ml-1 font-sans text-xl">位政治人物</span>
      </p>
      <p className="mt-3 text-sm leading-relaxed text-ink-600">把政治獻金賸餘捐出，合計 {formatYi(total)}；每筆附監察院申報出處。</p>
      <Cta>查政治人物</Cta>
    </Link>
  );
}

const FIELD_CHIPS = [
  ["welfare", "社會福利"],
  ["education", "教育"],
  ["culture", "文化藝術"],
  ["health", "醫療健康"],
  ["environment", "環境保護"],
  ["animal", "動物保護"],
  ["international", "國際援助"],
  ["rights", "人權與公民"],
] as const;

function FieldSlide() {
  return (
    <div className={slideBody}>
      <p className={slideTitle}>不知道捐給誰？從關心的領域挑</p>
      <ul className="mt-4 grid grid-cols-2 gap-2">
        {FIELD_CHIPS.map(([code, label]) => (
          <li key={code}>
            <Link
              href={`/?pick=${code}`}
              className="flex min-h-11 items-center gap-2 rounded-xl border border-ink-200 py-1.5 pr-2 pl-1.5 text-sm font-bold text-ink-900 transition-colors hover:border-brand-300 hover:bg-brand-50"
            >
              <span
                aria-hidden
                className="size-8 shrink-0 rounded-lg bg-cover bg-center"
                style={FIELD_PHOTOS[code] ? { backgroundImage: `url(/fields/${code}.jpg)` } : undefined}
              />
              {label}
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** 手機主視覺的領域入口（LK-310）：搜尋框下面一排 8 格，點了直接看那個領域的推薦；電腦版沒有這塊 */
function MobileFieldPicker() {
  return (
    <nav aria-labelledby="landing-fields-m" className="mt-7 max-w-[33rem] md:hidden">
      <p id="landing-fields-m" className="text-sm font-medium text-white/85">
        不知道捐給誰？從領域挑
      </p>
      <ul className="mt-2 grid grid-cols-4 gap-2">
        {FIELD_CHIPS.map(([code, label]) => (
          <li key={code}>
            <Link
              href={`/?pick=${code}`}
              className="flex h-full min-h-11 flex-col items-center gap-1.5 rounded-xl border border-white/15 bg-white/10 px-1 pt-2 pb-1.5 text-center text-xs font-bold text-white transition-colors hover:border-brand-400 hover:bg-white/15"
            >
              {/* 用領域圖示（同電腦版領域方塊）：照片縮到這麼小認不出拍什麼；白底墊著，深色主視覺上才看得清 */}
              <span className="rounded-xl bg-white">
                <FieldIcon code={code} size="sm" />
              </span>
              {label}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

const HERO_GUIDES = ["check-before-donating", "fundraising-permit", "donation-tax-deduction"] as const;

function GuideSlide() {
  const guides = HERO_GUIDES.map((slug) => getGuide(slug)).filter((g) => g !== undefined);
  return (
    <div className={slideBody}>
      <p className={slideTitle}>捐款前，先學會自己查</p>
      <ol className="mt-3">
        {guides.map((g, i) => (
          <li key={g.slug} className="border-b border-dashed border-ink-200 last:border-0">
            <Link href={guidePath(g.slug)} className="group flex gap-3 py-3 text-[0.9375rem] leading-snug text-ink-900">
              <span aria-hidden className="font-num font-extrabold text-brand-600">
                {i + 1}
              </span>
              <span className="font-medium group-hover:text-brand-800 group-hover:underline">{g.title}</span>
            </Link>
          </li>
        ))}
      </ol>
      <Link href="/guides" className={`group ${slideCta}`}>
        看全部捐款指南{" "}
        <span aria-hidden className="inline-block transition-transform group-hover:translate-x-1">
          →
        </span>
      </Link>
    </div>
  );
}

function PressSlide({ release }: { release: { slug: string; title: string; summary: string; published_at: string } | null }) {
  if (!release) {
    return (
      <Link href="/press" className={`group ${slideBody}`}>
        <p className={slideTitle}>本站發布的資料分析與新聞稿</p>
        <Cta>到新聞室</Cta>
      </Link>
    );
  }
  return (
    <Link href={`/press/${release.slug}`} className={`group ${slideBody}`}>
      <p className="text-sm font-bold text-brand-700">{pressDate(release.published_at)}</p>
      <p className={`mt-1 line-clamp-4 ${slideTitle}`}>{release.title}</p>
      <p className="mt-3 line-clamp-3 text-sm leading-relaxed text-ink-600">{release.summary}</p>
      <Cta>讀新聞稿</Cta>
    </Link>
  );
}

const ENTRIES = [
  { href: "/?mode=db", title: "查資料庫", text: "用縣市、領域、揭露層級篩選，從十萬多個組織裡找。", go: "開始查" },
  { href: "/diamond", title: "鑽石級組織", text: "資料公開得最齊、連續幾年都查得到財報與成果的組織。", go: "看名單" },
  { href: "/donors", title: "捐款企業", text: "上市櫃公司與保險業公開的捐贈：捐給誰、捐了多少。", go: "看企業" },
] as const;

/** 三張入口卡：壓在主視覺色帶的下緣，通往站上既有的三個地方 */
export function LandingEntries() {
  return (
    // LK-310：手機不出這三張卡，改列在「更多查法」（LandingMoreMobile）
    <nav aria-label="其他入口" className="relative z-10 -mt-16 max-md:hidden md:-mt-[4.5rem]">
      <ul className="grid gap-3 md:grid-cols-3 md:gap-4">
        {ENTRIES.map((e, i) => (
          <li key={e.href} style={order(i + 1)} className="stagger animate-rise">
            <Link
              href={e.href}
              className="group flex h-full flex-col rounded-[1.25rem] border border-ink-200 bg-white px-5 py-4 shadow-[0_1px_2px_rgb(15_35_40/0.05),0_18px_40px_-22px_rgb(15_35_40/0.35)] transition duration-200 hover:-translate-y-1 hover:border-brand-300 hover:shadow-[var(--shadow-card-hover)] motion-reduce:hover:translate-y-0 md:px-6 md:py-6"
            >
              <span className="font-display text-xl font-extrabold text-ink-900 md:text-[1.4rem]">{e.title}</span>
              <span className="mt-1 text-[0.9375rem] leading-relaxed text-ink-600">{e.text}</span>
              <span className="mt-auto pt-3 text-[0.9375rem] font-bold text-brand-700">
                {e.go}{" "}
                <span aria-hidden className="inline-block transition-transform group-hover:translate-x-1">
                  →
                </span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

const LADDER = [
  { medal: "銅", name: "身分可查", cls: "h-20 bg-[#e8c9a6]" },
  { medal: "銀", name: "活動可查", cls: "h-28 bg-[#d5dde2]" },
  { medal: "金", name: "財務可查", cls: "h-36 bg-[#f3d977]" },
  { medal: "鑽石", name: "長期可查", cls: "h-44 bg-brand-400" },
] as const;

/** 揭露層級四階：一階比一階高（首頁與資料說明共用，LK-126） */
export function LevelLadder() {
  return (
    <ol aria-label="揭露層級由低到高" className="grid grid-cols-4 items-end gap-2">
      {LADDER.map((l, i) => (
        <li key={l.medal} style={order(i)} className={`reveal-bar flex flex-col justify-end rounded-t-[0.9rem] rounded-b-lg px-1.5 py-3 text-brand-900 md:px-2.5 ${l.cls}`}>
          <b className="text-[1.05rem]">{l.medal}</b>
          <span className="text-xs break-keep opacity-85">{l.name}</span>
        </li>
      ))}
    </ol>
  );
}

function Viz({ children }: { children: ReactNode }) {
  return (
    // LK-311：手機不出示意小圖，標題與一句話就講得清楚
    <div aria-hidden className="relative mt-4 flex min-h-[6.5rem] flex-col justify-center rounded-[0.9rem] bg-ink-50 p-4 max-md:hidden">
      <span className="absolute top-2 right-2.5 text-xs font-bold text-ink-500">範例</span>
      {children}
    </div>
  );
}

function Legend({ items }: { items: readonly (readonly [string, string])[] }) {
  return (
    <div className="mt-2.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-600">
      {items.map(([color, label]) => (
        <span key={label} className="inline-flex items-center gap-1.5">
          <span className={`size-2.5 rounded-[2px] ${color}`} />
          {label}
        </span>
      ))}
    </div>
  );
}

const cell = "reveal rounded-[1.25rem] border border-ink-200 bg-white p-5 md:p-7";
const cellTitle = "font-display text-xl font-extrabold text-ink-900";
const cellText = "mt-1.5 text-[0.9375rem] leading-relaxed text-ink-600";

/** 一份檔案看得到什麼：揭露層級一大格＋捐款、經費、裁罰三小格；小圖都是示意 */
export function LandingWhat() {
  return (
    <section aria-labelledby="landing-what" className="bleed py-14 [--bleed:var(--color-brand-50)] md:py-20">
      <h2 id="landing-what" className="font-display text-[1.6rem] leading-tight font-extrabold text-ink-900 md:text-4xl">
        一份檔案，看得到這些
      </h2>
      {/* LK-311：手機直排；揭露層級全寬，其他三格只留標題與一句話（示意小圖收起）。LK-310 的左右滑在 iPhone Safari 會被吸附到螢幕邊緣、卡片被撐高，已拿掉 */}
      <div className="mt-7 grid gap-3.5 md:grid-cols-3 md:gap-4">
        <div className="reveal grid items-center gap-5 rounded-[1.25rem] bg-brand-900 p-5 md:col-span-3 md:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)] md:gap-10 md:p-7">
          <div>
            <h3 className="font-display text-2xl font-extrabold text-white">揭露層級</h3>
            <p className="mt-1.5 text-[0.9375rem] leading-relaxed text-white/80">
              資料公開到哪一級：從查得到身分，到連續幾年都有財報與成果可查，分成銅、銀、金、鑽石四級。
            </p>
          </div>
          <LevelLadder />
        </div>
        <div className={cell}>
          <h3 className={cellTitle}>收到多少捐款</h3>
          <p className={cellText}>公開募款、群眾集資、政府補助，近 5 年逐年列出。</p>
          <Viz>
            <svg viewBox="0 0 240 70" fill="none" className="h-[4.5rem] w-full">
              <path pathLength={1} className="reveal-draw" d="M4 56 L62 40 L120 30 L178 36 L236 14" stroke="var(--color-brand-500)" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
              <path d="M4 62 L62 58 L120 60 L178 52 L236 50" stroke="var(--color-ink-400)" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" strokeDasharray="1 7" />
            </svg>
            <Legend items={[["bg-brand-500", "公開募款"], ["bg-ink-400", "政府補助"]]} />
          </Viz>
        </div>
        <div className={cell}>
          <h3 className={cellTitle}>錢花到哪裡</h3>
          <p className={cellText}>每 100 元有多少用在服務、行政與募款。</p>
          <Viz>
            <span className="reveal-grow flex h-4 w-full overflow-hidden rounded-full">
              <span className="w-[71%] bg-brand-500" />
              <span className="w-[12%] bg-brand-300" />
              <span className="w-[17%] bg-ink-300" />
            </span>
            <Legend items={[["bg-brand-500", "服務 71"], ["bg-brand-300", "行政 12"], ["bg-ink-300", "募款 17"]]} />
          </Viz>
        </div>
        <div className={cell}>
          <h3 className={cellTitle}>有沒有被裁罰</h3>
          <p className={cellText}>勞動、環境、勸募等公開的裁罰紀錄，依輕重分三級。</p>
          <Viz>
            {(
              [
                ["bg-red-100 text-red-700", "重大", "廢止勸募許可"],
                ["bg-amber-100 text-amber-800", "一般", "未依規定給付加班費"],
                ["bg-ink-100 text-ink-700", "輕微", "勞退金滯納金"],
              ] as const
            ).map(([color, level, text]) => (
              <div key={level} className="reveal-row flex items-center gap-2.5 py-1 text-sm text-ink-900">
                <span className={`rounded-full px-2 text-xs font-bold ${color}`}>{level}</span>
                {text}
              </div>
            ))}
          </Viz>
        </div>
      </div>
    </section>
  );
}

const STATS = [
  { key: "organizations", label: "收錄的公益組織", href: undefined },
  { key: "with_data", label: "有紀錄可查的組織", href: undefined },
  { key: "diamond", label: "鑽石級組織", href: "/diamond" },
] as const;

// 手機下緣留白較小：「鑽石級組織」連結的點擊區 44px 高，已經在數字下面撐出一段（LK-318）
const statsBand = "bleed py-11 text-brand-900 [--bleed:var(--color-brand-400)] max-sm:pt-9 max-sm:pb-4 md:py-14";

/** 數字帶：收錄規模三個數字（和查資料庫那一行同一份 /api/stats）。讀不到就整條不出現——它只是背景資訊 */
export async function LandingStats() {
  let stats;
  try {
    stats = await getStats();
  } catch (e) {
    if (e instanceof ApiUnavailableError) return null;
    throw e;
  }
  return (
    <section aria-label="收錄規模" className={statsBand}>
      {/* LK-310：手機三個數字並排一列，不再直直疊三行大字 */}
      <dl className="grid gap-7 max-sm:grid-cols-3 max-sm:gap-4 sm:grid-cols-3 sm:gap-0">
        {STATS.map(({ key, label, href }) => (
          <div key={key} className="flex flex-col-reverse justify-end sm:border-l sm:border-brand-900/25 sm:pl-7 sm:first:border-l-0 sm:first:pl-0">
            <dt className="mt-1.5 text-[0.9375rem] font-medium max-sm:text-[0.8125rem] max-sm:leading-snug">
              {href ? (
                <Link href={href} className="inline-flex min-h-11 items-center underline underline-offset-4 hover:text-brand-950 max-sm:items-start sm:min-h-0">
                  {label} ›
                </Link>
              ) : (
                label
              )}
            </dt>
            <dd className="font-num text-[2.6rem] leading-none font-extrabold tracking-tight tabular-nums max-sm:text-[1.5rem] md:text-[3.5rem]">
              <CountUp value={stats[key]} />
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

export function LandingStatsSkeleton() {
  return (
    <div aria-hidden className={statsBand}>
      <Skeleton className="h-20 w-full bg-brand-300" />
    </div>
  );
}

// LK-305：首頁導向本站自己整理的內容（年度報告、捐款指南、新聞室），不只是資料庫入口
const READ_GUIDES = ["check-before-donating", "read-financial-reports", "donation-tax-deduction"] as const;

/** 讀報告資料；讀不到（後端沒回應、這年沒有）回 null，首頁改回只放一行連結 */
async function latestReport(year: number | null): Promise<YearReport | null> {
  if (!year) return null;
  try {
    return await getYearReport(String(year));
  } catch (e) {
    if (e instanceof ApiUnavailableError) return null;
    throw e;
  }
}

/** 首頁的年度報告預覽卡（LK-306）：照片色帶＋實募大數字＋團體數、案數＋狀態標籤＋前 3 名小橫條，整張可點。
 *  比率（前 10 大占比、逾期）只有滿一年才出，規則同報告頁（LK-303） */
function ReportPreviewCard({ r }: { r: YearReport }) {
  const amount = reportAmount(r.total);
  const top = r.top.slice(0, 3);
  const max = top[0]?.raised || 1;
  const stats: { v: string; k: string }[] = [
    { v: formatNumber(r.org_count), k: "個團體" },
    { v: formatNumber(r.project_count), k: "案活動" },
  ];
  if (r.top_total !== null && r.total > 0) stats.push({ v: formatPct(r.top_total, r.total), k: "集中在前 10 名" });
  // 善款用途（LK-309，口徑同 LK-308）：占比前 3 類各一段，其餘（含未標明）併一段
  const pu = r.purposes;
  const known = pu && pu.total > 0 ? pu.items.filter((i) => i.key !== "未標明").slice(0, 3) : [];
  const rest = pu && known.length ? pu.total - known.reduce((n, i) => n + i.raised, 0) : 0;
  const tones = ["bg-brand-200", "bg-brand-400", "bg-brand-600"];
  return (
    <Link
      href={reportPath(r.year)}
      className="group relative isolate block overflow-hidden rounded-3xl bg-brand-950 text-white shadow-[0_10px_30px_rgb(15_35_40/0.18)] focus-visible:outline-offset-4"
    >
      <div aria-hidden className="relative grid h-28 grid-cols-3 gap-0.5 md:h-32 md:grid-cols-4">
        {REPORT_PHOTOS.slice(3, 6).concat(REPORT_PHOTOS.slice(0, 1)).map((p, i) => (
          <div key={p.code} className={`bg-cover bg-center opacity-80 ${i === 3 ? "hidden md:block" : ""}`} style={{ backgroundImage: `url(${p.src})` }} />
        ))}
        <div className="absolute inset-0 bg-gradient-to-b from-brand-900/20 via-brand-900/45 to-brand-950" />
      </div>
      <div className="relative px-4 pt-1 pb-5 md:grid md:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)] md:items-end md:gap-8 md:px-7 md:pt-1 md:pb-7">
        <div>
          <p className="text-xs font-bold tracking-[0.12em] text-brand-300">年度數據報告・民國 {r.year} 年</p>
          <p className="mt-2 text-sm text-brand-100">這一年向衛福部申報的公益勸募</p>
          <p className="mt-1 font-num leading-none font-extrabold tracking-tight whitespace-nowrap">
            <span className="bg-gradient-to-r from-white to-brand-200 bg-clip-text text-[3.25rem] text-transparent md:text-5xl xl:text-6xl">{amount.num}</span>
            <span className="ml-1 text-xl text-brand-200 md:text-2xl xl:text-3xl">{amount.unit}</span>
          </p>
          <dl className="mt-4 flex gap-4">
            {stats.map((s, i) => (
              <div key={s.k} className={`flex flex-col-reverse ${i > 0 ? "border-l border-white/20 pl-4" : ""}`}>
                <dt className="text-xs text-brand-200">{s.k}</dt>
                <dd className="font-num text-xl font-extrabold tabular-nums">{s.v}</dd>
              </div>
            ))}
          </dl>
          <div className="mt-4">
            <ReportChips r={r} />
          </div>
        </div>
        {top.length > 0 && (
          <div className="mt-5 md:mt-0">
            <p className="text-xs font-bold text-brand-300">實募前 {top.length} 名</p>
            <ol className="mt-2 space-y-2.5">
              {top.map((o) => (
                <li key={o.ubn} className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-2 gap-y-1 text-[0.8125rem] text-brand-100">
                  <span className="truncate">{shortOrgName(o.name)}</span>
                  <span className="font-num font-bold text-white tabular-nums">{formatYi(o.raised)}</span>
                  <span aria-hidden className="col-span-2 block h-1.5 rounded-full bg-gradient-to-r from-brand-400 to-brand-200" style={{ width: `${((o.raised / max) * 100).toFixed(0)}%` }} />
                </li>
              ))}
            </ol>
            {pu && known.length > 0 && (
              <div className="mt-5 md:mt-4">
                <p className="text-xs font-bold text-brand-300">善款用途</p>
                <div aria-hidden className="mt-2 flex h-2 gap-0.5 overflow-clip rounded-full">
                  {known.map((i, n) => (
                    <span key={i.key} className={`block ${tones[n]}`} style={{ width: `${((i.raised / pu.total) * 100).toFixed(1)}%` }} />
                  ))}
                  {rest > 0 && <span className="block flex-1 bg-white/20" />}
                </div>
                <ul className="mt-2 flex flex-wrap gap-x-3.5 gap-y-1 text-[0.8125rem] text-brand-100">
                  {known.map((i, n) => (
                    <li key={i.key} className="inline-flex items-center gap-1.5 whitespace-nowrap">
                      <span aria-hidden className={`size-2 rounded-full ${tones[n]}`} />
                      {i.label}
                      <span className="font-num font-bold text-white tabular-nums">{purposeShare(i.raised, pu.total)}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
        <div className="mt-5 flex flex-wrap items-center justify-between gap-2 md:col-span-2 md:mt-6">
          <span className="inline-flex min-h-11 w-full items-center justify-center rounded-xl bg-white px-5 font-extrabold text-brand-900 group-hover:bg-brand-50 md:w-auto md:rounded-full">
            看完整報告 →
          </span>
          <span className="text-xs text-brand-200/80">資料截至 {r.data_date}・照片 CC0</span>
        </div>
      </div>
    </Link>
  );
}

export async function LandingReads() {
  const year = await latestReportYear();
  const report = await latestReport(year);
  const items: { href: string; kind: string; title: string }[] = [
    // 預覽卡出得來就不再重複列一行；讀不到報告資料才退回一行連結
    ...(year && !report ? [{ href: `/reports/${year}`, kind: "年度報告", title: reportTitle(year) }] : []),
    ...READ_GUIDES.map((slug) => getGuide(slug))
      .filter((g) => g !== undefined)
      .map((g) => ({ href: guidePath(g.slug), kind: GUIDES_TITLE, title: g.title })),
    { href: "/press", kind: "新聞室", title: "本站發布的資料分析與新聞稿" },
  ];
  return (
    // LK-310：手機不出這一段，報告、指南、新聞室改列在「最新整理」「更多查法」
    // LK-318：文章清單放標題這一欄，兩欄一樣高；原本都疊在報告卡下面，左欄空了一大塊
    <section
      aria-labelledby="landing-reads"
      className={`grid items-start gap-6 pt-14 max-md:hidden md:gap-12 md:pt-20 ${report ? "md:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)]" : ""}`}
    >
      <div>
        <h2 id="landing-reads" className="font-display text-[1.6rem] leading-tight font-extrabold text-ink-900 md:text-4xl">
          讀懂捐款
        </h2>
        <p className="mt-2.5 text-base leading-relaxed text-ink-600">我們把公開資料整理成年度報告與指南：錢流向哪些領域、捐款前查什麼、收據怎麼報稅。</p>
        <ul className="mt-6 border-t border-ink-200">
          {items.map((item) => (
            <li key={item.href} className="reveal-row border-b border-ink-200">
              <Link href={item.href} className="group block py-3 text-[0.9375rem] text-ink-900">
                <span className="block text-xs text-ink-500">{item.kind}</span>
                <span className="font-medium group-hover:text-brand-800 group-hover:underline">{item.title}</span>
              </Link>
            </li>
          ))}
        </ul>
        <Link href="/guides" className="mt-3 inline-flex min-h-11 items-center font-bold text-brand-800 underline underline-offset-4 hover:text-brand-950">
          看全部捐款指南 →
        </Link>
      </div>
      {report && <ReportPreviewCard r={report} />}
    </section>
  );
}

/** 手機首頁的一列連結（LK-310）：上面一行小字標類別、下面一行主文，右邊箭頭；整列可點 */
function MobileRow({ href, eyebrow, title, sub }: { href: string; eyebrow?: string; title: string; sub?: string }) {
  return (
    <li className="border-b border-ink-200">
      <Link href={href} className="group flex min-h-11 items-center gap-3 py-3 text-ink-900">
        <span className="min-w-0 flex-1">
          {eyebrow && <span className="block text-xs text-ink-500">{eyebrow}</span>}
          <span className="line-clamp-2 font-medium group-hover:text-brand-800 group-hover:underline">{title}</span>
          {sub && <span className="mt-0.5 block text-sm leading-relaxed text-ink-600">{sub}</span>}
        </span>
        <span aria-hidden className="shrink-0 font-bold text-brand-700">
          →
        </span>
      </Link>
    </li>
  );
}

const mobileH2 = "font-display text-[1.6rem] leading-tight font-extrabold text-ink-900";

/**
 * 手機首頁「最新整理」（LK-310）：電腦版主視覺輪播與「讀懂捐款」裡的年度報告、政治人物捐款、新聞稿，手機收成三列連結。
 * 每一項各自接住錯誤：讀不到就少那一列，三列都讀不到整段不出現。
 */
export async function LandingLatestMobile() {
  const [year, politicians, press] = await Promise.all([
    latestReportYear(),
    listPoliticians().catch(() => null),
    getPressIndex()
      .then((p) => p.releases[0] ?? null)
      .catch(() => null),
  ]);
  const report = await latestReport(year);
  const rows: { href: string; eyebrow: string; title: string }[] = [];
  if (report) {
    const amount = reportAmount(report.total);
    rows.push({ href: reportPath(report.year), eyebrow: "年度數據報告", title: `民國 ${report.year} 年公益勸募共 ${amount.num} ${amount.unit}` });
  } else if (year) {
    rows.push({ href: reportPath(year), eyebrow: "年度數據報告", title: reportTitle(year) });
  }
  const giving = (politicians ?? []).filter((p) => p.fund_total > 0);
  if (giving.length) {
    const total = giving.reduce((sum, p) => sum + p.fund_total, 0);
    rows.push({
      href: "/politicians",
      eyebrow: "政治人物捐款",
      title: `${formatNumber(giving.length)} 位政治人物捐出政治獻金賸餘，合計 ${formatYi(total)}`,
    });
  }
  rows.push(
    press
      ? { href: `/press/${press.slug}`, eyebrow: `新聞室・${pressDate(press.published_at)}`, title: press.title }
      : { href: "/press", eyebrow: "新聞室", title: "本站發布的資料分析與新聞稿" },
  );
  return (
    <section aria-labelledby="landing-latest-m" className="pt-12 md:hidden">
      <h2 id="landing-latest-m" className={mobileH2}>
        最新整理
      </h2>
      <ul className="mt-4 border-t border-ink-200">
        {rows.map((r) => (
          <MobileRow key={r.href} {...r} />
        ))}
      </ul>
    </section>
  );
}

/** 手機首頁「更多查法」（LK-310）：電腦版的三張入口卡＋捐款指南，手機收成清單 */
export function LandingMoreMobile() {
  return (
    <section aria-labelledby="landing-more-m" className="pt-12 pb-12 md:hidden">
      <h2 id="landing-more-m" className={mobileH2}>
        更多查法
      </h2>
      <ul className="mt-4 border-t border-ink-200">
        {ENTRIES.map((e) => (
          <MobileRow key={e.href} href={e.href} title={e.title} sub={e.text} />
        ))}
        <MobileRow href="/guides" title={GUIDES_TITLE} sub="捐款前查什麼、收據怎麼報稅。" />
      </ul>
    </section>
  );
}

// 只挑主要的八個；完整清單在頁尾與「資料說明」
const SOURCES = [
  ["衛生福利部", "公益勸募管理系統"],
  ["財政部", "非營利事業機關團體資料集"],
  ["勞動部", "違反勞動法令事業單位查詢"],
  ["環境部", "污染源裁處資料"],
  ["公共工程委員會", "拒絕往來廠商公告"],
  ["證交所・櫃買中心", "企業 ESG 資訊揭露"],
  ["各部會", "補（捐）助季報"],
  ["各組織官網", "年報與財務報告"],
] as const;

export function LandingSources() {
  return (
    <section aria-labelledby="landing-sources" className="grid items-start gap-6 pt-14 md:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)] md:gap-12 md:pt-20">
      <div>
        <h2 id="landing-sources" className="font-display text-[1.6rem] leading-tight font-extrabold text-ink-900 md:text-4xl">
          每一筆都有出處
        </h2>
        <p className="mt-2.5 text-base leading-relaxed text-ink-600">資料來自政府與公開揭露的來源，檔案裡每個數字都附連結，可以點回原始公告。</p>
        <Link href="/about" className="mt-2 inline-flex min-h-11 items-center font-bold text-brand-800 underline underline-offset-4 hover:text-brand-950">
          資料怎麼來、怎麼算 →
        </Link>
      </div>
      {/* LK-310：手機只留標題、一句話和「資料怎麼來」，八個來源收起來 */}
      <ul className="grid gap-x-8 border-t border-ink-200 max-md:hidden sm:grid-cols-2">
        {SOURCES.map(([agency, name]) => (
          <li key={name} className="reveal-row border-b border-ink-200 py-3 text-[0.9375rem] text-ink-900">
            <span className="block text-xs text-ink-500">{agency}</span>
            {name}
          </li>
        ))}
      </ul>
    </section>
  );
}

export function LandingInstagram() {
  return (
    // LK-228：官方 IG。白底外框卡，跟下面淺青底的「給組織」分得開；外連開新分頁
    <section
      aria-labelledby="landing-ig"
      className="reveal mt-14 flex flex-col gap-4 rounded-2xl border border-ink-200 bg-white px-6 py-6 md:mt-20 md:flex-row md:items-center md:gap-8 md:px-8 md:py-7"
    >
      <span aria-hidden className="hidden size-12 shrink-0 items-center justify-center rounded-2xl bg-brand-50 text-brand-800 md:flex">
        <InstagramIcon className="size-6" />
      </span>
      <div className="flex-1">
        <h2 id="landing-ig" className="font-display text-xl font-bold text-ink-900">
          在 Instagram 追蹤我們
        </h2>
        <p className="mt-1 max-w-xl leading-relaxed text-ink-600 max-md:hidden">用短影片帶你看懂組織的公開資料，新功能也會先在這裡說。</p>
      </div>
      <a
        href={SITE_INSTAGRAM_URL}
        target="_blank"
        rel="noopener noreferrer"
        className="inline-flex min-h-11 shrink-0 items-center justify-center gap-2 rounded-full border border-brand-300 px-6 font-bold whitespace-nowrap text-brand-900 transition-colors hover:bg-brand-50"
      >
        <InstagramIcon className="size-4 md:hidden" />
        追蹤 @npofile ↗
      </a>
    </section>
  );
}

export function LandingForOrgs() {
  return (
    // LK-195：頁面最後一塊、對象是組織（次要讀者），用淺底卡片降低視覺重量，不跟上方內容搶；按鈕沿用全站主要按鈕（玻璃青底＋深青墨字）
    <section
      aria-labelledby="landing-orgs"
      className="reveal mt-6 flex flex-col gap-4 rounded-2xl border border-brand-100 bg-brand-50 px-6 py-6 md:mt-20 md:flex-row md:items-center md:gap-8 md:px-8 md:py-7"
    >
      <div className="flex-1">
        <h2 id="landing-orgs" className="font-display text-xl font-bold text-ink-900">
          你是公益組織？
        </h2>
        <p className="mt-1 max-w-xl leading-relaxed text-ink-600 max-md:hidden">看看自己的資料公開到哪一級、還差哪幾項，並把層級徽章放上官網。</p>
      </div>
      <Link
        href="/for-orgs"
        className="inline-flex min-h-11 shrink-0 items-center justify-center rounded-full bg-brand-400 px-6 font-bold whitespace-nowrap text-brand-900 transition-colors hover:bg-brand-300"
      >
        給組織的說明 →
      </Link>
    </section>
  );
}
