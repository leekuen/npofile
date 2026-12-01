// 組織頁給搜尋引擎與 AI 讀的文字（LK-79）：一句話摘要、meta description、JSON-LD。
// 純函式，不碰 React，方便測試；數字口徑跟頁面上的摘要卡一樣（近 5 年公開募款、政府補助、直接顯示的裁罰筆數）。
import { formatMoney, formatRocDate } from "./format.ts";
import { penaltyCategoryText, penaltyLevelText, shownPenaltyCategories } from "./org-highlights.ts";
import type { OrgDetail } from "./types.ts";

type SeoOrg = Pick<
  OrgDetail,
  | "ubn"
  | "name"
  | "city"
  | "org_type"
  | "status"
  | "status_label"
  | "registered_address"
  | "website"
  | "mission"
  | "public_raised"
  | "grants"
  | "penalty_count_5y"
  | "penalty_major_count"
  | "penalties"
  | "updated_at"
>;

// 跟組織頁裁罰卡同一套寫法（LK-143）：寫出等級與類型。口徑同 LK-57：近 5 年的一般＋任何時期的重大，輕微不算；
// 有重大時不寫「近 5 年」（重大不限年份）
function penaltyText(org: SeoOrg): string {
  const count = org.penalty_count_5y;
  const major = org.penalty_major_count;
  if (count <= 0) return "近 5 年沒有重大或一般裁罰紀錄";
  const category = penaltyCategoryText(shownPenaltyCategories(org.penalties ?? []));
  const text = `${penaltyLevelText(count, major)}${category ? `（${category}）` : ""}`;
  return major > 0 ? `裁罰紀錄${text}` : `近 5 年裁罰紀錄${text}`;
}

/** 頁面上那一段「資料摘要」：一句話講完這個組織的募款、補助、裁罰，附資料日期與來源 */
export function orgSummarySentence(org: SeoOrg): string {
  const who = `${org.name}（統一編號 ${org.ubn}${org.city ? `，${org.city}` : ""}）`;
  const raised = org.public_raised.total;
  const grants = org.grants.reduce((sum, g) => sum + g.amount, 0);
  const parts = [
    raised > 0 ? `近 5 年公開募款 ${formatMoney(raised)}` : "近 5 年沒有公開募款紀錄",
    grants > 0 ? `政府補助 ${formatMoney(grants)}` : null,
    penaltyText(org),
  ].filter(Boolean);
  const inactive = org.status !== "active" && org.status_label ? `目前狀態為「${org.status_label}」；` : "";
  return `${who}：${inactive}${parts.join("，")}。資料截至民國 ${formatRocDate(org.updated_at)}，來源為衛福部公益勸募管理系統、財政部等政府公開資料。`;
}

/** <meta name="description">：搜尋結果與 AI 摘要會直接拿去用，控制在 160 字左右 */
export function orgMetaDescription(org: SeoOrg): string {
  // 理念句本身常以句號結尾，不要再補一個變成「。。」（LK-148）
  const summary = org.mission?.summary?.trim().replace(/[。．.！!？?；;，,\s]+$/u, "") ?? "";
  const mission = summary ? `${summary}。` : "";
  const text = `${mission}${orgSummarySentence(org)}`;
  return text.length > 160 ? `${text.slice(0, 159)}…` : text;
}

export function orgTitle(org: Pick<OrgDetail, "name" | "ubn">): string {
  return `${org.name}（${org.ubn}）募款、捐款與裁罰紀錄`;
}

/** schema.org NGO：讓搜尋引擎與 AI 認得「這一頁是在講哪個組織」，統編放 taxID */
export function orgJsonLd(org: SeoOrg, pageUrl: string): Record<string, unknown> {
  const ld: Record<string, unknown> = {
    "@context": "https://schema.org",
    "@type": "NGO",
    "@id": `${pageUrl}#org`,
    name: org.name,
    taxID: org.ubn,
    identifier: { "@type": "PropertyValue", propertyID: "統一編號", value: org.ubn },
    url: pageUrl,
    description: orgSummarySentence(org),
  };
  if (org.org_type) ld.additionalType = org.org_type;
  if (org.city || org.registered_address) {
    ld.address = {
      "@type": "PostalAddress",
      addressCountry: "TW",
      ...(org.city ? { addressRegion: org.city } : {}),
      ...(org.registered_address ? { streetAddress: org.registered_address } : {}),
    };
  }
  if (org.website) ld.sameAs = [org.website];
  return ld;
}

/** 放進 <script type="application/ld+json">：擋掉 </script> 這類字串提早結束標籤 */
export function jsonLdString(data: unknown): string {
  return JSON.stringify(data).replace(/</g, "\\u003c");
}
