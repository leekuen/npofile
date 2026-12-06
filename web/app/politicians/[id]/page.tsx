import type { Metadata } from "next";
import { Suspense } from "react";

import { PoliticianDetailSkeleton, PoliticianDetailView, politicianLine } from "@/components/politician-detail";
import { getPolitician } from "@/lib/server-api";
import { SITE_OG_IMAGE } from "@/lib/site";

// LK-227：政治人物頁的標題、描述與 canonical（同企業頁 LK-138 的做法）
export async function generateMetadata({ params }: PageProps<"/politicians/[id]">): Promise<Metadata> {
  const { id } = await params;
  let p;
  try {
    p = await getPolitician(id);
  } catch {
    return { title: "政治人物", robots: { index: false } };
  }
  if (!p) return { title: "找不到這位政治人物", robots: { index: false } };
  const title = `${p.name}（${politicianLine(p)}）的公益捐款`;
  const description = `${p.name}（${p.title}）的公益捐款：政治獻金賸餘捐贈的申報紀錄與新聞報導，每筆附出處。`;
  const canonical = `/politicians/${p.id}`;
  return {
    title,
    description,
    alternates: { canonical },
    openGraph: { type: "website", title, description, url: canonical, locale: "zh_TW", images: [SITE_OG_IMAGE] },
    twitter: { card: "summary_large_image", title, description, images: [SITE_OG_IMAGE] },
  };
}

export default function PoliticianPage({ params }: PageProps<"/politicians/[id]">) {
  return (
    <Suspense fallback={<PoliticianDetailSkeleton />}>
      <PoliticianDetailView params={params} />
    </Suspense>
  );
}
