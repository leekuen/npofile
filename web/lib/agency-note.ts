import { formatMoney, formatNumber } from "./format.ts";

/** 政府機關不算捐款人（LK-335）：排行下面交代拿掉的錢；組織頁與 Markdown 版共用同一句。沒有機關回 null */
export function agencyNote(agencies: { count: number; amount: number } | null | undefined): string | null {
  if (!agencies) return null;
  return `另有政府機關 ${formatNumber(agencies.count)} 筆，合計 ${formatMoney(agencies.amount)}，不算捐款人，所以不列在排行裡。`;
}
