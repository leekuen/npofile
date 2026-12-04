import type { Metadata } from "next";
import { Suspense } from "react";

import { HomeGuide, HomeGuideSkeleton } from "@/components/home-guide";
import { OrgSearch, OrgSearchSkeleton } from "@/components/org-search";
import { StatsCards, StatsSkeleton } from "@/components/stats-cards";
import { searchResultRobots } from "@/lib/page-seo";
import { HOME_TITLE, SITE_DESCRIPTION, SITE_NAME, SITE_OG_IMAGE } from "@/lib/site";

// LK-148：首頁 canonical 固定是 /（篩選的 ?field=、分頁都指回首頁）。
// LK-209：標題帶搜尋字；帶搜尋字 ?q= 的站內搜尋結果改成 noindex、不放 canonical。
export async function generateMetadata({ searchParams }: PageProps<"/">): Promise<Metadata> {
  const robots = searchResultRobots((await searchParams).q);
  const shared = {
    title: { absolute: HOME_TITLE },
    openGraph: { type: "website" as const, siteName: SITE_NAME, locale: "zh_TW", title: HOME_TITLE, description: SITE_DESCRIPTION, images: [SITE_OG_IMAGE] },
    twitter: { card: "summary_large_image" as const, title: HOME_TITLE, description: SITE_DESCRIPTION, images: [SITE_OG_IMAGE] },
  };
  return robots ? { ...shared, robots } : { ...shared, alternates: { canonical: "/" } };
}

type Search = Record<string, string | string[] | undefined>;

/** 網址帶這些參數（有值沒值都算）就是查資料庫模式：舊連結（搜尋、篩選、排序、分頁）照舊（LK-51） */
const DB_PARAMS = ["q", "city", "status", "ordering", "field", "sub", "target", "level", "penalty", "ptype", "page"];

function isDbMode(sp: Search) {
  return sp.mode === "db" || DB_PARAMS.some((k) => k in sp);
}

export default function Home({ searchParams }: PageProps<"/">) {
  return (
    <Suspense fallback={<HomeGuideSkeleton />}>
      <HomeBody searchParams={searchParams} />
    </Suspense>
  );
}

async function HomeBody({ searchParams }: { searchParams: Promise<Search> }) {
  const sp = await searchParams;
  const db = isDbMode(sp);
  // 引導模式「我在意的事」（LK-56）：網址 care=spending,mission
  const care = typeof sp.care === "string" ? sp.care : "";
  // 點進的領域（LK-78）：網址 pick=welfare；不用 field（那是查資料庫的篩選）
  const pick = typeof sp.pick === "string" ? sp.pick : "";
  // 再推薦三個到第幾輪（LK-80）：0 起算；亂打的當 0，超過的後端取餘數
  const round = Math.max(Number.parseInt(typeof sp.round === "string" ? sp.round : "", 10) || 0, 0);
  return (
    <div className="space-y-6">
      {/* 模式切換不在這裡放：登陸頁（LK-123）由主視覺與入口卡分流；點進領域的在 HomeGuide、查資料庫的在 OrgSearch 的色帶裡（LK-126） */}
      {db ? (
        <Suspense fallback={<OrgSearchSkeleton />}>
          <OrgSearch
            searchParams={searchParams}
            stats={
              <Suspense fallback={<StatsSkeleton />}>
                <StatsCards />
              </Suspense>
            }
          />
        </Suspense>
      ) : (
        <HomeGuide care={care} pick={pick} round={round} />
      )}
    </div>
  );
}
