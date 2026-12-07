import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { DocPage } from "@/components/doc-page";
import { GuideBody } from "@/components/guide-articles";
import { formatGuideDate, getGuide, GUIDES, guidePath } from "@/lib/guides";
import { jsonLdString } from "@/lib/org-seo";
import { absoluteUrl, SITE_OG_IMAGE } from "@/lib/site";
import { guideArticleJsonLd } from "@/lib/structured-data";

// LK-251：單篇捐款指南；內容都在程式碼裡，建置時全部產好，不在清單上的代稱 404

export function generateStaticParams() {
  return GUIDES.map((g) => ({ slug: g.slug }));
}

export async function generateMetadata({ params }: PageProps<"/guides/[slug]">): Promise<Metadata> {
  const { slug } = await params;
  const g = getGuide(slug);
  if (!g) return { title: "找不到這篇指南", robots: { index: false } };
  const canonical = guidePath(g.slug);
  return {
    title: g.title,
    description: g.description,
    alternates: { canonical },
    openGraph: {
      type: "article",
      title: g.title,
      description: g.description,
      url: canonical,
      locale: "zh_TW",
      publishedTime: g.published,
      modifiedTime: g.checked,
      images: [SITE_OG_IMAGE],
    },
    twitter: { card: "summary_large_image", title: g.title, description: g.description, images: [SITE_OG_IMAGE] },
  };
}

export default async function GuidePage({ params }: PageProps<"/guides/[slug]">) {
  const { slug } = await params;
  const g = getGuide(slug);
  if (!g) notFound();
  const path = guidePath(g.slug);
  const ld = guideArticleJsonLd(absoluteUrl(path), {
    title: g.title,
    description: g.description,
    path,
    published: g.published,
    checked: g.checked,
    faq: g.faq,
    citations: g.sources.map((s) => s.url),
  });
  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: jsonLdString(ld) }} />
      <DocPage eyebrow={g.eyebrow} title={g.title} lead={g.lead} updated={formatGuideDate(g.checked)} toc={g.toc}>
        <GuideBody guide={g} />
      </DocPage>
    </>
  );
}
