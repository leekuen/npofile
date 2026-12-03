import type { Metadata } from "next";
import { Suspense } from "react";

import { CategoryOverviewSkeleton, CategoryOverviewView } from "@/components/category-overview";
import { categoryMetaDescription, categoryTitle } from "@/lib/page-seo";
import { getCategory } from "@/lib/server-api";
import { SITE_OG_IMAGE } from "@/lib/site";

// LK-138：每個分類頁自己的標題、描述與 canonical（同組織頁 LK-79 的做法）
export async function generateMetadata({ params }: PageProps<"/categories/[code]">): Promise<Metadata> {
  const { code } = await params;
  let c;
  try {
    c = await getCategory(decodeURIComponent(code));
  } catch {
    return { title: "分類", robots: { index: false } };
  }
  if (!c) return { title: "沒有這個分類", robots: { index: false } };
  const title = categoryTitle(c);
  const description = categoryMetaDescription(c);
  const canonical = `/categories/${c.code}`;
  // LK-209：有組織的領域才有專屬分享圖（同 share.png 的條件）
  const image = c.org_count > 0 ? { url: `/categories/${c.code}/share.png`, width: 1200, height: 630, alt: title } : SITE_OG_IMAGE;
  return {
    title,
    description,
    alternates: { canonical },
    openGraph: { type: "website", title, description, url: canonical, locale: "zh_TW", images: [image] },
    twitter: { card: "summary_large_image", title, description, images: [image] },
  };
}

export default function CategoryPage({ params }: PageProps<"/categories/[code]">) {
  return (
    <Suspense fallback={<CategoryOverviewSkeleton />}>
      <CategoryOverviewView params={params} />
    </Suspense>
  );
}
