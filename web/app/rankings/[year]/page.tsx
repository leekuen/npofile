import type { Metadata } from "next";
import { Suspense } from "react";

import { rankingDescription, YearRankingSkeleton, YearRankingView } from "@/components/year-ranking";
import { getYearRanking } from "@/lib/server-api";
import { SITE_OG_IMAGE } from "@/lib/site";
import { rankingTitle } from "@/lib/topics";

// LK-165：年度公益勸募實募排行，每年一頁；不夠厚的年度 404
export async function generateMetadata({ params }: PageProps<"/rankings/[year]">): Promise<Metadata> {
  const { year } = await params;
  let r;
  try {
    r = await getYearRanking(year);
  } catch {
    return { title: "年度募款排行", robots: { index: false } };
  }
  if (!r) return { title: "找不到這一年的排行", robots: { index: false } };
  const title = rankingTitle(r.year);
  const description = rankingDescription(r);
  const canonical = `/rankings/${r.year}`;
  return {
    title,
    description,
    alternates: { canonical },
    openGraph: { type: "website", title, description, url: canonical, locale: "zh_TW", images: [SITE_OG_IMAGE] },
    twitter: { card: "summary_large_image", title, description, images: [SITE_OG_IMAGE] },
  };
}

export default function RankingPage({ params }: PageProps<"/rankings/[year]">) {
  return (
    <Suspense fallback={<YearRankingSkeleton />}>
      <YearRankingView params={params} />
    </Suspense>
  );
}
