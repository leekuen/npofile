import Link from "next/link";
import type { ReactNode } from "react";

import { PENALTY_SCOPE } from "@/lib/disclaimers";
import { formatMoney, formatRocDate } from "@/lib/format";
import { avatarColor } from "@/lib/org-avatar";
import type { FieldPickOrg } from "@/lib/types";

import { newsDate } from "./org-news";
import { OrgAvatar } from "./org-avatar";
import { LevelBadge } from "./ui";

/**
 * 推薦卡（LK-52，LK-78 改版）：引導模式與領域區共用。
 * 上方領域色頂帶＋頭像（Logo 或字母章），理念當主角；下面一排標籤（募款中、無重大行政裁罰）、
 * 捐款用途與經費兩行、近期新聞一行，底部「看完整檔案」。整張卡點了到組織頁；裁罰標籤到裁罰分頁、新聞另開原文。
 * 沒有資料的行照樣列、寫「尚無資料」，讓人知道我們有查（LK-52）。
 */
export function PickCard({ o, field, penaltySources }: { o: FieldPickOrg; field?: string; penaltySources: string[] }) {
  const base = `/orgs/${o.ubn}`;
  const color = avatarColor(field);
  return (
    <article className="group/card relative flex h-full flex-col overflow-hidden rounded-2xl border border-ink-200 bg-white shadow-[var(--shadow-card)] transition duration-200 hover:-translate-y-1 hover:border-brand-300 hover:shadow-[var(--shadow-card-hover)] motion-reduce:hover:translate-y-0">
      <div
        aria-hidden
        className="h-20 shrink-0"
        style={{
          background: `radial-gradient(120% 140% at 100% 0%, ${color}38, transparent 60%), linear-gradient(135deg, ${color}26, ${color}08)`,
        }}
      />
      <div className="-mt-10 flex items-end justify-between gap-3 px-5">
        <OrgAvatar name={o.name} field={field} logoUrl={o.logo_url} variant="pick" />
        <span className="mb-1">
          <LevelBadge level={o.level} />
        </span>
      </div>

      <div className="flex flex-1 flex-col px-5 pt-3 pb-5">
        <h3 className="font-display text-lg leading-snug font-bold text-ink-900">
          {/* 整張卡的連結：after 撐滿整張卡 */}
          <Link href={base} className="line-clamp-2 after:absolute after:inset-0 after:content-[''] focus-visible:outline-none">
            {o.name}
          </Link>
        </h3>
        {o.city && <p className="mt-0.5 text-xs text-ink-600">{o.city}</p>}

        {o.mission !== undefined && (
          <div className="mt-4">
            {o.mission ? (
              <blockquote className="border-l-4 pl-3 text-[15px] leading-relaxed text-ink-800" style={{ borderColor: `${color}55` }}>
                <span className="line-clamp-4">{o.mission.summary}</span>
                {o.mission.summarized_by_site && <span className="mt-1 block text-xs text-ink-500">由本站用 AI 整理</span>}
              </blockquote>
            ) : (
              <p className="text-sm text-ink-500">理念：尚無資料</p>
            )}
          </div>
        )}

        <ul className="mt-4 flex flex-wrap gap-1.5 text-xs font-medium">
          {o.campaign && (
            <li className="inline-flex items-center gap-1.5 rounded-full bg-brand-50 px-2.5 py-1 text-brand-800 ring-1 ring-brand-200">
              <span aria-hidden className="size-1.5 animate-pulse rounded-full bg-brand-600 motion-reduce:animate-none" />
              募款中
            </li>
          )}
          <li className="relative z-10">
            {/* 有重大裁罰（LK-259）：只有指定名單的卡片會出現；首頁、領域頁的卡片本來就不列 */}
            {o.major_penalty ? (
              <Link
                href={`${base}?tab=penalties`}
                className="inline-flex items-center gap-1 rounded-full bg-red-50 px-2.5 py-1 text-red-800 ring-1 ring-red-200 transition-colors hover:bg-red-100"
              >
                <span aria-hidden>!</span>有重大裁罰紀錄
              </Link>
            ) : (
              <Link
                href={`${base}?tab=penalties`}
                title={[penaltySources.length ? `查過的來源：${penaltySources.join("、")}` : "", PENALTY_SCOPE].filter(Boolean).join("；")}
                className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-1 text-emerald-800 ring-1 ring-emerald-200 transition-colors hover:bg-emerald-100"
              >
                {/* LK-348：寫明是行政裁罰，免得讀成「沒有出過事」 */}
                <span aria-hidden>✓</span>無重大行政裁罰
              </Link>
            )}
          </li>
        </ul>

        <dl className="mt-4 space-y-3 border-t border-ink-100 pt-4 text-sm">
          <Fact label="捐款用途">
            <Purpose o={o} />
          </Fact>
          <Fact label="經費">
            {o.spending ? (
              <Spending line={o.spending} color={color} />
            ) : o.raised_5y > 0 ? (
              <span className="tabular-nums text-ink-900">近 5 年公開募款 {formatMoney(o.raised_5y)}</span>
            ) : (
              <NoData />
            )}
          </Fact>
          <Fact label="近期新聞">
            {o.news ? (
              <a
                href={o.news.url}
                target="_blank"
                rel="noopener noreferrer"
                className="relative z-10 block rounded-sm text-ink-900 underline decoration-ink-300 underline-offset-2 hover:text-brand-900 hover:decoration-brand-400"
              >
                <span className="line-clamp-2">{o.news.title}</span>
                <span className="mt-0.5 block text-xs text-ink-600 no-underline">
                  <span className="font-num tabular-nums">{newsDate(o.news.published_at)}</span>
                  <span aria-hidden className="mx-1.5 text-ink-300">·</span>
                  {o.news.media}
                  <span aria-hidden> ↗</span>
                  <span className="sr-only">（另開新視窗）</span>
                </span>
              </a>
            ) : (
              <NoData />
            )}
          </Fact>
        </dl>

        <div className="mt-auto pt-5">
          <span
            aria-hidden
            className="flex items-center justify-center gap-1.5 rounded-xl bg-brand-50 px-4 py-2.5 text-sm font-semibold text-brand-800 transition-colors group-hover/card:bg-brand-700 group-hover/card:text-white"
          >
            看完整檔案
            <span className="transition-transform group-hover/card:translate-x-1">→</span>
          </span>
        </div>
      </div>
    </article>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[4.25rem_minmax(0,1fr)] gap-2">
      <dt className="pt-px text-xs font-medium text-ink-500">{label}</dt>
      <dd className="min-w-0">{children}</dd>
    </div>
  );
}

function Purpose({ o }: { o: FieldPickOrg }) {
  if (o.campaign) {
    return (
      <>
        <span className="line-clamp-2 text-ink-900">{o.campaign.name}</span>
        <span className="mt-0.5 block text-xs tabular-nums text-ink-600">
          預募 {formatMoney(o.campaign.target)}・至 {formatRocDate(o.campaign.end_date)}
        </span>
      </>
    );
  }
  if (o.latest_project) {
    return (
      <>
        <span className="line-clamp-2 text-ink-900">{o.latest_project.name}</span>
        <span className="mt-0.5 block text-xs text-ink-600">
          最近一次公益勸募{o.latest_project.year ? `（${o.latest_project.year} 年）` : ""}
        </span>
      </>
    );
  }
  return <NoData />;
}

/**
 * 「每 100 元：服務 78／行政 15／募款 7（114 年財報）」→ 一條分段長條＋下面各段數字；
 * 讀不懂格式就照原文顯示。第一段（服務）用領域色，其他段用灰階。
 */
function Spending({ line, color }: { line: string; color: string }) {
  const m = line.match(/^(.*?)：(.*?)(?:（([^（）]*)）)?$/);
  const parts = m
    ? m[2].split("／").map((p) => {
        const x = p.trim().match(/^(.*?)\s*(\d+)$/);
        return x ? { label: x[1], value: Number(x[2]) } : null;
      })
    : [];
  if (!m || parts.length === 0 || parts.some((p) => p === null)) {
    return <span className="tabular-nums text-ink-900">{line}</span>;
  }
  const items = parts as { label: string; value: number }[];
  const shades = [color, "#7f9699", "#c2d1ce", "#dce6e4"];
  return (
    <>
      <span className="block text-xs text-ink-600">{m[1]}</span>
      <span aria-hidden className="mt-1.5 flex h-2 w-full overflow-hidden rounded-full bg-ink-100">
        {items.map((p, i) => (
          <span key={p.label} style={{ width: `${p.value}%`, backgroundColor: shades[i] ?? shades[3] }} className="h-full" />
        ))}
      </span>
      <span className="mt-1.5 flex flex-wrap gap-x-3 gap-y-0.5 text-xs tabular-nums text-ink-800">
        {items.map((p, i) => (
          <span key={p.label} className="inline-flex items-center gap-1 whitespace-nowrap">
            <span aria-hidden className="size-2 rounded-full" style={{ backgroundColor: shades[i] ?? shades[3] }} />
            {p.label} {p.value}
          </span>
        ))}
      </span>
      {m[3] && <span className="mt-0.5 block text-xs text-ink-500">{m[3]}</span>}
    </>
  );
}

function NoData() {
  return <span className="text-ink-500">尚無資料</span>;
}

/** 推薦卡一排：窄螢幕橫滑（露出下一張的邊，看得出可以滑），寬螢幕三欄。卡片行數多，平板寬度三欄太擠，到 lg 才排三欄 */
export const pickRow =
  "-mx-4 flex snap-x snap-mandatory scroll-px-4 gap-4 overflow-x-auto px-4 pt-1 pb-3 lg:mx-0 lg:scroll-px-0 lg:grid lg:grid-cols-3 lg:overflow-visible lg:px-0 lg:pb-0";
export const pickItem = "w-[85%] max-w-80 shrink-0 snap-start lg:w-auto lg:max-w-none";
