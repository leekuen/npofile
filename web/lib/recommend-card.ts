// 組織社群推薦小卡（AGY-01）的共用規則與排版計算：純函式，不碰 React，前後端元件與產圖路由共用唯一出處。
import { nameEm } from "./og-card.ts";
import { shortName } from "./org-avatar.ts";

export type RecommendSloganKey = "donor" | "support" | "check";

export interface RecommendSlogan {
  key: RecommendSloganKey;
  /** 預覽視窗選項上的短標籤（ux-writing：簡潔好辨識） */
  label: string;
  /** 印在推薦小卡上方的完整第一人稱標語 */
  text: string;
}

/** 三句系統預設標語（AGY-01 拍板：不開放自由打字，明確區分為捐款人個人分享） */
export const RECOMMEND_SLOGANS: readonly RecommendSlogan[] = [
  {
    key: "donor",
    label: "這是我捐款的對象",
    text: "這是我捐款的對象，歡迎你一起來看看",
  },
  {
    key: "support",
    label: "我在支持的組織",
    text: "我在支持的公益組織，公開檔案分享給你",
  },
  {
    key: "check",
    label: "捐之前先看檔案",
    text: "捐之前，先看看它的公開檔案",
  },
];

export const DEFAULT_SLOGAN: RecommendSloganKey = "donor";

/** 不認得的參數一律退回預設標語，不回錯也不放行自訂文字 */
export function resolveSlogan(raw: string | null | undefined): RecommendSlogan {
  const key = (raw ?? "").trim();
  return RECOMMEND_SLOGANS.find((s) => s.key === key) ?? RECOMMEND_SLOGANS[0];
}

/** 出現條件（AGY-01 唯一出處，組織頁按鈕與產圖路由共用）：有公開資料且營運中 */
export function canRecommendOrg(org: { has_data: boolean; status: string }): boolean {
  return org.has_data && org.status === "active";
}

/** 4:5 小卡（1080×1350）白色檔案卡內的組織名稱可用寬度（1080 - 外留白 128 - 內留白 112 = 840） */
export const CARD_NAME_WIDTH = 840;
const CARD_NAME_MAX = 56;
const CARD_NAME_TWO_LINE_MAX = 48;
const CARD_NAME_THREE_LINE_MAX = 38;
const CARD_NAME_MIN = 30;

/** 4:5 小卡組織名稱字級：依字寬自動縮放，最多三行平衡顯示，長名稱（52 字）也不裁切 */
export function cardNameFontSize(name: string, width = CARD_NAME_WIDTH): number {
  const em = nameEm(name) * 1.06;
  if (em * CARD_NAME_MAX <= width) return CARD_NAME_MAX;
  const twoLines = Math.floor((width * 2) / em);
  if (twoLines >= 36) return Math.min(CARD_NAME_TWO_LINE_MAX, twoLines);
  const threeLines = Math.floor((width * 3) / em);
  return Math.max(CARD_NAME_MIN, Math.min(CARD_NAME_THREE_LINE_MAX, threeLines));
}

/** 組織一句話介紹整理：去頭尾空白，過長截斷並加全形刪節號；沒有資料回 null（省略該段、不留空白框） */
export function cardSummary(raw: string | null | undefined, maxChars = 48): string | null {
  const s = (raw ?? "").replace(/\s+/g, " ").trim();
  if (!s) return null;
  const chars = Array.from(s);
  if (chars.length <= maxChars) return s;
  return `${chars.slice(0, maxChars - 1).join("")}⋯`;
}

/** 底部中立免責小字（對齊 BRAND.md 與 LK-158） */
export function cardDisclaimer(penalized: boolean): string {
  const base = "捐款人個人分享・資料整理自公開資訊，層級不代表本站推薦或背書";
  return penalized ? `${base}・裁罰以原機關公告為準` : base;
}

/** 下載檔名：去檔名禁字，過長截短，避免作業系統拒存 */
export function recommendFilename(ubn: string, name: string): string {
  const clean = shortName(name)
    .replace(/[\\/:*?"<>|\s]+/g, "")
    .slice(0, 16);
  return `npofile-${clean || ubn}-推薦小卡.png`;
}
