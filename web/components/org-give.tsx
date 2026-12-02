import Link from "next/link";

import { formatNumber, formatRocDate } from "@/lib/format";
import { giveBlock, taipeiTodayIso } from "@/lib/give";
import type { OrgDetail } from "@/lib/types";

import { TextLink } from "./ui";

const SHOWN = 3;

/** 組織頁首屏「現在合法募款中」＋去官網捐款（LK-186）：
 * 有期間內的勸募許可才寫「合法募款中」；有官網才放按鈕；兩者都沒有整塊不出現。 */
export function OrgGive({ org }: { org: OrgDetail }) {
  const block = giveBlock(org, taipeiTodayIso());
  if (!block) return null;
  const { permits, website } = block;
  const more = permits.length - SHOWN;
  return (
    <section
      aria-label={permits.length ? "現在合法募款中" : "捐款"}
      className="rounded-2xl bg-white p-4 ring-1 ring-brand-200 sm:p-5"
    >
      {permits.length > 0 && (
        <>
          <h2 className="flex items-center gap-1.5 font-semibold text-emerald-900">
            <span aria-hidden className="grid size-5 place-items-center rounded-full bg-emerald-600 text-xs text-white">
              ✓
            </span>
            現在合法募款中
          </h2>
          <ul className="mt-2 space-y-2.5">
            {permits.slice(0, SHOWN).map((p) => (
              <li key={p.id} className="text-sm">
                <p className="font-medium break-words text-ink-900">{p.name}</p>
                <p className="mt-0.5 text-ink-700">
                  {p.authority || "衛生福利部"}核准
                  {p.permit_no && (
                    <>
                      <span aria-hidden className="mx-1 text-ink-400">
                        ·
                      </span>
                      {p.source_url ? (
                        <TextLink href={p.source_url} className="break-words">
                          {p.permit_no}
                        </TextLink>
                      ) : (
                        <span className="break-words">{p.permit_no}</span>
                      )}
                    </>
                  )}
                </p>
                <p className="text-ink-600 tabular-nums">
                  期間 {formatRocDate(p.start_date)}～{formatRocDate(p.end_date)}
                </p>
              </li>
            ))}
          </ul>
          {more > 0 && (
            <p className="mt-2 text-sm">
              <Link
                href={`/orgs/${org.ubn}?tab=projects`}
                className="inline-flex min-h-11 items-center text-brand-800 underline underline-offset-2 hover:text-brand-950 md:min-h-0"
              >
                另 {formatNumber(more)} 案，看全部捐款專案
              </Link>
            </p>
          )}
        </>
      )}
      {website && (
        <div className={permits.length ? "mt-3 border-t border-ink-100 pt-3" : ""}>
          <a
            href={website}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex min-h-11 items-center justify-center rounded-xl bg-brand-700 px-4 font-semibold text-white hover:bg-brand-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-700 max-sm:w-full"
          >
            去官網捐款<span aria-hidden>&nbsp;↗</span>
            <span className="sr-only">（另開新分頁）</span>
          </a>
          <p className="mt-2 text-xs text-pretty text-ink-600">
            捐款前確認收據抬頭是「{org.name}」、統編 {org.ubn}。
          </p>
        </div>
      )}
    </section>
  );
}
