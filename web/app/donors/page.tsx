import type { Metadata } from "next";
import { Suspense } from "react";

import { DonorCoverageNote } from "@/components/donor-coverage-note";
import { DonorSearch, DonorSearchForm, DonorSearchFormSkeleton, DonorSearchSkeleton } from "@/components/donor-search";
import { PageHero } from "@/components/page-hero";

export const metadata: Metadata = { title: "捐款企業" };

export default function DonorsPage({ searchParams }: PageProps<"/donors">) {
  return (
    <div className="space-y-8">
      {/* LK-126：頁首改成和首頁同一套色帶，搜尋放在色帶裡 */}
      <PageHero eyebrow="企業與團體的公開捐贈" title="捐款企業與團體" lead="依近 5 年各勸募活動公開的捐贈人清冊彙整。">
        <Suspense fallback={<DonorSearchFormSkeleton />}>
          <DonorSearchForm searchParams={searchParams} />
        </Suspense>
      </PageHero>
      {/* LK-149：資料範圍與限制＋請當事方提供資料 */}
      <DonorCoverageNote />
      <Suspense fallback={<DonorSearchSkeleton />}>
        <DonorSearch searchParams={searchParams} />
      </Suspense>
    </div>
  );
}
