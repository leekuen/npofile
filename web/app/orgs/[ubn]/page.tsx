import type { Metadata } from "next";
import { Suspense } from "react";

import { OrgDetailSkeleton, OrgDetailView } from "@/components/org-detail";
import { orgMetaDescription, orgTitle } from "@/lib/org-seo";
import { getOrg } from "@/lib/server-api";
import { SITE_OG_IMAGE } from "@/lib/site";

// LK-79：每個組織頁自己的標題、描述與 canonical，搜尋引擎與 AI 才分得出這是哪個組織。
// 分頁（?tab=）都指回組織頁本身，免得同一個組織被當成七個頁面。
export async function generateMetadata({ params }: PageProps<"/orgs/[ubn]">): Promise<Metadata> {
  const { ubn } = await params;
  let org;
  try {
    org = await getOrg(ubn);
  } catch {
    return { title: "組織", robots: { index: false } };
  }
  if (!org) return { title: "找不到這個組織", robots: { index: false } };
  const title = orgTitle(org);
  const description = orgMetaDescription(org);
  const canonical = `/orgs/${org.ubn}`;
  // LK-95：有資料的組織用自己的分享預覽圖（名稱、揭露層級、募款、裁罰）；其他沿用全站共用圖
  const image = org.has_data
    ? { url: `${canonical}/share.png`, width: 1200, height: 630, alt: `${org.name}：揭露層級、近 5 年公開募款與裁罰筆數` }
    : SITE_OG_IMAGE;
  // LK-305：資料不足又沒有裁罰、捐款、勸募的薄頁不給搜尋引擎收錄（照樣能開）；noindex 的頁不放 canonical（同 LK-209）
  const noindex = org.indexable === false;
  return {
    title,
    description,
    ...(noindex ? { robots: { index: false, follow: true } } : {}),
    // LK-148：同一頁的 Markdown 版，給 AI 助理直接讀
    alternates: noindex
      ? { types: { "text/markdown": `${canonical}/summary.md` } }
      : { canonical, types: { "text/markdown": `${canonical}/summary.md` } },
    openGraph: { type: "website", title, description, url: canonical, locale: "zh_TW", images: [image] },
    twitter: { card: "summary_large_image", title, description, images: [image] },
  };
}

export default function OrgPage({ params, searchParams }: PageProps<"/orgs/[ubn]">) {
  return (
    <Suspense fallback={<OrgDetailSkeleton />}>
      <OrgDetailView params={params} searchParams={searchParams} />
    </Suspense>
  );
}
