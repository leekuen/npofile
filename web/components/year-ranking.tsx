import Link from "next/link";
import { notFound } from "next/navigation";

import { formatMoney, formatNumber } from "@/lib/format";
import { jsonLdString } from "@/lib/org-seo";
import { ApiUnavailableError, getTopics, getYearRanking } from "@/lib/server-api";
import { absoluteUrl, PUBLIC_RAISED_HREF } from "@/lib/site";
import { collectionPageJsonLd } from "@/lib/structured-data";
import { rankingMetaDescription, rankingTitle } from "@/lib/topics";
import type { YearRanking } from "@/lib/types";

import { OrgList } from "./topic-overview";
import { ErrorBox, LevelBadge, PageHeader, PageLoader, SectionHeading, Stat, TextLink } from "./ui";

export function rankingDescription(r: YearRanking): string {
  return rankingMetaDescription({ year: r.year, org_count: r.org_count, total: r.total, top: r.top.map((o) => o.name) });
}

/** 年度公益勸募實募排行（LK-165）：只有 /api/topics 列出的年度有頁（當年至少 20 個組織有實募） */
export async function YearRankingView({ params }: { params: Promise<{ year: string }> }) {
  const { year } = await params;
  let r: YearRanking | null;
  let since: number;
  try {
    [r, { since_roc_year: since }] = await Promise.all([getYearRanking(year), getTopics()]);
  } catch (e) {
    if (e instanceof ApiUnavailableError) {
      return <ErrorBox title="目前讀不到排行資料">資料服務暫時沒有回應，請稍後重新整理。</ErrorBox>;
    }
    throw e;
  }
  if (!r) notFound();
  const title = rankingTitle(r.year);
  const path = `/rankings/${r.year}`;
  // 近 5 年的最後一年就是今年：還在申報，數字會再變
  const ongoing = r.year >= since + 4;

  return (
    <div className="space-y-8">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{
          __html: jsonLdString(
            collectionPageJsonLd(absoluteUrl(path), {
              name: title,
              description: rankingDescription(r),
              crumbs: [{ name: title, path }],
              listName: `${title}：前 ${r.top.length} 名`,
              orgs: r.top,
            }),
          ),
        }}
      />
      <PageHeader crumbs={[{ href: "/", label: "組織" }, { label: "年度募款排行" }]} title={title}>
        <nav aria-label="年度" className="flex flex-wrap gap-2 pt-1 text-sm">
          {r.years.map((y) => (
            <Link
              key={y}
              href={`/rankings/${y}`}
              aria-current={y === r.year ? "page" : undefined}
              className={`inline-flex min-h-11 items-center rounded-full px-3.5 font-medium tabular-nums md:min-h-9 ${
                y === r.year ? "bg-brand-800 text-white" : "bg-white text-ink-800 ring-1 ring-ink-200 hover:bg-brand-50"
              }`}
            >
              民國 {y} 年
            </Link>
          ))}
        </nav>
        <dl className="grid grid-cols-2 gap-3 pt-2">
          <Stat label="申報實募的組織" value={formatNumber(r.org_count)} />
          <Stat label="合計實募" value={formatMoney(r.total)} />
        </dl>
        <p className="text-xs text-ink-600">
          {ongoing ? `民國 ${r.year} 年還在申報中，數字會再增加。` : ""}
          金額是組織向衛福部公益勸募管理系統申報的實募金額，同一組織當年的勸募活動合計；不含群眾集資，也不含定期定額、會員、企業等不必申請勸募許可的捐款，不是組織全部的捐款。
          <TextLink href={PUBLIC_RAISED_HREF} className="ml-1">
            說明
          </TextLink>
        </p>
        <p className="text-sm">
          <TextLink href={`/reports/${r.year}`}>民國 {r.year} 年公益勸募數據報告：總額、案數、逾期備查與裁罰</TextLink>
        </p>
      </PageHeader>

      <section>
        <SectionHeading className="mb-3">前 {r.top.length} 名</SectionHeading>
        <OrgList
          rows={r.top.map((o) => ({
            ...o,
            right: (
              <span className="flex items-center gap-2">
                <span className="tabular-nums">{formatMoney(o.raised)}</span>
                <span className="hidden sm:inline">
                  <LevelBadge level={o.disclosure_level} />
                </span>
              </span>
            ),
          }))}
        />
      </section>
    </div>
  );
}

export function YearRankingSkeleton() {
  return <PageLoader />;
}
