// 組織分享預覽圖（LK-95）的排版計算：純函式，不碰 React，方便測試。
import { formatCompact } from "./format.ts";

/** 圖上名稱可用的寬度（1200 寬扣左右留白 72） */
export const OG_NAME_WIDTH = 1056;
const NAME_MAX = 76;
const NAME_MIN = 36;
// 換成兩行時的上限：再大，兩行名稱會擠到下面的數字
const NAME_TWO_LINE_MAX = 58;

/** 名稱的視覺寬度（以 em 計）：中文、全形字一個字 1em，半形英數約 0.56em */
export function nameEm(name: string): number {
  let em = 0;
  for (const ch of name) em += ch.charCodeAt(0) < 0x2e80 ? 0.56 : 1;
  return em;
}

/** 名稱字級：一行放得下用最大字；放不下就縮到兩行剛好放得下（最小 36px，prod 最長 52 字約 40px） */
export function nameFontSize(name: string, width = OG_NAME_WIDTH): number {
  const em = nameEm(name) * 1.04; // 標點與字距的餘裕，避免剛好卡在邊界被擠出第三行
  if (em * NAME_MAX <= width) return NAME_MAX;
  const twoLines = Math.floor((width * 2) / em);
  return Math.max(NAME_MIN, Math.min(NAME_TWO_LINE_MAX, twoLines));
}

/** 近 5 年公開募款的短寫法（沿用站上的「億」「萬」）：3,691 萬元、1.2 億元；0 或負數回 null（整行不顯示） */
export function raisedText(value: number): string | null {
  if (!(value > 0)) return null;
  // 「億」「萬」後面直接接「元」；不到一萬的是純數字，跟站上一樣空一格再寫「元」
  return value >= 1e4 ? `${formatCompact(value)}元` : `${formatCompact(value)} 元`;
}

/** 揭露層級的顏色：同 components/ui.tsx 的 MEDAL_STYLES（Tailwind 色票換成 hex，產圖引擎不吃 class） */
export const OG_MEDAL_COLORS = [
  { bg: "#f5f9f8", fg: "#5d7376", ring: "#c2d1ce" }, // 資料不足（沒到銅級）：ink-50／ink-500（框線加深一階，白底上才看得到）
  { bg: "#ffedd5", fg: "#7c2d12", ring: "#fdba74" }, // 銅：orange-100／900／300
  { bg: "#f4f4f5", fg: "#27272a", ring: "#a1a1aa" }, // 銀：zinc-100／800／400
  { bg: "#fef3c7", fg: "#78350f", ring: "#fbbf24" }, // 金：amber-100／900／400
  { bg: "#e0f2fe", fg: "#0c4a6e", ring: "#38bdf8" }, // 鑽石：sky-100／900／400
] as const;
