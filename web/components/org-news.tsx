import { formatRocDate } from "@/lib/format";
import type { NewsItem } from "@/lib/types";

import { TextLink } from "./ui";

// 先列 5 則，其餘收在「再看 N 則」裡（後端最多給 10 則、近 90 天）
const SHOWN = 5;

/** 發布時間 → 台灣當天的民國日期（後端給的是帶時區的時間） */
export function newsDate(iso: string): string {
  return formatRocDate(new Date(iso).toLocaleDateString("en-CA", { timeZone: "Asia/Taipei" }));
}

function NewsList({ items }: { items: NewsItem[] }) {
  return (
    <ul className="divide-y divide-ink-100">
      {items.map((n) => (
        <li key={n.url} className="py-2.5 first:pt-0 last:pb-0">
          <TextLink href={n.url} className="break-words">
            {n.title}
          </TextLink>
          <p className="mt-0.5 text-xs text-ink-600">
            <span className="font-num tabular-nums">{newsDate(n.published_at)}</span>
            <span aria-hidden className="mx-1.5 text-ink-300">·</span>
            {n.media}
          </p>
        </li>
      ))}
    </ul>
  );
}

/** 近期新聞（LK-55）：媒體 RSS 依組織名稱自動比對的報導，只連到原文 */
export function OrgNews({ news }: { news: NewsItem[] }) {
  const shown = news.slice(0, SHOWN);
  const more = news.slice(SHOWN);
  return (
    <section aria-labelledby="news-title" className="surface p-4 sm:p-5">
      <h2 id="news-title" className="font-display text-lg font-bold text-ink-900">
        近期新聞
      </h2>
      {news.length === 0 ? (
        <p className="mt-2 text-sm text-ink-600">近 90 天沒有找到相關新聞</p>
      ) : (
        <>
          <div className="mt-3">
            <NewsList items={shown} />
          </div>
          {more.length > 0 && (
            <details className="group mt-2.5 border-t border-ink-100 pt-2.5">
              <summary className="cursor-pointer list-none text-sm font-medium text-brand-800 hover:text-brand-950 group-open:mb-2.5">
                <span className="group-open:hidden">再看 {more.length} 則</span>
                <span className="hidden group-open:inline">收起</span>
              </summary>
              <NewsList items={more} />
            </details>
          )}
          <p className="mt-3 text-xs text-ink-500">
            依組織名稱自動比對，不代表本站立場；有誤可
            <TextLink href="#comments-title">留言回報</TextLink>。
          </p>
        </>
      )}
    </section>
  );
}
