import Link from "next/link";

import { getGuide, GUIDES_TITLE, guidePath } from "@/lib/guides";
import { reportPath, reportTitle } from "@/lib/report";

import { Phrase } from "./phrase";
import { SectionHeading } from "./ui";

/** 頁尾的延伸閱讀（LK-318）：看完這一頁接得到捐款指南。只列文章名稱；那一頁的內容裡已經連過的文章不要再放進來。
 * `reportYear`（LK-320，捐款企業頁用）：第一格放那一年的年度報告，段落標題跟著改 */
export function NextReads({ slugs, reportYear }: { slugs: string[]; reportYear?: number | null }) {
  const items = slugs
    .map((slug) => getGuide(slug))
    .filter((g) => g !== undefined)
    .map((g) => ({ href: guidePath(g.slug), title: g.title }));
  if (reportYear) items.unshift({ href: reportPath(reportYear), title: reportTitle(reportYear) });
  if (items.length === 0) return null;
  return (
    <section aria-labelledby="next-reads" className="space-y-3">
      <SectionHeading id="next-reads">{reportYear ? `年度報告與${GUIDES_TITLE}` : GUIDES_TITLE}</SectionHeading>
      <ul className="max-md:border-t max-md:border-ink-200 md:grid md:grid-cols-3 md:gap-4">
        {items.map((item) => (
          <li key={item.href} className="max-md:border-b max-md:border-ink-200">
            <Link
              href={item.href}
              className="group flex h-full items-center justify-between gap-3 text-ink-900 max-md:min-h-11 max-md:py-3.5 md:surface md:p-5 md:transition-colors md:hover:bg-brand-50/40"
            >
              <span className="font-medium break-keep break-words underline-offset-2 group-hover:text-brand-800 group-hover:underline">
                <Phrase text={item.title} />
              </span>
              <span aria-hidden className="shrink-0 text-brand-700">
                →
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
