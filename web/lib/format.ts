const money = new Intl.NumberFormat("zh-TW");

export function formatMoney(value: number | null | undefined): string {
  return value === null || value === undefined ? "—" : `${money.format(value)} 元`;
}

/** 「13 筆，合計 2,000 元」；只有範圍金額（LK-49）的加總是 0，不寫合計 */
export function formatCountAndTotal({ count, amount }: { count: number; amount: number }): string {
  return `${count.toLocaleString("zh-TW")} 筆${amount > 0 ? `，合計 ${formatMoney(amount)}` : ""}`;
}

/** 大金額的短寫法：1.2 億、3,691 萬（圖表軸、卡片摘要用；表格一律寫完整數字） */
export function formatCompact(v: number): string {
  const abs = Math.abs(v);
  if (abs >= 1e8) return `${(v / 1e8).toFixed(abs >= 1e9 ? 0 : 1)} 億`;
  if (abs >= 1e4) return `${Math.round(v / 1e4).toLocaleString("zh-TW")} 萬`;
  return v.toLocaleString("zh-TW");
}

/** 排行用的金額（LK-320）：30.2 億元、5,250 萬元，不足一萬寫全額。一億以上固定留一位小數，上下兩列才好比；
 * 四捨五入後滿一億的寫 1.0 億元，不寫 10,000 萬元 */
export function formatRankMoney(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  const wan = Math.round(value / 1e4);
  if (wan >= 1e4) return `${(value / 1e8).toLocaleString("zh-TW", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} 億元`;
  if (value >= 1e4) return `${money.format(wan)} 萬元`;
  return formatMoney(value);
}

export function formatNumber(value: number): string {
  return money.format(value);
}

/** ISO 日期 → 民國日期（例：113/05/31），跟政府資料來源一致 */
export function formatRocDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return `${y - 1911}/${String(m).padStart(2, "0")}/${String(d).padStart(2, "0")}`;
}

/** 捐款的日期：財團法人年度清冊只有年度（LK-48），顯示「113 年度」；
 * 每月公開徵信只有月份（LK-118，日期存該月最後一天），顯示「115 年 9 月」，不寫成某一天 */
export function formatDonationWhen(d: { donated_on: string | null; year?: number | null; month_only?: boolean }): string {
  if (d.donated_on && d.month_only) {
    const [y, m] = d.donated_on.slice(0, 7).split("-").map(Number);
    return `${y - 1911} 年 ${m} 月`;
  }
  if (d.donated_on) return formatRocDate(d.donated_on);
  return d.year ? `${d.year} 年度` : "—";
}

/** 清冊來源的短名稱：衛福部的來源名稱很長，列表上只寫「衛福部勸募清冊」 */
export function shortSourceName(name: string): string {
  if (name.includes("公益勸募")) return "衛福部勸募清冊";
  if (name.includes("重大訊息")) return "公開資訊觀測站重大訊息"; // LK-49
  if (name.includes("捐贈情形表")) return "保險業捐贈情形表"; // LK-49
  return name;
}

/** ISO 日期 → 民國年月（例：114/03） */
export function formatRocMonth(iso: string | null | undefined): string {
  if (!iso) return "—";
  const [y, m] = iso.slice(0, 7).split("-").map(Number);
  return `${y - 1911}/${String(m).padStart(2, "0")}`;
}

export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString("zh-TW", { timeZone: "Asia/Taipei", hour12: false }).slice(0, -3);
}

/** 檔案大小：1.2 MB、340 KB（開放資料下載列用） */
export function formatBytes(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(bytes >= 10 * 1024 * 1024 ? 0 : 1)} MB`;
  if (bytes >= 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${bytes} B`;
}
