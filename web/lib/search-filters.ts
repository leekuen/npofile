// 查資料庫的手機版收合（LK-184）：伺服器元件（org-search）判斷要不要收、按鈕上寫已選幾項。
// 放在 lib：純函式，測試不必起 Next。

type Conditions = {
  q?: string;
  city?: string;
  status?: string;
  target?: string;
  level?: string;
  penalty?: string;
  ptype?: string;
  field?: string;
  sub?: string;
};

/** 下拉選單裡選了幾項條件：一個下拉算一項（裁罰類型另算一項，和結果上方的條件標籤同一個口徑）。排序不是條件，不算。 */
export function filterCount(c: Conditions): number {
  return [c.city, c.status, c.target, c.level, c.penalty, c.ptype].filter(Boolean).length;
}

/** 有關鍵字或任何條件（含點選的領域）＝使用者在找東西：手機上把篩選收起來、結果先出現。只改排序不算。 */
export function isSearching(c: Conditions): boolean {
  return Boolean(c.q) || Boolean(c.field || c.sub) || filterCount(c) > 0;
}

/** 收起時按鈕上的字：「篩選」或「篩選（已選 N 項）」 */
export function filterToggleLabel(count: number): string {
  return count > 0 ? `篩選（已選 ${count} 項）` : "篩選";
}
