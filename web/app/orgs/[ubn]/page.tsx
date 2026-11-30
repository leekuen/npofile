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
  return {
    title,
    description,
    alternates: { canonical },
    openGraph: { type: "website", title, description, url: canonical, locale: "zh_TW", images: [SITE_OG_IMAGE] },
  };
}

export default function OrgPage({ params, searchParams }: PageProps<"/orgs/[ubn]">) {
  return (
    <Suspense fallback={<OrgDetailSkeleton />}>
      <OrgDetailView params={params} searchParams={searchParams} />
    </Suspense>
  );
}
