import type { Metadata } from "next";
import { unstable_rethrow } from "next/navigation";
import { Suspense } from "react";

import { DonorDetailSkeleton, DonorDetailView } from "@/components/donor-detail";
import { donorMetaDescription, donorTitle } from "@/lib/page-seo";
import { getDonor, getDonorCredited } from "@/lib/server-api";
import { SITE_OG_IMAGE } from "@/lib/site";

// LK-138：每個捐款企業頁自己的標題、描述與 canonical（同組織頁 LK-79 的做法）
export async function generateMetadata({ params }: PageProps<"/donors/[id]">): Promise<Metadata> {
  const { id } = await params;
  let donor, credited;
  try {
    donor = await getDonor(id);
    if (!donor) credited = await getDonorCredited(id);
  } catch (e) {
    unstable_rethrow(e); // 合併掉的舊網址要轉走（LK-144），不能被這裡吞掉
    return { title: "捐款企業", robots: { index: false } };
  }
  // LK-357：說明頁內容很少，不給搜尋引擎收錄、也不進網站地圖；該收錄的是子公司的頁
  if (credited) {
    return {
      title: `${credited.name}：捐款記在子公司名下`,
      description: `${credited.name}公告的捐款記在子公司名下：${credited.subsidiaries.map((s) => s.name).join("、")}。`,
      robots: { index: false, follow: true },
    };
  }
  if (!donor) return { title: "找不到這個捐款企業或團體", robots: { index: false } };
  const title = donorTitle(donor);
  const description = donorMetaDescription(donor);
  const canonical = `/donors/${donor.id}`;
  // LK-209：近 5 年有公開捐款的才有專屬分享圖（同 share.png 的條件），其他用全站共用圖
  const image =
    "donation_count" in donor && donor.donation_count > 0
      ? { url: `/donors/${donor.id}/share.png`, width: 1200, height: 630, alt: `${donor.name}的公開捐款紀錄` }
      : SITE_OG_IMAGE;
  // LK-305：近 5 年總額未滿門檻的薄頁不給搜尋引擎收錄（照樣能開、站內照樣連得到）；noindex 的頁不放 canonical（同 LK-209）
  const noindex = "indexable" in donor && donor.indexable === false;
  return {
    title,
    description,
    ...(noindex ? { robots: { index: false, follow: true } } : { alternates: { canonical } }),
    openGraph: { type: "website", title, description, url: canonical, locale: "zh_TW", images: [image] },
    twitter: { card: "summary_large_image", title, description, images: [image] },
  };
}

export default function DonorPage({ params }: PageProps<"/donors/[id]">) {
  return (
    <Suspense fallback={<DonorDetailSkeleton />}>
      <DonorDetailView params={params} />
    </Suspense>
  );
}
