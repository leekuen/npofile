import Link from "next/link";

import { formatNumber } from "@/lib/format";
import type { CategoryTag, OrgCategories, Taxonomy } from "@/lib/types";

/** 依名稱推測的分類（含服務對象）共用同一句，各處重複使用、改字只改這裡（LK-198） */
export const INFERRED_CATEGORY_NOTE = "依名稱推測，可能有誤";

/** 推測的分類用虛線框＋「推測」字樣，跟官方分得出來（不只靠顏色）。 */
export function CategoryChip({ tag, link = true, className = "" }: { tag: CategoryTag; link?: boolean; className?: string }) {
  const inferred = tag.source === "inferred";
  const cls = `${className} inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs ${
    inferred ? "border border-dashed border-ink-400 text-ink-700" : "border border-brand-600/40 bg-brand-50 text-brand-900"
  }`;
  const body = (
    <>
      {tag.label}
      {/* LK-101：手機上「推測」不低於 12px（本專案 text-xs=13px），md 以上還原 10px */}
      {inferred && <span className="text-xs md:text-[10px] text-ink-500">推測</span>}
    </>
  );
  if (!link) {
    return <span className={cls}>{body}</span>;
  }
  return (
    <Link
      href={`/categories/${tag.code}`}
      // LK-101：手機上每顆標籤至少 44px 高的點擊區（md 以上還原原本高度，外觀不變）
      className={`${cls} min-h-[44px] md:min-h-0 hover:underline`}
      title={inferred ? INFERRED_CATEGORY_NOTE : "官方勸募用途"}
    >
      {body}
    </Link>
  );
}

export function OrgCategoryTags({ categories }: { categories: OrgCategories }) {
  if (!categories.fields.length && !categories.targets.length) return null;
  // 手機（<768px，LK-265）只露第一顆（主要領域；沒有領域時是第一個服務對象），其餘收進「＋N」，點了全部展開；
  // 電腦版照舊全列。純 CSS：group/cat 只掛在這一層，打開旁邊的「基本資料 ▾」不會連帶展開
  const total = categories.fields.reduce((n, f) => n + 1 + f.subs.length, 0) + categories.targets.length;
  const more = total - 1;
  const rest = "max-md:hidden max-md:group-has-[details[open]]/cat:inline-flex";
  const primaryIsField = categories.fields.length > 0;
  return (
    <div className="group/cat flex flex-wrap items-center gap-1.5" aria-label="分類">
      {categories.fields.map((f, i) => (
        <span key={f.code} className={`inline-flex flex-wrap items-center gap-1 ${i > 0 ? rest : ""}`}>
          <CategoryChip tag={f} />
          {f.subs.map((s) => (
            <CategoryChip key={s.code} tag={s} className={rest} />
          ))}
        </span>
      ))}
      {categories.targets.length > 0 && (
        <span className={`mx-1 text-xs text-ink-500 ${rest}`}>服務對象</span>
      )}
      {categories.targets.map((t, i) => (
        <CategoryChip key={t.code} tag={t} className={primaryIsField || i > 0 ? rest : ""} />
      ))}
      {more > 0 && (
        <details className="md:hidden open:hidden">
          <summary className="inline-flex min-h-[44px] cursor-pointer list-none items-center [&::-webkit-details-marker]:hidden">
            <span className="rounded-full bg-white px-2.5 py-0.5 text-xs font-semibold text-brand-800 ring-1 ring-brand-300 ring-inset">
              ＋{more}
              <span className="sr-only"> 個分類，點了全部顯示</span>
            </span>
          </summary>
        </details>
      )}
    </div>
  );
}

/** 首頁：依大類瀏覽（膠囊），選了大類才展開小類（底線文字，跟大類是不同家族的元件）。 */
export function CategoryBrowser({
  taxonomy,
  field,
  sub,
  hrefFor,
}: {
  taxonomy: Taxonomy;
  field: string;
  sub: string;
  hrefFor: (patch: { field?: string; sub?: string }) => string;
}) {
  const selected = taxonomy.fields.find((f) => f.code === field);
  return (
    <nav aria-label="依領域瀏覽" className="space-y-2">
      {/* 手機一排橫滑，不要把列表推到很下面；寬螢幕自動換行 */}
      <ul className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1 sm:mx-0 sm:flex-wrap sm:overflow-visible sm:px-0 sm:pb-0">
        {taxonomy.fields.map((f) => {
          const active = f.code === field;
          const muted = f.code === "other";
          return (
            <li key={f.code} className="shrink-0">
              <Link
                href={hrefFor(active ? { field: "", sub: "" } : { field: f.code, sub: "" })}
                aria-current={active ? "true" : undefined}
                className={`inline-flex min-h-[44px] items-center gap-1.5 rounded-full border px-3 py-1.5 text-sm md:min-h-0 ${
                  active
                    ? "border-brand-700 bg-brand-700 text-white"
                    : muted
                      ? "border-ink-200 bg-ink-50 text-ink-600 hover:bg-ink-100"
                      : "border-ink-300 bg-white text-ink-800 hover:border-brand-600"
                }`}
              >
                {f.label}
                <span className={`tabular-nums text-xs ${active ? "text-brand-100" : "text-ink-500"}`}>
                  {formatNumber(f.count)}
                </span>
              </Link>
            </li>
          );
        })}
      </ul>
      {selected && selected.subs.length > 0 && (
        <ul className="flex flex-wrap gap-x-4 gap-y-1 border-l-2 border-brand-700 pl-3 text-sm">
          {selected.subs.map((s) => {
            const active = s.code === sub;
            return (
              <li key={s.code}>
                <Link
                  href={hrefFor({ field: selected.code, sub: active ? "" : s.code })}
                  aria-current={active ? "true" : undefined}
                  className={active ? "font-semibold text-brand-900 underline underline-offset-4" : "text-ink-700 hover:text-brand-900 hover:underline"}
                >
                  {s.label} <span className="tabular-nums text-xs text-ink-500">{formatNumber(s.count)}</span>
                </Link>
              </li>
            );
          })}
          <li>
            <Link href={`/categories/${sub || selected.code}`} className="text-brand-800 underline underline-offset-2">
              看「{selected.subs.find((s) => s.code === sub)?.label ?? selected.label}」領域總覽 ›
            </Link>
          </li>
        </ul>
      )}
    </nav>
  );
}
