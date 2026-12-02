import type { Metadata } from "next";
import { Suspense } from "react";

import { PressArticleSkeleton, PressArticleView } from "@/components/press";
import { getPressRelease } from "@/lib/server-api";
import { SITE_OG_IMAGE } from "@/lib/site";

// LK-189：單篇新聞稿；草稿或不存在 404
export async function generateMetadata({ params }: PageProps<"/press/[slug]">): Promise<Metadata> {
  const { slug } = await params;
  let r;
  try {
    r = await getPressRelease(slug);
  } catch {
    return { title: "新聞稿", robots: { index: false } };
  }
  if (!r) return { title: "找不到這篇新聞稿", robots: { index: false } };
  const canonical = `/press/${r.slug}`;
  return {
    title: r.title,
    description: r.summary,
    alternates: {
      canonical,
      types: { "application/rss+xml": [{ url: "/press/feed.xml", title: "非營利檔案 NPOFile 新聞室" }] },
    },
    openGraph: {
      type: "article",
      title: r.title,
      description: r.summary,
      url: canonical,
      locale: "zh_TW",
      publishedTime: r.published_at,
      modifiedTime: r.updated_at,
      images: [SITE_OG_IMAGE],
    },
    twitter: { card: "summary_large_image", title: r.title, description: r.summary, images: [SITE_OG_IMAGE] },
  };
}

export default function PressReleasePage({ params }: PageProps<"/press/[slug]">) {
  return (
    <Suspense fallback={<PressArticleSkeleton />}>
      <PressArticleView params={params} />
    </Suspense>
  );
}
