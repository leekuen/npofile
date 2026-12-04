import type { Metadata } from "next";
import { Suspense } from "react";

import { PressIndexSkeleton, PressIndexView } from "@/components/press";
import { PageHeader, TextLink } from "@/components/ui";
import { jsonLdString } from "@/lib/org-seo";
import { absoluteUrl, SITE_OG_IMAGE } from "@/lib/site";
import { pressIndexJsonLd } from "@/lib/structured-data";

// LK-189：新聞室——本站發布的新聞稿、Logo、標準簡介、媒體聯絡
const TITLE = "新聞室";
const DESCRIPTION = "非營利檔案 NPOFile 發布的新聞稿，以及給媒體的 Logo、標準簡介與聯絡方式；可用 RSS 訂閱。";

export const metadata: Metadata = {
  title: TITLE,
  description: DESCRIPTION,
  alternates: {
    canonical: "/press",
    types: { "application/rss+xml": [{ url: "/press/feed.xml", title: "非營利檔案 NPOFile 新聞室" }] },
  },
  openGraph: { type: "website", title: TITLE, description: DESCRIPTION, url: "/press", locale: "zh_TW", images: [SITE_OG_IMAGE] },
};

export default function PressPage() {
  return (
    <div className="space-y-10">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: jsonLdString(pressIndexJsonLd(absoluteUrl("/press"), { name: TITLE, description: DESCRIPTION })) }}
      />
      <PageHeader
        crumbs={[{ href: "/", label: "首頁" }, { label: TITLE }]}
        title={TITLE}
        description={
          <p>
            本站發布的新聞稿，與給媒體使用的 Logo、簡介。可用
            <TextLink href="/press/feed.xml" className="mx-1">
              RSS
            </TextLink>
            訂閱；引用資料的格式見
            <TextLink href="/cite" className="ml-1">
              引用與媒體
            </TextLink>
            。
          </p>
        }
      />
      <Suspense fallback={<PressIndexSkeleton />}>
        <PressIndexView />
      </Suspense>
    </div>
  );
}
