import type { Metadata } from "next";
import Link from "next/link";

import { GuideCheckNow } from "@/components/guide-articles";
import { PageHero } from "@/components/page-hero";
import { GUIDES, GUIDES_DESCRIPTION, GUIDES_TITLE, guidePath } from "@/lib/guides";
import { jsonLdString } from "@/lib/org-seo";
import { absoluteUrl, SITE_OG_IMAGE } from "@/lib/site";
import { guidesIndexJsonLd } from "@/lib/structured-data";

// LK-251：捐款指南列表
export const metadata: Metadata = {
  title: GUIDES_TITLE,
  description: GUIDES_DESCRIPTION,
  alternates: { canonical: "/guides" },
  openGraph: { type: "website", title: GUIDES_TITLE, description: GUIDES_DESCRIPTION, url: "/guides", locale: "zh_TW", images: [SITE_OG_IMAGE] },
  twitter: { card: "summary_large_image", title: GUIDES_TITLE, description: GUIDES_DESCRIPTION, images: [SITE_OG_IMAGE] },
};

export default function GuidesPage() {
  const ld = guidesIndexJsonLd(absoluteUrl("/guides"), {
    name: GUIDES_TITLE,
    description: GUIDES_DESCRIPTION,
    guides: GUIDES.map((g) => ({ title: g.title, path: guidePath(g.slug) })),
  });
  return (
    <div className="space-y-8 md:space-y-12">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: jsonLdString(ld) }} />
      <PageHero eyebrow="捐款前" title={GUIDES_TITLE} lead="捐款前怎麼查一個組織、怎麼看財報、怎麼抵稅。每篇都附法規出處，照著查就能自己判斷。" />
      <ol className="grid max-w-5xl gap-4 md:grid-cols-2">
        {GUIDES.map((g) => (
          <li key={g.slug}>
            <Link
              href={guidePath(g.slug)}
              className="surface group flex h-full flex-col gap-2 px-5 py-5 transition-colors hover:border-brand-400"
            >
              <h2 className="font-display text-lg leading-snug font-extrabold text-ink-900 group-hover:text-brand-900">{g.title}</h2>
              <p className="text-sm leading-relaxed text-ink-700">{g.description}</p>
            </Link>
          </li>
        ))}
      </ol>
      <div className="max-w-3xl">
        <GuideCheckNow id="guides-q" />
      </div>
    </div>
  );
}
