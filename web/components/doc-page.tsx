import type { ReactNode } from "react";

import { PageHero } from "@/components/page-hero";

/**
 * 長篇說明頁的版型（LK-157：隱私權政策、服務條款）：和 /about 同一套——色帶頁首、
 * 左邊本頁目錄（手機是一排膠囊）、右邊一節一節。/about 自己有一份同樣長相的，日後可改用這個。
 */
export function DocPage({
  eyebrow,
  title,
  lead,
  updated,
  toc,
  children,
}: {
  eyebrow: string;
  title: string;
  lead: ReactNode;
  /** 最後更新日期，例：2026 年 12 月 2 日 */
  updated: string;
  toc: readonly (readonly [string, string])[];
  children: ReactNode;
}) {
  return (
    <div className="space-y-8 md:space-y-12">
      <PageHero eyebrow={eyebrow} title={title} lead={lead} />
      <div className="grid grid-cols-[minmax(0,1fr)] gap-8 lg:grid-cols-[12rem_minmax(0,48rem)] lg:gap-14">
        <nav aria-label="本頁內容" className="lg:sticky lg:top-24 lg:self-start">
          <ul className="flex flex-wrap gap-2 lg:block lg:space-y-0.5 lg:border-l lg:border-ink-200">
            {toc.map(([id, label]) => (
              <li key={id}>
                <a
                  href={`#${id}`}
                  className="inline-flex min-h-11 items-center rounded-full border border-ink-300 bg-white px-4 text-sm font-medium text-ink-800 hover:border-brand-400 hover:text-brand-900 lg:-ml-px lg:flex lg:min-h-0 lg:rounded-none lg:border-0 lg:border-l-2 lg:border-transparent lg:bg-transparent lg:py-2 lg:pl-4 lg:hover:border-brand-500"
                >
                  {label}
                </a>
              </li>
            ))}
          </ul>
        </nav>
        <article className="space-y-12 md:space-y-14">
          <p className="text-sm text-ink-600">最後更新：{updated}</p>
          {children}
        </article>
      </div>
    </div>
  );
}

export function DocSection({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="scroll-mt-24 space-y-3">
      <h2 id={id} className="scroll-mt-32 font-display text-2xl leading-tight font-extrabold text-ink-900 md:text-[1.75rem]">
        {title}
      </h2>
      <div className="space-y-3 text-sm leading-relaxed text-ink-800 sm:text-base">{children}</div>
    </section>
  );
}

/** 一類資料一列：收什麼、做什麼用、放多久（手機一列疊成一張，不用左右滑） */
export function DataRow({ name, what, why, keep }: { name: string; what: ReactNode; why: ReactNode; keep: ReactNode }) {
  return (
    <li className="px-4 py-4 sm:px-5">
      <p className="font-semibold text-ink-900">{name}</p>
      <dl className="mt-2 grid gap-x-4 gap-y-1.5 text-sm sm:grid-cols-[5rem_minmax(0,1fr)]">
        <dt className="text-ink-600">收什麼</dt>
        <dd className="text-ink-800">{what}</dd>
        <dt className="text-ink-600">做什麼用</dt>
        <dd className="text-ink-800">{why}</dd>
        <dt className="text-ink-600">放多久</dt>
        <dd className="text-ink-800">{keep}</dd>
      </dl>
    </li>
  );
}
