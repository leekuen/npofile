import type { Metadata } from "next";
import { unstable_rethrow } from "next/navigation";
import { Suspense } from "react";

import { DonorDetailSkeleton, DonorDetailView } from "@/components/donor-detail";
import { donorMetaDescription, donorTitle } from "@/lib/page-seo";
import { getDonor } from "@/lib/server-api";
import { SITE_OG_IMAGE } from "@/lib/site";

// LK-138：每個捐款企業頁自己的標題、描述與 canonical（同組織頁 LK-79 的做法）
export async function generateMetadata({ params }: PageProps<"/donors/[id]">): Promise<Metadata> {
  const { id } = await params;
  let donor;
  try {
    donor = await getDonor(id);
  } catch (e) {
    unstable_rethrow(e); // 合併掉的舊網址要轉走（LK-144），不能被這裡吞掉
    return { title: "捐款企業", robots: { index: false } };
  }
  if (!donor) return { title: "找不到這個捐款企業或團體", robots: { index: false } };
  const title = donorTitle(donor);
  const description = donorMetaDescription(donor);
  const canonical = `/donors/${donor.id}`;
  return {
    title,
    description,
    alternates: { canonical },
    openGraph: { type: "website", title, description, url: canonical, locale: "zh_TW", images: [SITE_OG_IMAGE] },
    twitter: { card: "summary_large_image", title, description, images: [SITE_OG_IMAGE] },
  };
}

export default function DonorPage({ params }: PageProps<"/donors/[id]">) {
  return (
    <Suspense fallback={<DonorDetailSkeleton />}>
      <DonorDetailView params={params} />
    </Suspense>
  );
}
