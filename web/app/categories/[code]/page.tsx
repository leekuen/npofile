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
  return {
    title,
    description,
    alternates: { canonical },
    openGraph: { type: "website", title, description, url: canonical, locale: "zh_TW", images: [SITE_OG_IMAGE] },
    twitter: { card: "summary_large_image", title, description, images: [SITE_OG_IMAGE] },
  };
}

export default function CategoryPage({ params }: PageProps<"/categories/[code]">) {
  return (
    <Suspense fallback={<CategoryOverviewSkeleton />}>
      <CategoryOverviewView params={params} />
    </Suspense>
  );
}
