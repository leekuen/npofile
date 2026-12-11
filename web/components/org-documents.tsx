import { documentRows } from "@/lib/org-documents";
import type { OrgDocument } from "@/lib/types";

import { TextLink } from "./ui";

/** 一個年度的報告列（「財務與年報」「做了什麼」共用）：一般報告一筆一行；
 *  同一系列的每月報告（LK-287，例：一起夢想）收合成一行，點開才列出各月份。 */
export function DocumentItems({ docs }: { docs: OrgDocument[] }) {
  return (
    <>
      {documentRows(docs).map((row) =>
        row.type === "doc" ? (
          <li key={row.doc.id} className="flex flex-wrap items-baseline gap-x-2 break-words">
            <Kind label={row.doc.kind_label} />
            <TextLink href={row.doc.url}>{row.doc.title}</TextLink>
          </li>
        ) : (
          <li key={row.key} className="flex flex-wrap items-baseline gap-x-2 break-words">
            <Kind label={row.kind_label} />
            <details className="group/series min-w-0 flex-1">
              <summary className="cursor-pointer list-none text-brand-800 hover:text-brand-950 [&::-webkit-details-marker]:hidden">
                每月報告：{row.series}（{row.docs.length} 份）
                <span aria-hidden className="ml-1 inline-block text-xs transition-transform group-open/series:rotate-180">▾</span>
              </summary>
              <ul className="mt-1 flex flex-wrap gap-x-3 gap-y-1">
                {row.docs.map((d) => (
                  <li key={d.id}>
                    <TextLink href={d.url}>
                      {d.month ? (
                        <>
                          <span aria-hidden>{d.month} 月</span>
                          <span className="sr-only">{d.title}</span>
                        </>
                      ) : (
                        d.title
                      )}
                    </TextLink>
                  </li>
                ))}
              </ul>
            </details>
          </li>
        ),
      )}
    </>
  );
}

function Kind({ label }: { label: string }) {
  return <span className="rounded bg-ink-100 px-1.5 text-xs text-ink-700">{label}</span>;
}
