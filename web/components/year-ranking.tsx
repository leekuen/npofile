import Link from "next/link";
import { notFound } from "next/navigation";

import { formatMoney, formatNumber, formatRankMoney } from "@/lib/format";
import { jsonLdString } from "@/lib/org-seo";
import { ApiUnavailableError, getTopics, getYearRanking } from "@/lib/server-api";
import { absoluteUrl, PUBLIC_RAISED_HREF } from "@/lib/site";
import { collectionPageJsonLd } from "@/lib/structured-data";
import { rankingMetaDescription, rankingTitle } from "@/lib/topics";
import type { YearRanking } from "@/lib/types";

import { NextReads } from "./next-reads";
import { Card, ErrorBox, LevelBadge, PageHeader, PageLoader, SectionHeading, Stat, TextLink } from "./ui";

export function rankingDescription(r: YearRanking): string {
  return rankingMetaDescription({ year: r.year, org_count: r.org_count, total: r.total, top: r.top.map((o) => o.name) });
}

/** 年度公益勸募實募排行（LK-165）：只有 /api/topics 列出的年度有頁（當年至少 20 個組織有實募）。
 * LK-334：一進來先看到前幾名——金額短寫、口徑說明移到排行後面（上方留一句連過去）、頁尾接年度報告與捐款指南 */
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
              className={`inline-flex min-h-11 items-center rounded-full px-3 font-medium tabular-nums md:min-h-9 md:px-3.5 ${
                y === r.year ? "bg-brand-800 text-white" : "bg-white text-ink-800 ring-1 ring-ink-200 hover:bg-brand-50"
              }`}
            >
              {/* 手機只顯示年份數字，五顆才排得進一行（標題已經寫了民國）；報讀軟體仍念「民國 N 年」 */}
              <span className="max-md:sr-only">民國&nbsp;</span>
              {y}
              <span className="max-md:sr-only">&nbsp;年</span>
            </Link>
          ))}
        </nav>
        <dl className="grid grid-cols-2 gap-3 pt-2">
          <Stat label="申報實募的組織" value={formatNumber(r.org_count)} />
          <Stat label="合計實募" value={<span title={formatMoney(r.total)}>{formatRankMoney(r.total)}</span>} />
        </dl>
        {ongoing && <p className="text-xs text-ink-600">民國 {r.year} 年還在申報中，數字會再增加。</p>}
      </PageHeader>

      <section>
        <div className="mb-3 flex flex-wrap items-baseline justify-between gap-x-4">
          <SectionHeading>前 {r.top.length} 名</SectionHeading>
          <a
            href="#scope"
            className="inline-flex min-h-11 items-center gap-1 text-sm text-brand-800 underline underline-offset-2 hover:text-brand-950 md:min-h-0"
          >
            只算向衛福部申報的公開募款，不是全部捐款
            <span aria-hidden className="inline-block">
              ↓
            </span>
          </a>
        </div>
        <RankingList rows={r.top} />
      </section>

      {/* 口徑說明（LK-167）：原本在排行上方，內容不變；上方那一句連過來 */}
      <section aria-labelledby="scope" className="surface space-y-2 p-4 sm:p-5">
        <h2 id="scope" className="font-display text-lg font-bold text-ink-900 scroll-mt-36">
          金額怎麼算
        </h2>
        <p className="text-sm leading-relaxed text-ink-700">
          金額是組織向衛福部公益勸募管理系統申報的實募金額，同一組織當年的勸募活動合計；不含群眾集資，也不含定期定額、會員、企業等不必申請勸募許可的捐款，不是組織全部的捐款。
          <TextLink href={PUBLIC_RAISED_HREF} className="ml-1">
            說明
          </TextLink>
        </p>
      </section>

      <NextReads reportYear={r.year} slugs={["check-before-donating", "donate-by-cause"]} />
    </div>
  );
}

/** 排行的列：金額短寫，完整金額在組織頁。手機第二行放縣市與揭露層級；電腦維持一行、層級在金額右邊。
 * 不用領域×縣市頁的 OrgList：那一頁這次不改 */
function RankingList({ rows }: { rows: YearRanking["top"] }) {
  return (
    <Card className="p-0 sm:p-0">
      <ol className="divide-y divide-ink-100">
        {rows.map((o, i) => (
          <li key={o.ubn} className="flex items-start gap-3 px-4 py-3 text-sm md:items-center">
            <span className="w-6 shrink-0 text-right font-semibold tabular-nums text-ink-500">{i + 1}</span>
            <span className="min-w-0 flex-1 break-words">
              <TextLink href={`/orgs/${o.ubn}`}>{o.name}</TextLink>
              <span className="ml-2 text-xs text-ink-500 max-md:hidden">{o.city}</span>
              <span className="mt-1 flex items-center gap-2 text-xs text-ink-500 md:hidden">
                {o.city}
                <LevelBadge level={o.disclosure_level} />
              </span>
            </span>
            <span className="flex shrink-0 items-center gap-2">
              <span className="whitespace-nowrap tabular-nums">{formatRankMoney(o.raised)}</span>
              <span className="max-md:hidden">
                <LevelBadge level={o.disclosure_level} />
              </span>
            </span>
          </li>
        ))}
      </ol>
    </Card>
  );
}

export function YearRankingSkeleton() {
  return <PageLoader />;
}
