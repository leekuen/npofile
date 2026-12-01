import type { Metadata } from "next";
import { Suspense } from "react";

import { DonorCoverageNote } from "@/components/donor-coverage-note";
import { DonorSearch, DonorSearchForm, DonorSearchFormSkeleton, DonorSearchSkeleton } from "@/components/donor-search";
import { PageHero } from "@/components/page-hero";

// LK-148：每頁自己的描述與 canonical（帶 ?page=、?q= 的都指回這一頁）
export const metadata: Metadata = {
  title: "捐款企業",
  description: "台灣企業與團體近 5 年捐給非營利組織的公開紀錄排行：依衛福部勸募捐贈人清冊、公開資訊觀測站重大訊息、保險業公開資訊等彙整。",
  alternates: { canonical: "/donors" },
};

export default function DonorsPage({ searchParams }: PageProps<"/donors">) {
  return (
    <div className="space-y-8">
      {/* LK-126：頁首改成和首頁同一套色帶，搜尋放在色帶裡 */}
      <PageHero eyebrow="企業與團體的公開捐贈" title="捐款企業與團體" lead="依衛福部勸募捐贈人清冊、公開資訊觀測站重大訊息、保險業公開資訊等公開紀錄彙整，近 5 年。">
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
