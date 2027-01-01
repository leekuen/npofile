import type { Metadata } from "next";
import { Suspense } from "react";

import { DonorCoverageNote } from "@/components/donor-coverage-note";
import { DonorTabs } from "@/components/donor-tabs";
import { DonorSearch, DonorSearchForm, DonorSearchFormSkeleton, DonorSearchSkeleton } from "@/components/donor-search";
import { FunderListPromo } from "@/components/funder-list-promo";
import { NextReads } from "@/components/next-reads";
import { PageHero } from "@/components/page-hero";
import { searchResultRobots } from "@/lib/page-seo";
import { latestReportYear } from "@/lib/server-api";

// LK-148：每頁自己的描述與 canonical（帶 ?page= 的指回這一頁）
// LK-209：帶搜尋字 ?q= 的站內搜尋結果改成 noindex、不放 canonical
export async function generateMetadata({ searchParams }: PageProps<"/donors">): Promise<Metadata> {
  const robots = searchResultRobots((await searchParams).q);
  return {
    title: "捐款企業",
    description: "台灣企業與團體近 5 年捐給非營利組織的公開紀錄排行：依衛福部勸募捐贈人清冊、公開資訊觀測站重大訊息、保險業公開資訊等彙整。",
    ...(robots ? { robots } : { alternates: { canonical: "/donors" } }),
  };
}

export default function DonorsPage({ searchParams }: PageProps<"/donors">) {
  return (
    <div className="space-y-5 md:space-y-8">
      {/* LK-126：頁首改成和首頁同一套色帶，搜尋放在色帶裡 */}
      <PageHero compact top={<DonorTabs current="companies" compact />} eyebrow="企業與團體的公開捐贈" title="捐款企業與團體" lead="依衛福部勸募捐贈人清冊、公開資訊觀測站重大訊息、保險業公開資訊等公開紀錄彙整，近 5 年。">
        <Suspense fallback={<DonorSearchFormSkeleton />}>
          <DonorSearchForm searchParams={searchParams} />
        </Suspense>
      </PageHero>
      <Suspense fallback={<DonorSearchSkeleton />}>
        <DonorSearch searchParams={searchParams} />
      </Suspense>
      <FunderListPromo />
      {/* LK-149：資料範圍與限制＋請當事方提供資料；LK-320 移到排行後面 */}
      <DonorCoverageNote />
      <Suspense fallback={null}>
        <DonorNextReads />
      </Suspense>
    </div>
  );
}

/** 看完排行有下一步（LK-320）：最近一個過完年度的報告＋捐款指南 */
async function DonorNextReads() {
  return <NextReads reportYear={await latestReportYear()} slugs={["check-before-donating", "donate-by-cause"]} />;
}
