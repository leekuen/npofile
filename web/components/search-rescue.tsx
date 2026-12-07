import Link from "next/link";

import type { OrgSuggestion, TaxonomyNode } from "@/lib/types";

import { StatusBadge, TextLink } from "./ui";

/** 查資料庫零結果時的救援（LK-204）：取代原本只有一句話的空狀態。
 * 由上到下：找不到＋下一步一句（統編沒打滿 8 碼時提醒碼數；打滿 8 碼查無時說不在財政部名單，LK-247）→「你可能在找」最多 5 筆 → 依領域瀏覽 → 回報入口。
 * 領域連到領域頁（不帶關鍵字）：查資料庫上方的領域列會保留關鍵字，點了照樣零結果。 */
export function SearchRescue({
  q,
  hasFilters,
  suggestions,
  fields,
}: {
  q: string;
  hasFilters: boolean;
  suggestions: OrgSuggestion[];
  fields: TaxonomyNode[];
}) {
  const digits = q.replace(/[\s\-－]/g, "");
  const shortUbn = /^\d+$/.test(digits) && digits.length < 8 ? digits.length : 0;
  // LK-247：完整 8 碼統編查無。財政部名冊整份匯入（crawler fia.py 不過濾），站上查無＝不在名冊；
  // 有篩選條件時查無可能是被條件濾掉，不下這個結論
  const unknownUbn = !hasFilters && /^\d{8}$/.test(digits);
  return (
    // data-search-rescue：「你可能在找」不是搜尋結果，流量統計的「搜尋結果點擊第幾筆」不算它（LK-207）
    <div data-search-rescue className="rounded-2xl border border-dashed border-ink-300 bg-white/60 px-4 py-8 sm:px-6">
      <div className="text-center">
        <p className="font-medium text-ink-800">找不到符合條件的組織</p>
        <p className="mt-1 text-sm text-ink-600">
          {shortUbn
            ? `統一編號是 8 碼數字，你打了 ${shortUbn} 碼。`
            : unknownUbn
              ? "這個統編不在財政部非營利名單裡，可能是公司或政府機關。"
              : hasFilters
              ? "換個關鍵字，或移除上面的條件再試一次。"
              : "換個關鍵字再試一次，例如只打名稱裡最特別的幾個字。"}
        </p>
      </div>

      <div className="mx-auto mt-6 max-w-xl space-y-6">
        {suggestions.length > 0 && (
          <section aria-labelledby="rescue-suggest">
            <h3 id="rescue-suggest" className="text-sm font-medium text-ink-700">
              你可能在找
            </h3>
            {/* data-rescue-suggest：點了記成「點了你可能在找」（LK-252，lib/action-tracking.ts） */}
            <ul data-rescue-suggest className="mt-2 divide-y divide-dashed divide-ink-300 rounded-xl border border-ink-200 bg-white">
              {suggestions.map((o) => (
                <li key={o.ubn}>
                  <Link
                    href={`/orgs/${o.ubn}`}
                    className="group block px-4 py-3 transition-colors hover:bg-brand-50/40"
                  >
                    <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                      <span className="font-display leading-snug font-bold text-brand-900 underline-offset-2 group-hover:underline">
                        {o.name}
                      </span>
                      {o.status !== "active" && <StatusBadge status={o.status} label={o.status_label} />}
                    </span>
                    <span className="mt-0.5 block text-sm text-ink-600 tabular-nums">
                      {[o.city, `統編 ${o.ubn}`].filter(Boolean).join("｜")}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        )}

        {fields.length > 0 && (
          <section aria-labelledby="rescue-fields">
            <h3 id="rescue-fields" className="text-sm font-medium text-ink-700">
              依領域瀏覽
            </h3>
            <ul className="mt-2 flex flex-wrap gap-2">
              {fields.map((f) => (
                <li key={f.code}>
                  <Link
                    href={`/categories/${f.code}`}
                    className="inline-flex items-center rounded-full border border-brand-200 bg-brand-50 px-3 py-1 text-sm text-brand-900 hover:border-brand-400 max-md:min-h-11 max-md:py-2"
                  >
                    {f.label}
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        )}

        {/* LK-245、LK-247：零結果常是搜了社企、品牌、政府機關；放在申請收錄前，免得以為漏收而來申請。
            類別用字同 lib/org-apply.ts 的 NOT_INCLUDED（公司行號、政府機關、公立學校） */}
        <p className="text-sm text-ink-600">
          本站只收非營利組織，例如財團法人、社團法人、人民團體。公司行號（含以公司登記的社會企業）、商品品牌、政府機關與公立學校不在收錄範圍。
        </p>
        {/* LK-220：想被收錄的組織走申請；資料有錯的回報照舊留在下一行 */}
        <p className="text-sm text-ink-600">
          是你的組織？
          <TextLink href="/orgs/apply" className="ml-1 max-md:inline-flex max-md:min-h-11 max-md:items-center">
            申請收錄
          </TextLink>
        </p>
        <p className="text-sm text-ink-600">
          確定有這個組織、站上卻查不到？
          <TextLink href="/about#report" className="ml-1">
            告訴我們
          </TextLink>
        </p>
      </div>
    </div>
  );
}
