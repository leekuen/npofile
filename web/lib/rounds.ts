// 「再推薦三個」的輪次（LK-239；做法同首頁領域推薦 LK-80）：同一個排序一批 size 個，往下換一批。

export interface Round<T> {
  items: T[];
  /** 0 起算；超出範圍或不是數字一律當第 0 輪 */
  round: number;
  rounds: number;
  total: number;
}

export function readRound(v: string | string[] | undefined): number {
  const n = Number(Array.isArray(v) ? v[0] : v);
  return Number.isInteger(n) && n > 0 ? n : 0;
}

export function roundOf<T>(all: T[], round: number, size = 3): Round<T> {
  const rounds = Math.max(1, Math.ceil(all.length / size));
  const r = round >= 0 && round < rounds ? round : 0;
  return { items: all.slice(r * size, r * size + size), round: r, rounds, total: all.length };
}
