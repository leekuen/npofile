import type { Metadata } from "next";
import { Suspense } from "react";

import { DonorTabs } from "@/components/donor-tabs";
import { PageHero } from "@/components/page-hero";
import { PoliticianList, PoliticianListSkeleton, PoliticianScopeNote, PoliticianSearchForm } from "@/components/politician-list";
import { searchResultRobots } from "@/lib/page-seo";

// LK-229：捐款人入口的「政治人物」分頁；帶搜尋字的結果不收錄（同捐款企業頁 LK-209）
export async function generateMetadata({ searchParams }: PageProps<"/politicians">): Promise<Metadata> {
  const robots = searchResultRobots((await searchParams).q);
  return {
    title: "政治人物的公益捐款",
    description: "立委、縣市長、議員與參選人以公職或參選人身分做的公益捐款：監察院政治獻金賸餘捐贈申報與新聞報導，每筆附出處。",
    ...(robots ? { robots } : { alternates: { canonical: "/politicians" } }),
  };
}

export default function PoliticiansPage({ searchParams }: PageProps<"/politicians">) {
  return (
    <div className="space-y-8">
      <PageHero
        top={<DonorTabs current="politicians" />}
        eyebrow="以公職或參選人身分的捐款"
        title="政治人物的公益捐款"
        lead="選後用剩的政治獻金捐給公益團體的申報紀錄，以及新聞提到的捐款。只列出有紀錄的人。"
      >
        <Suspense fallback={null}>
          <PoliticianSearchForm searchParams={searchParams} />
        </Suspense>
      </PageHero>
      <PoliticianScopeNote />
      <Suspense fallback={<PoliticianListSkeleton />}>
        <PoliticianList searchParams={searchParams} />
      </Suspense>
    </div>
  );
}
