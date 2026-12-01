import type { Metadata } from "next";
import { Suspense } from "react";

import { loadTopic, topicDescription, TopicOverviewSkeleton, TopicOverviewView } from "@/components/topic-overview";
import { SITE_OG_IMAGE } from "@/lib/site";
import { topicPath, topicTitle } from "@/lib/topics";

// LK-165：領域×縣市主題頁，自己的標題、描述與 canonical；不在清單上的組合 404，不產空頁
export async function generateMetadata({ params }: PageProps<"/categories/[code]/[city]">): Promise<Metadata> {
  const { code, city } = await params;
  let d;
  try {
    d = await loadTopic(decodeURIComponent(code), decodeURIComponent(city));
  } catch {
    return { title: "主題", robots: { index: false } };
  }
  if (!d) return { title: "找不到這一頁", robots: { index: false } };
  const title = topicTitle(d.topic);
  const description = topicDescription(d);
  const canonical = topicPath(d.topic.field, d.topic.city)!;
  return {
    title,
    description,
    alternates: { canonical },
    openGraph: { type: "website", title, description, url: canonical, locale: "zh_TW", images: [SITE_OG_IMAGE] },
    twitter: { card: "summary_large_image", title, description, images: [SITE_OG_IMAGE] },
  };
}

export default function TopicPage({ params }: PageProps<"/categories/[code]/[city]">) {
  return (
    <Suspense fallback={<TopicOverviewSkeleton />}>
      <TopicOverviewView params={params} />
    </Suspense>
  );
}
