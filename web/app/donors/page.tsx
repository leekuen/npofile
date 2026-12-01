import type { Metadata } from "next";
import { Suspense } from "react";

import { DonorSearch, DonorSearchForm, DonorSearchFormSkeleton, DonorSearchSkeleton } from "@/components/donor-search";
import { PageHero } from "@/components/page-hero";

export const metadata: Metadata = { title: "捐款企業" };

export default function DonorsPage({ searchParams }: PageProps<"/donors">) {
  return (
    <div className="space-y-8">
      {/* LK-126：頁首改成和首頁同一套色帶，搜尋放在色帶裡 */}
      <PageHero eyebrow="企業與團體的公開捐贈" title="捐款企業與團體" lead="依衛福部勸募捐贈人清冊、公開資訊觀測站重大訊息、保險業公開資訊等公開紀錄彙整，近 5 年。">
        <Suspense fallback={<DonorSearchFormSkeleton />}>
          <DonorSearchForm searchParams={searchParams} />
        </Suspense>
      </PageHero>
      <Suspense fallback={<DonorSearchSkeleton />}>
        <DonorSearch searchParams={searchParams} />
      </Suspense>
    </div>
  );
}
