import Link from "next/link";
import type { ReactNode } from "react";

import { PENALTY_SCOPE } from "@/lib/disclaimers";
import { CHECKLIST_ID } from "@/lib/disclosure-checklist";
import { formatCompact, formatMoney, formatNumber } from "@/lib/format";
import {
  bigMoney,
  contributionShare,
  documentRun,
  filingLine,
  financeFigures,
  growthSentence,
  latestContributions,
  latestRaised,
  penaltySummary,
  projectGoals,
  projectsSentence,
  raisedByYear,
  statCells,
  statusBadges,
  type StatCell,
} from "@/lib/org-highlights";
import { PUBLIC_RAISED_HREF, PUBLIC_RAISED_NOTE } from "@/lib/site";
import { noPenaltyText, PENALTY_SOURCE_PHRASE, PENALTY_SOURCES_HREF } from "@/lib/sources";
import type { OrgDetail } from "@/lib/types";

import { CountUp } from "./count-up";
import { LevelBadge, levelCaption, LevelProgress, order, TextLink } from "./ui";

// 組織頁首屏（LK-104，參考圖 docs/reference/lk-104/org-page-v2.png）：
// 三種視覺重量由上往下一層比一層輕——淡底身分帶 → 深色數字帶（全頁唯一深底）→ 白卡（主卡＋小卡）。
// 分類色只用在卡片頂端色條、分類標籤、「看全部」連結。

const tabHref = (ubn: string, tab: string) => (tab === "overview" ? `/orgs/${ubn}` : `/orgs/${ubn}?tab=${tab}`);

/** 名稱正下方的徽章：只放可驗證、全部準時這類事實；點了到對應分頁。
 * 綠色 ✓＝有資料可比對的事實；灰色 i＝沒資料的組織查不到裁罰（LK-183，不當成好消息） */
export function StatusBadges({ org, lead }: { org: OrgDetail; lead?: ReactNode }) {
  const badges = statusBadges(org);
  if (!badges.length && !lead) return null;
  return (
    <ul className={`flex flex-wrap gap-x-2 max-sm:-my-2 sm:gap-y-2 ${badges.length ? "" : "md:hidden"}`} aria-label="紀錄重點">
      {/* lead：只在手機出現的層級膠囊（LK-265）；電腦版這格不顯示 */}
      {lead && <li className="md:hidden">{lead}</li>}
      {badges.map((b) => (
        <li key={b.key}>
          {/* 手機點擊區 44px（LK-101），膠囊本身維持小尺寸 */}
          <BadgeLink href={b.href} fallback={tabHref(org.ubn, b.tab)}>
            <span
              className={`inline-flex items-center gap-1.5 rounded-full bg-white py-1 pr-3 pl-1.5 text-xs font-semibold ring-1 ring-inset sm:text-sm ${
                b.tone === "ok"
                  ? "text-emerald-800 ring-emerald-300 group-hover/badge:bg-emerald-50"
                  : "text-ink-700 ring-ink-300 group-hover/badge:bg-ink-50"
              }`}
            >
              <span
                aria-hidden
                className={`grid size-4 shrink-0 place-items-center rounded-full text-[0.65rem] text-white ${b.tone === "ok" ? "bg-emerald-700" : "bg-ink-500 font-bold"}`}
              >
                {b.tone === "ok" ? "✓" : "i"}
              </span>
              {b.text}
            </span>
          </BadgeLink>
        </li>
      ))}
    </ul>
  );
}

/** 徽章連結：同頁錨點（#give）用一般連結才會捲過去；其他連到分頁、不捲動 */
function BadgeLink({ href, fallback, children }: { href?: string; fallback: string; children: ReactNode }) {
  const cls = "group/badge inline-flex min-h-11 items-center sm:min-h-0";
  if (href) {
    return (
      <a href={href} className={cls}>
        {children}
      </a>
    );
  }
  return (
    <Link href={fallback} scroll={false} className={cls}>
      {children}
    </Link>
  );
}

/** 揭露層級膠囊（手機 <768px，LK-265）：取代層級大卡，放在名稱下方徽章列最前面；
 * 獎牌＋層名＋「N 層已達 M 層」，點了到檢核表。不分層級的組織寫「…的組織不分層級」 */
export function LevelPill({ org }: { org: OrgDetail }) {
  const lv = org.levels;
  const met = lv.layers.filter((l) => l.met).length;
  return (
    <Link
      href={`/orgs/${org.ubn}#${CHECKLIST_ID}`}
      className="group/badge inline-flex min-h-11 items-center sm:min-h-0"
    >
      <span className="inline-flex items-center gap-1.5 rounded-full bg-white py-1 pr-3 pl-1 text-xs font-semibold text-ink-800 ring-1 ring-brand-200 ring-inset group-hover/badge:bg-brand-50">
        {lv.active ? (
          <>
            <LevelBadge level={lv.level} />
            {levelCaption(lv.level)}
            <span className="font-normal text-ink-600">
              {lv.layers.length} 層已達 <span className="tabular-nums">{met}</span> 層
            </span>
          </>
        ) : (
          <span className="pl-2">{org.status_label}的組織不分層級</span>
        )}
        <span aria-hidden className="text-brand-800">
          ›
        </span>
      </span>
    </Link>
  );
}

/** 揭露層級卡：桌機在身分帶右側（直式），手機在身分帶下方一條（橫式；<768px 改用 LevelPill，LK-265） */
export function LevelCard({ org, className = "" }: { org: OrgDetail; className?: string }) {
  const lv = org.levels;
  const met = lv.layers.filter((l) => l.met).length;
  return (
    <section
      aria-label="揭露層級"
      className={`${className} flex items-center gap-3 rounded-2xl bg-white px-4 py-3 shadow-[0_2px_10px_rgba(15,58,66,0.08)] ring-1 ring-brand-100 lg:flex-col lg:gap-0 lg:px-4 lg:py-4 lg:text-center`}
    >
      <p className="hidden text-xs font-semibold text-ink-500 lg:block">揭露層級</p>
      <span className="scale-[0.6] -m-4 lg:m-0 lg:mt-2 lg:scale-90">
        <LevelBadge level={lv.level} size="xl" />
      </span>
      <div className="min-w-0 flex-1 lg:w-full">
        {lv.active ? (
          <>
            {/* 獎牌本身已寫層級（資料不足、銅～鑽石），這裡只寫層名，不重複（沒到銅級寫「還沒到銅級」，LK-158） */}
            <p className="font-display text-base font-bold text-ink-900 lg:mt-1.5 lg:text-lg">{levelCaption(lv.level)}</p>
            <p className="text-xs text-ink-600">
              <span className="lg:hidden">揭露層級 </span>
              {lv.layers.length} 層已達 <span className="font-semibold tabular-nums">{met}</span> 層
            </p>
            <LevelProgress level={lv.level} className="mt-2.5 hidden lg:grid" />
          </>
        ) : (
          <p className="text-sm text-ink-800">{org.status_label}的組織不分層級</p>
        )}
        <p className="text-xs font-semibold lg:mt-2.5">
          <Link href={`/orgs/${org.ubn}#${CHECKLIST_ID}`} className="inline-flex min-h-11 items-center text-brand-800 underline-offset-2 hover:underline lg:min-h-0">
            看檢核表 ›
          </Link>
        </p>
      </div>
    </section>
  );
}

/** 迷你折線（深色帶上用淺色線，最新一年一個白點） */
function Sparkline({ values }: { values: number[] }) {
  const w = 132;
  const h = 40;
  const max = Math.max(...values, 1);
  const pts = values.map((v, i) => [4 + (i * (w - 8)) / (values.length - 1), h - 4 - (v / max) * (h - 8)] as const);
  const last = pts[pts.length - 1];
  return (
    <svg aria-hidden width={w} height={h} viewBox={`0 0 ${w} ${h}`} className="shrink-0">
      <polyline
        points={pts.map((p) => p.join(",")).join(" ")}
        fill="none"
        stroke="var(--color-brand-300)"
        strokeWidth="3"
        strokeLinejoin="round"
        strokeLinecap="round"
      />
      <circle cx={last[0]} cy={last[1]} r="4" fill="white" />
    </svg>
  );
}

/** 手機兩欄：第一格整列寬；格數是偶數時最後一格也整列寬，不留半格空白。桌機一列排完 */
const STAT_TONES = {
  alert: { bg: "bg-red-900/70", soft: "text-red-100" },
} as const;

function StatBox({ cell, ubn, index, total }: { cell: StatCell; ubn: string; index: number; total: number }) {
  const first = index === 0;
  const wide = first || (total % 2 === 0 && index === total - 1);
  const border = first ? "" : `max-md:border-t md:border-l ${index === 2 && !wide ? "max-md:border-l" : ""}`;
  // 裁罰格（LK-143）：只有重大才有（LK-257），深紅；其他格沿用深綠底
  const tone = cell.tone ? STAT_TONES[cell.tone] : null;
  const soft = tone?.soft ?? "text-brand-200";
  return (
    <li
      style={order(index)}
      className={`stagger animate-rise border-white/12 ${wide ? "col-span-2 md:col-span-1" : ""} ${border} ${
        tone?.bg ?? ""
      }`}
    >
      <Link
        href={tabHref(ubn, cell.tab)}
        scroll={false}
        className="group flex h-full items-end justify-between gap-3 px-4 py-3.5 transition-colors hover:bg-white/5 sm:px-5 sm:py-4"
      >
        <span className="min-w-0">
          <span className={`block text-xs font-semibold tracking-wide ${soft}`}>
            {tone && <span aria-hidden>⚠ </span>}
            {cell.label}
          </span>
          <span className={`mt-1 block font-num font-extrabold leading-tight tabular-nums ${first ? "text-3xl sm:text-4xl" : "text-2xl sm:text-3xl"}`}>
            {cell.value}
            <small className={`ml-1 text-sm font-bold ${tone?.soft ?? "text-brand-100"}`}>{cell.unit}</small>
          </span>
          {cell.sub && <span className={`mt-0.5 block text-xs ${soft}`}>{cell.sub}</span>}
          {cell.note && <span className={`mt-0.5 block text-xs ${soft}`}>{cell.note}</span>}
        </span>
        {/* 迷你折線只放在最寬的第一格；其他格放不下，改放箭頭 */}
        {cell.spark && first ? (
          <Sparkline values={cell.spark} />
        ) : (
          <span aria-hidden className="self-start text-brand-300 transition-transform group-hover:translate-x-0.5">
            ›
          </span>
        )}
      </Link>
    </li>
  );
}

/** 深色數字帶：取代原本四張白色摘要卡；有資料才出格，完全沒有就只留一句話 */
export function StatBand({ org }: { org: OrgDetail }) {
  const cells = statCells(org);
  if (!cells.length) {
    return (
      <p className="rounded-2xl bg-ink-100 px-4 py-3 text-sm text-ink-700">
        這個組織還沒有公開募款、財報或服務成果。
        {org.agency_reports && (
          <TextLink href={tabHref(org.ubn, "donations")} scroll={false}>
            看一起夢想代為募款的月報
          </TextLink>
        )}
      </p>
    );
  }
  const cols = { 1: "md:grid-cols-1", 2: "md:grid-cols-[1.5fr_1fr]", 3: "md:grid-cols-[1.5fr_1fr_1fr]", 4: "md:grid-cols-[1.4fr_1fr_1fr_1fr]" }[cells.length];
  return (
    <section aria-label="重點數字">
      <ul
        className={`grid grid-cols-2 overflow-hidden rounded-2xl bg-brand-900 text-white shadow-[0_8px_20px_rgba(10,39,45,0.25)] ${cols}`}
      >
        {cells.map((c, i) => (
          <StatBox key={c.key} cell={c} ubn={org.ubn} index={i} total={cells.length} />
        ))}
      </ul>
    </section>
  );
}

// ── 總覽卡片 ───────────────────────────────────────────────────────────

const TONES = {
  money: { bar: "border-t-brand-600", chip: "bg-brand-100 text-brand-800", icon: "bg-brand-600", link: "text-brand-800" },
  proj: { bar: "border-t-blue-700", chip: "bg-blue-50 text-blue-800", icon: "bg-blue-700", link: "text-blue-800" },
  fin: { bar: "border-t-violet-700", chip: "bg-violet-50 text-violet-800", icon: "bg-violet-700", link: "text-violet-800" },
  rec: { bar: "border-t-emerald-700", chip: "bg-emerald-50 text-emerald-800", icon: "bg-emerald-700", link: "text-emerald-800" },
  alert: { bar: "border-t-red-700", chip: "bg-red-50 text-red-800", icon: "bg-red-700", link: "text-red-800" },
  plain: { bar: "border-t-ink-300", chip: "bg-ink-100 text-ink-700", icon: "bg-ink-500", link: "text-brand-800" },
} as const;
type Tone = keyof typeof TONES;

/** 卡片骨架：分類標籤 → 一句結論 → 內容 → 「看全部 ›」 */
export function HighlightCard({
  tone,
  icon,
  tag,
  title,
  more,
  wide = false,
  index = 0,
  children,
}: {
  tone: Tone;
  icon: string;
  tag: string;
  title?: ReactNode;
  more?: { href: string; label: string };
  wide?: boolean;
  index?: number;
  children?: ReactNode;
}) {
  const t = TONES[tone];
  return (
    <section
      style={order(index)}
      className={`stagger animate-rise surface flex flex-col border-t-4 p-4 sm:p-5 ${t.bar} ${wide ? "md:col-span-3" : ""}`}
    >
      <p className={`inline-flex items-center gap-1.5 self-start rounded-full py-0.5 pr-2.5 pl-1 text-xs font-bold tracking-wide ${t.chip}`}>
        <span aria-hidden className={`grid size-[1.125rem] place-items-center rounded-md text-[0.65rem] text-white ${t.icon}`}>
          {icon}
        </span>
        {tag}
      </p>
      {title && <h2 className={`mt-2 font-display font-bold text-pretty text-ink-900 ${wide ? "text-lg sm:text-xl" : "text-base"}`}>{title}</h2>}
      <div className="mt-2 flex-1">{children}</div>
      {more && (
        <p className="pt-3 text-sm font-bold">
          <Link href={more.href} scroll={false} className={`inline-flex min-h-11 items-center underline-offset-2 hover:underline sm:min-h-0 ${t.link}`}>
            {more.label} ›
          </Link>
        </p>
      )}
    </section>
  );
}

/** 主卡：錢從哪來——結論句＋最新年度大數字＋歷年長條 */
export function MoneyCard({ org, index }: { org: OrgDetail; index?: number }) {
  const rows = raisedByYear(org);
  const latest = latestRaised(rows);
  if (!latest) return null;
  const max = Math.max(...rows.map((r) => r.amount), 1);
  const hasPartial = rows.some((r) => r.partial);
  const big = bigMoney(latest.amount);
  const fin = latestContributions(org.financials ?? []);
  const src = [org.public_raised.permit > 0 && "衛福部公益勸募管理系統", org.public_raised.crowdfunding > 0 && "群眾集資平台"]
    .filter(Boolean)
    .join("、");
  return (
    <HighlightCard
      tone="money"
      icon="$"
      tag="公開募款"
      wide
      index={index}
      title={growthSentence(rows)}
      more={{ href: tabHref(org.ubn, "donations"), label: "看募款趨勢與捐款人" }}
    >
      <div className="grid gap-4 md:grid-cols-[16rem_minmax(0,1fr)] md:items-end md:gap-8">
        <div>
          <p className="font-num text-4xl font-extrabold leading-none tabular-nums text-brand-700 sm:text-[2.5rem]">
            {big.unit === "萬元" ? <CountUp value={Math.round(latest.amount / 1e4)} format="number" /> : big.value}
            <small className="ml-1 text-base font-bold">{big.unit}</small>
          </p>
          <p className="mt-1 text-xs text-ink-600">
            {latest.text}
            <span className="sr-only">：{latest.money}</span>
          </p>
          {src && <p className="mt-2 text-xs text-ink-500">來源：{src}</p>}
        </div>
        {rows.length >= 2 && (
          <ol className="flex h-32 items-end gap-2 sm:h-40 sm:gap-4" aria-label="歷年公開募款">
            {rows.map((r, i) => {
              const isLast = r.year === latest.year;
              return (
                <li key={r.year} className="flex h-full min-w-0 flex-1 flex-col items-center">
                  {/* LK-192：柱子只在「扣掉金額那行」的區域裡算比例；以前用整格百分比，
                      加上上下標籤會超出格子，高的柱子全被壓成一樣高 */}
                  <div className="flex min-h-0 w-full flex-1 flex-col items-center justify-end">
                    <span className={`mb-1 shrink-0 font-num text-xs leading-4 font-bold whitespace-nowrap tabular-nums ${isLast ? "text-brand-700" : "text-ink-800"}`}>
                      <span className="sr-only">民國 {r.year} 年 </span>
                      {r.amount > 0 ? formatCompact(r.amount) : "0"}
                    </span>
                    <span
                      aria-hidden
                      style={{
                        height: `calc((100% - 1.25rem) * ${Math.max(0.02, r.amount / max)})`,
                        opacity: isLast ? 1 : r.partial ? 0.3 : 0.5 + (0.35 * i) / rows.length,
                        animationDelay: `${0.15 + i * 0.08}s`,
                      }}
                      className="animate-grow-y block w-full shrink-0 origin-bottom rounded-t-lg rounded-b-sm bg-gradient-to-b from-brand-400 to-brand-700"
                    />
                  </div>
                  <span aria-hidden className="mt-1 shrink-0 text-xs text-ink-500 tabular-nums">
                    {r.year}
                    <span className="max-sm:hidden"> 年</span>
                    {/* 今年還沒過完，數字會再長。其他年留同高的隱形一行，柱子底線才對齊（LK-192） */}
                    {hasPartial && (
                      <span className={`block text-center text-[0.7rem] ${r.partial ? "" : "invisible"}`}>至今</span>
                    )}
                  </span>
                </li>
              );
            })}
          </ol>
        )}
      </div>
      {/* LK-167／LK-168：說明與財報捐款收入放卡片底部整列，左欄太窄會擠成好幾行 */}
      <div className="mt-4 space-y-1.5 border-t border-ink-100 pt-3">
        {/* LK-167：這個數字不是全部捐款，一句話＋完整說明連結 */}
        <p className="text-xs leading-relaxed text-ink-600">
          {PUBLIC_RAISED_NOTE}
          <TextLink href={PUBLIC_RAISED_HREF} className="ml-1">
            為什麼
          </TextLink>
        </p>
        {/* LK-168：有財報捐款收入就並列（不相加），讓人看到實際捐款的量級 */}
        {fin && (
          <p className="text-xs leading-relaxed text-ink-700">
            財報：民國 {fin.year} 年捐款收入{" "}
            <span className="font-num font-semibold whitespace-nowrap text-ink-900 tabular-nums">
              {formatCompact(fin.contributions as number)}
              {(fin.contributions as number) >= 1e4 ? "" : " "}元
            </span>
            （含不必申請勸募的捐款）
            {(fin.method === "ai" || fin.method === "ocr") && (
              <span className="ml-1 inline-block rounded bg-ink-100 px-1.5 whitespace-nowrap text-ink-700">機器讀取、可能有誤</span>
            )}
            <TextLink href={tabHref(org.ubn, "finance")} scroll={false} className="ml-1 whitespace-nowrap">
              看財務
            </TextLink>
          </p>
        )}
      </div>
    </HighlightCard>
  );
}

const rocYear = (iso: string | null) => (iso ? Number(iso.slice(0, 4)) - 1911 : null);

/** 捐款專案：達成目標的結論＋最近 3 案達成率＋進行中一行 */
export function ProjectsCard({ org, wide, index }: { org: OrgDetail; wide?: boolean; index?: number }) {
  if (!org.projects.length) return null;
  const g = projectGoals(org);
  const running = g.running[0];
  return (
    <HighlightCard
      tone="proj"
      icon="◎"
      tag="捐款專案"
      wide={wide}
      index={index}
      title={projectsSentence(g) ?? `近 5 年 ${formatNumber(org.projects.length)} 個捐款專案`}
      more={{ href: tabHref(org.ubn, "projects"), label: `看全部 ${formatNumber(org.projects.length)} 個專案` }}
    >
      {g.recent.length > 0 && (
        <ul className="space-y-2 text-sm">
          {g.recent.map(({ p, rate }) => (
            <li key={p.id} className="flex items-center gap-2">
              <span className="w-12 shrink-0 text-xs text-ink-600 tabular-nums">{rocYear(p.end_date ?? p.result_filed_on) ?? "—"} 年</span>
              <span aria-hidden className="h-2 flex-1 overflow-hidden rounded-full bg-ink-100">
                <span style={{ width: `${Math.min(100, rate)}%` }} className="animate-grow-x block h-full origin-left rounded-full bg-blue-700" />
              </span>
              <span className={`w-12 shrink-0 text-right font-num text-sm font-bold tabular-nums ${rate >= 100 ? "text-blue-800" : "text-ink-800"}`}>
                {rate}%
              </span>
            </li>
          ))}
        </ul>
      )}
      {running && (
        <p className="mt-2 text-xs text-ink-600">
          進行中：{running.name}
          {running.target ? `，目標 ${formatCompact(running.target)}${running.target >= 1e4 ? "" : " "}元` : ""}
          {g.running.length > 1 ? `（另 ${g.running.length - 1} 案）` : ""}
        </p>
      )}
    </HighlightCard>
  );
}

/** 錢怎麼用：捐款佔收入／已公開幾年年報＋最近有數字年度的收支＋年度書架（不出現「—」） */
export function FinanceCard({ org, wide, index }: { org: OrgDetail; wide?: boolean; index?: number }) {
  const docs = documentRun(org);
  const figs = financeFigures(org.financials);
  if (!docs.count && !figs) return null;
  const share = contributionShare(org.financials);
  const title = share
    ? `捐款佔收入 ${share.pct}%`
    : docs.years.length
      ? `已公開 ${formatNumber(docs.years.length)} 年年報與財報`
      : `民國 ${figs!.year} 年財務數字`;
  return (
    <HighlightCard
      tone="fin"
      icon="▤"
      tag="錢怎麼用"
      wide={wide}
      index={index}
      title={title}
      more={{ href: tabHref(org.ubn, "finance"), label: docs.count ? `看 ${formatNumber(docs.count)} 份年報與財報` : "看財務與年報" }}
    >
      {figs && (
        <dl className="flex flex-wrap gap-x-5 gap-y-2">
          {figs.items.map((it) => (
            <div key={it.label}>
              <dd className="font-num text-xl font-extrabold tabular-nums text-ink-900">
                {formatCompact(it.value)}
                {it.value < 1e4 && " 元"}
              </dd>
              <dt className="text-xs text-ink-600">
                民國 {figs.year} 年{it.label}
              </dt>
            </div>
          ))}
        </dl>
      )}
      {share && figs && share.year !== figs.year && <p className="mt-1 text-xs text-ink-500">捐款佔收入是民國 {share.year} 年</p>}
      {docs.years.length > 0 && (
        <ul className="mt-3 flex flex-wrap gap-1.5" aria-label="有公開報告的年度">
          {docs.years.slice(0, 5).map((y) => (
            <li
              key={y}
              className="min-w-12 flex-1 rounded-lg bg-violet-50 px-2 py-1.5 text-center text-xs font-bold text-violet-800 tabular-nums ring-1 ring-violet-200 ring-inset"
            >
              {y} 年
            </li>
          ))}
        </ul>
      )}
    </HighlightCard>
  );
}

/** 紀錄：裁罰、備查、法院解散公告，各一行（輕微裁罰不在總覽提，只在裁罰分頁「其他紀錄」，LK-132） */
export function RecordCard({ org, wide, index }: { org: OrgDetail; wide?: boolean; index?: number }) {
  const penalty = penaltySummary(org);
  const filing = filingLine(org);
  const lines: { ok: boolean | null; text: ReactNode }[] = [];
  if (filing) lines.push({ ok: filing.ok, text: filing.text });
  lines.push(
    org.court_dissolution
      ? { ok: false, text: `已向法院辦理解散（${org.court_dissolution.court}）` }
      : { ok: true, text: "沒有法院解散公告" },
  );
  // LK-348：有沒有裁罰都寫範圍，綠勾才不會被讀成「沒有出過事」
  lines.push({ ok: null, text: `裁罰${PENALTY_SCOPE}` });
  // 沒有裁罰（LK-183）：寫查了幾個來源、來源數連到資料說明；沒資料的組織用灰色，不打勾
  const [before, after] = noPenaltyText(org.has_data).split(PENALTY_SOURCE_PHRASE);
  // 重大才用紅色警告；只有一般裁罰降成中性灰（LK-257：照實寫出筆數與類型，但不用警示色）
  const major = penalty?.tone === "major";
  return (
    <HighlightCard
      tone={major ? "alert" : penalty ? "plain" : org.has_data ? "rec" : "plain"}
      icon={major ? "!" : penalty ? "i" : org.has_data ? "✓" : "i"}
      tag="紀錄"
      wide={wide}
      index={index}
      title={
        penalty ? (
          `${penalty.title}：${penalty.text}`
        ) : (
          <>
            {before}
            <TextLink href={PENALTY_SOURCES_HREF}>{PENALTY_SOURCE_PHRASE}</TextLink>
            {after}
          </>
        )
      }
      more={{ href: tabHref(org.ubn, "penalties"), label: "看裁罰紀錄" }}
    >
      <ul className="space-y-1.5 text-sm">
        {lines.map((l, i) => (
          <li key={i} className="flex gap-2">
            <span
              aria-hidden
              className={`w-4 shrink-0 text-center font-bold ${l.ok === true ? "text-emerald-700" : l.ok === false ? "text-red-700" : "text-ink-400"}`}
            >
              {l.ok === true ? "✓" : l.ok === false ? "!" : "·"}
            </span>
            <span className={l.ok === false ? "text-red-900" : "text-ink-800"}>{l.text}</span>
          </li>
        ))}
      </ul>
    </HighlightCard>
  );
}

/** 政府補助：總額＋筆數＋最多的機關 */
export function GrantsCard({ org, wide, index }: { org: OrgDetail; wide?: boolean; index?: number }) {
  if (!org.grants.length) return null;
  const total = org.grants.reduce((s, g) => s + g.amount, 0);
  const byAgency = new Map<string, number>();
  for (const g of org.grants) byAgency.set(g.agency, (byAgency.get(g.agency) ?? 0) + g.amount);
  const top = [...byAgency.entries()].sort((a, b) => b[1] - a[1])[0];
  return (
    <HighlightCard
      tone="plain"
      icon="◆"
      tag="政府補助"
      wide={wide}
      index={index}
      title={`近 5 年 ${formatNumber(org.grants.length)} 筆政府補助`}
      more={{ href: tabHref(org.ubn, "grants"), label: "看補助明細" }}
    >
      <p className="font-num text-xl font-extrabold tabular-nums text-ink-900">{formatMoney(total)}</p>
      {top && byAgency.size > 1 && <p className="mt-1 text-xs text-ink-600">最多來自{top[0]}</p>}
      {top && byAgency.size === 1 && <p className="mt-1 text-xs text-ink-600">來自{top[0]}</p>}
    </HighlightCard>
  );
}
