// 捐款企業頁、分類頁的瀏覽器標題與 meta description（LK-138）。
// 純函式，不碰 React，方便測試；數字口徑跟頁面上的摘要卡一樣。
import { formatMoney, formatNumber } from "./format.ts";
import type { CategoryOverview, DonorDetail } from "./types.ts";

const SOURCE_NOTE = "資料來自衛福部公益勸募管理系統等政府公開資料。";

function clip(text: string): string {
  return text.length > 160 ? `${text.slice(0, 159)}…` : text;
}

export function donorTitle(donor: Pick<DonorDetail, "name">): string {
  return `${donor.name}的公開捐款紀錄`;
}

export function donorMetaDescription(
  donor: Pick<DonorDetail, "name" | "ubn" | "kind_label" | "total" | "org_count" | "donation_count"> & Partial<Pick<DonorDetail, "policy">>,
): string {
  const who = `${donor.name}（${donor.kind_label}${donor.ubn ? `，統一編號 ${donor.ubn}` : ""}）`;
  // 政策性捐助（LK-144）不算在 total 裡：只有政策性捐助的另外寫，不寫成「沒有捐款紀錄」
  const what =
    donor.donation_count > 0
      ? `近 5 年公開捐款 ${formatMoney(donor.total)}，捐給 ${formatNumber(donor.org_count)} 個組織，共 ${formatNumber(donor.donation_count)} 筆`
      : donor.policy
        ? `近 5 年只有政策性捐助（信用保證基金等）${formatMoney(donor.policy.total)}，共 ${formatNumber(donor.policy.count)} 筆`
        : "近 5 年沒有公開捐款紀錄";
  return clip(`${who}${what}。${SOURCE_NOTE}`);
}

export function categoryTitle(c: Pick<CategoryOverview, "label" | "dimension">): string {
  return c.dimension === "target" ? `服務${c.label}的非營利組織` : `${c.label}領域的非營利組織`;
}

export function categoryMetaDescription(
  c: Pick<CategoryOverview, "label" | "dimension" | "org_count" | "raised_5y" | "penalized_5y" | "since_roc_year">,
): string {
  const parts = [
    `共 ${formatNumber(c.org_count)} 個組織`,
    `近 5 年（民國 ${c.since_roc_year} 年起）公開募款 ${formatMoney(c.raised_5y)}`,
    c.penalized_5y > 0 ? `${formatNumber(c.penalized_5y)} 個組織受過裁罰` : "沒有組織受過行政裁罰",
  ];
  return clip(`${categoryTitle(c)}：${parts.join("，")}。${SOURCE_NOTE}`);
}

/**
 * 站內搜尋結果不收錄（LK-209）：網址帶非空的搜尋字 q → noindex, follow（連結照樣讓爬蟲走），
 * 而且不放 canonical（Google 建議 noindex 的頁不要同時用 canonical 指向別頁）。沒帶 q 回 null：照原本的 canonical。
 */
export function searchResultRobots(q: string | string[] | undefined): { index: false; follow: true } | null {
  const v = Array.isArray(q) ? q.join("") : (q ?? "");
  return v.trim() ? { index: false, follow: true } : null;
}
