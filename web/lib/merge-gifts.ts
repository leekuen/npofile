/** 前台顯示用的一列：count 是原始申報裡完全相同的筆數 */
export interface MergedGift<T> {
  gift: T;
  count: number;
}

/**
 * 原始申報裡完全相同的列合成一列（LK-258）：監察院申報常把同一天、同一對象、同金額寫成兩列，
 * 照列會像網站重複計算。只合併顯示，API 照樣一筆一筆回；合併後留在第一次出現的位置。
 */
export function mergeSameGifts<T extends { election: string; gift_date: string; amount: number }>(
  gifts: T[],
  who: (gift: T) => string,
): MergedGift<T>[] {
  const rows = new Map<string, MergedGift<T>>();
  for (const gift of gifts) {
    const key = JSON.stringify([who(gift), gift.election, gift.gift_date, gift.amount]);
    const row = rows.get(key);
    if (row) row.count += 1;
    else rows.set(key, { gift, count: 1 });
  }
  return [...rows.values()];
}
