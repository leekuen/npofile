// 組織頁給搜尋引擎與 AI 讀的文字（LK-79）：一句話摘要、meta description、JSON-LD。
// 純函式，不碰 React，方便測試；數字口徑跟頁面上的摘要卡一樣（近 5 年公開募款、政府補助、直接顯示的裁罰筆數）。
import { formatMoney, formatRocDate } from "./format.ts";
import { penaltyCategoryText, penaltyLevelText, penaltyNote, shownPenaltyCategories } from "./org-highlights.ts";
import { noPenaltyText } from "./sources.ts";
import type { OrgDetail, Penalty } from "./types.ts";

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
  | "has_data"
> & {
  /** 常用簡稱（LK-302），舊資料或測試沒給就當沒有 */
  aliases?: string[];
};

/** 第一個簡稱（LK-302）：標題與問句用，讓用簡稱問的人對得上這頁 */
function primaryAlias(org: { aliases?: string[] }): string {
  return org.aliases?.[0] ?? "";
}

/** 「（又稱家扶、家扶基金會）」：最多 3 個，沒有就空字串 */
function akaText(org: { aliases?: string[] }): string {
  const names = (org.aliases ?? []).slice(0, 3);
  return names.length ? `（又稱${names.join("、")}）` : "";
}

const RECENT_PENALTIES = 2;

/** 問答「有被裁罰過嗎」的答案補上最近幾筆的日期、機關、事由（LK-302）：AI 單獨引用這段也答得出具體內容。
 * 只列頁面直接顯示的（任何時期的重大＋近 5 年的一般），新到舊；沒有日期或機關的紀錄（資料不完整）不列，全都不完整就回空字串 */
function recentPenaltiesText(penalties: Penalty[]): string {
  const shown = penalties.filter((p) => p.shown);
  const listed = shown
    .filter((p) => p.decided_on && p.authority)
    .sort((a, b) => (b.decided_on as string).localeCompare(a.decided_on as string))
    .slice(0, RECENT_PENALTIES);
  if (!listed.length) return "";
  const items = listed.map((p) => {
    const note = penaltyNote(p);
    return `民國 ${formatRocDate(p.decided_on)} ${p.authority}${note ? `（${note}）` : ""}`;
  });
  const rest = shown.length - listed.length;
  return `最近${listed.length > 1 ? ` ${listed.length} 筆` : "一筆"}：${items.join("；")}。${rest > 0 ? `其餘 ${rest} 筆與` : ""}處分內容列在本頁「受裁罰紀錄」。`;
}

// 跟組織頁裁罰卡同一套寫法（LK-143）：寫出等級與類型。口徑同 LK-57：近 5 年的一般＋任何時期的重大，輕微不算；
// 有重大時不寫「近 5 年」（重大不限年份）
function penaltyText(org: SeoOrg): string {
  const count = org.penalty_count_5y;
  const major = org.penalty_major_count;
  if (count <= 0) return noPenaltyText(org.has_data); // LK-183：查不到不寫成斷言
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

export type FaqItem = { q: string; a: string };
type FaqOrg = SeoOrg & Pick<OrgDetail, "levels" | "since_roc_year">;

/** 組織頁「常見問答」（LK-162）：畫面上的問答與 FAQPage JSON-LD 用同一份。
 * 口徑同 orgSummarySentence：近 5 年公開募款、政府補助、裁罰（LK-57／LK-143）；每題答案自己讀得懂，AI 會單獨引用 */
export function orgFaq(org: FaqOrg): FaqItem[] {
  const n = org.name;
  // 問句帶第一個簡稱（LK-302）：「財團法人台灣兒童暨家庭扶助基金會（家扶）有被裁罰過嗎？」
  const alias = primaryAlias(org);
  const qn = alias ? `${n}（${alias}）` : n;
  const raised = org.public_raised.total;
  const grants = org.grants.reduce((sum, g) => sum + g.amount, 0);
  const since = `近 5 年（民國 ${org.since_roc_year} 年起）`;
  const grantText = grants > 0 ? `；同期政府補助 ${formatMoney(grants)}` : "";
  const penalty = penaltyText(org);
  const lv = org.levels;
  const met = lv.layers.filter((l) => l.met).length;

  const idParts = [org.org_type ? `屬於${org.org_type}` : "", org.city ? `位在${org.city}` : ""].filter(Boolean);
  const inactive = org.status !== "active" && org.status_label ? `，目前狀態為「${org.status_label}」` : "";

  return [
    {
      q: `${qn}有被裁罰過嗎？`,
      a:
        org.penalty_count_5y > 0
          ? `有，${penalty}。${recentPenaltiesText(org.penalties ?? []) || "處分日期、機關與事由列在本頁「受裁罰紀錄」。"}`
          : `${n}：${penalty}${org.has_data ? "（輕微的行政手續類不列）" : ""}。刑事案件、法院判決與本站沒有收錄的機關公告不在內，查了哪些來源見本站「資料從哪來」。`,
    },
    {
      q: `${qn}近 5 年募了多少錢？`,
      a:
        (raised > 0 ? `${since}公開募款實募 ${formatMoney(raised)}${grantText}。` : `${since}沒有公開募款紀錄${grantText}。`) +
        "這裡只算衛福部與臺北市社會局許可的公益勸募、群眾集資等公開募款紀錄；定期定額、會員、企業等不必申請勸募許可的捐款不在內，實際捐款可能更多，可參考財報的捐款收入。",
    },
    {
      q: `${n}的揭露層級是幾級？`,
      a: !lv.active
        ? `${n}目前狀態為「${org.status_label}」，不分揭露層級。`
        : lv.level > 0
          ? `${n}的揭露層級是${lv.medal}級（${lv.name}），${lv.layers.length} 層已達 ${met} 層。層級只代表公開了多少資料，不代表本站背書或評價。`
          : `${n}的揭露層級目前是資料不足（還沒到銅級）。層級只代表公開了多少資料，不代表本站背書或評價。`,
    },
    {
      q: `${n}的統一編號是多少？`,
      a: `${n}${akaText(org)}的統一編號是 ${org.ubn}${idParts.length ? `，${idParts.join("、")}` : ""}${inactive}。`,
    },
  ];
}

/** <meta name="description">：搜尋結果與 AI 摘要會直接拿去用，控制在 160 字左右 */
export function orgMetaDescription(org: SeoOrg): string {
  // 理念句本身常以句號結尾，不要再補一個變成「。。」（LK-148）
  const summary = org.mission?.summary?.trim().replace(/[。．.！!？?；;，,\s]+$/u, "") ?? "";
  const mission = summary ? `${summary}。` : "";
  // 有簡稱時放最前面（LK-302）：「家扶、家扶基金會：」，最多 2 個、不重複全名（摘要句裡已有），省字數給後面的數字
  const aliases = (org.aliases ?? []).slice(0, 2);
  const text = `${aliases.length ? `${aliases.join("、")}：` : ""}${mission}${orgSummarySentence(org)}`;
  return text.length > 160 ? `${text.slice(0, 159)}…` : text;
}

/** 引用本頁的建議寫法（LK-164）：組織頁「複製引用」按鈕與 Markdown 版共用同一句 */
export function orgCitation(org: Pick<OrgDetail, "name" | "updated_at">, pageUrl: string): string {
  return `${org.name}，非營利檔案 NPOFile，資料截至民國 ${formatRocDate(org.updated_at)}，${pageUrl}`;
}

export function orgTitle(org: Pick<OrgDetail, "name" | "ubn"> & { aliases?: string[] }): string {
  const alias = primaryAlias(org);
  return `${org.name}（${alias ? `${alias}，` : ""}${org.ubn}）募款、捐款與裁罰紀錄`;
}

/** schema.org NGO：讓搜尋引擎與 AI 認得「這一頁是在講哪個組織」，統編放 taxID */
export function orgJsonLd(org: SeoOrg & Pick<OrgDetail, "wikidata_qid">, pageUrl: string): Record<string, unknown> {
  const ld: Record<string, unknown> = {
    "@context": "https://schema.org",
    "@type": "NGO",
    "@id": `${pageUrl}#org`,
    name: org.name,
    // LK-302：常用簡稱，讓搜尋引擎與 AI 知道「家扶」就是這個組織
    ...(org.aliases?.length ? { alternateName: org.aliases } : {}),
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
  // LK-238：Wikidata 項目（統編相同或人工確認過的才有），讓搜尋引擎與 AI 把本頁連到同一個實體
  const sameAs = [org.website, org.wikidata_qid ? `https://www.wikidata.org/wiki/${org.wikidata_qid}` : ""].filter(Boolean);
  if (sameAs.length) ld.sameAs = sameAs;
  return ld;
}

/** 放進 <script type="application/ld+json">：擋掉 </script> 這類字串提早結束標籤 */
export function jsonLdString(data: unknown): string {
  return JSON.stringify(data).replace(/</g, "\\u003c");
}
