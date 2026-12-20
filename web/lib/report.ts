// 年度公益勸募數據報告（LK-303）：結論句與表格列。純函式，方便測試；口徑見 tickets/LK-303〈數字口徑〉。
import { formatNumber } from "./format.ts";

export interface YearReport {
  year: number;
  years: number[];
  /** 今年：還在申報中 */
  ongoing: boolean;
  /** 年度結束滿一年：才有增減、占比、逾期比率（使用者 2026-12-17 決定） */
  settled: boolean;
  /** 資料截至日期（ISO），最後一次勸募活動爬蟲成功的那天 */
  data_date: string;
  source: string;
  total: number;
  org_count: number;
  prev: { year: number; total: number } | null;
  project_count: number;
  /** 未滿一年的年度不給（null） */
  top_total: number | null;
  result_due: number | null;
  result_late: number | null;
  penalty_count: number;
  penalty_orgs: number;
  top: { ubn: string; name: string; city: string; raised: number }[];
  /** 各勸募用途（LK-308）：每個年度都有；inferred＝活動沒寫用途、依同一團體推回的金額 */
  purposes?: {
    total: number;
    inferred: number;
    items: { key: string; label: string; raised: number; count: number }[];
  };
}

export interface ReportRow {
  key: string;
  label: string;
  value: string;
  how: string;
}

export function reportTitle(year: number): string {
  return `民國 ${year} 年公益勸募數據報告`;
}

export function reportPath(year: number): string {
  return `/reports/${year}`;
}

/** 100.44 億元；未滿一億寫萬元 */
export function formatYi(v: number): string {
  if (Math.abs(v) >= 1e8) return `${(v / 1e8).toFixed(2)} 億元`;
  return `${formatNumber(Math.round(v / 1e4))} 萬元`;
}

export function formatPct(num: number, den: number): string {
  return `${((num / den) * 100).toFixed(1)}%`;
}

/** 用途占比：不到 0.1% 寫「<0.1%」，免得出現 0.0% 卻有案數（LK-308） */
export function purposeShare(num: number, den: number): string {
  if (den <= 0) return "—";
  if (num > 0 && num / den < 0.001) return "<0.1%";
  return formatPct(num, den);
}

/** 2026-12-17 → 2026 年 12 月 17 日 */
export function formatZhDate(iso: string): string {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return `${y} 年 ${m} 月 ${d} 日`;
}

function change(r: YearReport): string {
  if (!r.prev || r.prev.total <= 0) return "";
  const diff = r.total - r.prev.total;
  const pct = formatPct(Math.abs(diff), r.prev.total);
  return diff >= 0 ? `，實募金額較 ${r.prev.year} 年增加 ${pct}` : `，實募金額較 ${r.prev.year} 年減少 ${pct}`;
}

/** 開頭的結論句：每句都帶截至日期、歸年方式與範圍，單獨被引用也不會被讀成全國全部捐款（LK-303；措辭參考 Gemini 第二意見） */
export function reportFindings(r: YearReport): string[] {
  const asOf = `截至 ${formatZhDate(r.data_date)}`;
  const y = `民國 ${r.year} 年（${r.year + 1911} 年）`;
  const yd = `民國 ${r.year} 年度（${r.year + 1911} 年）`;
  const scope = "不含地方政府核准的勸募、群眾集資與不需許可的捐款";
  const proj = `活動開始於${y}、經衛福部核准的公益勸募活動`;
  const out: string[] = [];
  if (r.ongoing) {
    out.push(
      `${asOf}，${yd}向衛福部公益勸募管理系統申報實募的團體目前共 ${formatNumber(r.org_count)} 個，實募金額合計新台幣 ${formatYi(r.total)}（${scope}）；這一年還在申報中，數字會再增加。`,
    );
  } else if (!r.settled) {
    out.push(
      `${asOf}，${yd}向衛福部公益勸募管理系統申報實募的團體目前共 ${formatNumber(r.org_count)} 個，實募金額合計新台幣 ${formatYi(r.total)}（${scope}）；這一年結束還不滿一年，可能還有補申報，數字可能再變。`,
    );
  } else {
    out.push(
      `${asOf}，${yd}向衛福部公益勸募管理系統申報實募的團體共 ${formatNumber(r.org_count)} 個，實募金額合計新台幣 ${formatYi(r.total)}${change(r)}（${scope}）。`,
    );
  }
  out.push(`${asOf}，${proj}共 ${formatNumber(r.project_count)} 案（不含地方政府核准的案件）。`);
  if (r.top_total !== null && r.total > 0) {
    out.push(
      `${asOf}，${yd}向衛福部申報的公益勸募中，實募金額前 10 大團體合計新台幣 ${formatYi(r.top_total)}，占當年度申報實募總額 ${formatYi(r.total)}的 ${formatPct(r.top_total, r.total)}。`,
    );
  }
  if (r.result_due !== null && r.result_late !== null && r.result_due > 0) {
    out.push(
      `${asOf}，${proj}中，已到成果備查期限的 ${formatNumber(r.result_due)} 案有 ${formatNumber(r.result_late)} 案（${formatPct(r.result_late, r.result_due)}）被衛福部標示逾期備查（含事後已補交的案件）。`,
    );
  }
  out.push(
    `${asOf}，處分日期在${y}、本站已對上團體的公益勸募類裁罰紀錄共 ${formatNumber(r.penalty_count)} 件，涉及 ${formatNumber(r.penalty_orgs)} 個團體。`,
  );
  return out;
}

/** 結論句下面的表格：同一份數字，加上怎麼算的 */
export function reportRows(r: YearReport): ReportRow[] {
  const rows: ReportRow[] = [
    {
      key: "total",
      label: "實募金額合計",
      value: `${formatNumber(r.total)} 元`,
      how: "向衛福部公益勸募管理系統申報的年度實募金額加總",
    },
    { key: "orgs", label: "申報實募的團體", value: `${formatNumber(r.org_count)} 個`, how: "當年實募金額大於 0 的團體數" },
  ];
  if (r.prev && r.prev.total > 0) {
    rows.push({
      key: "change",
      label: `較 ${r.prev.year} 年增減`,
      value: `${r.total >= r.prev.total ? "+" : "−"}${formatPct(Math.abs(r.total - r.prev.total), r.prev.total)}`,
      how: `${r.prev.year} 年實募 ${formatNumber(r.prev.total)} 元`,
    });
  }
  rows.push({
    key: "projects",
    label: "公益勸募活動",
    value: `${formatNumber(r.project_count)} 案`,
    how: "活動開始於當年、經衛福部核准的案件（少數沒有開始日期的，依活動名稱的年度）；不含地方政府核准與群眾集資",
  });
  if (r.top_total !== null && r.total > 0) {
    rows.push({
      key: "top10",
      label: "前 10 大團體占比",
      value: formatPct(r.top_total, r.total),
      how: `前 10 名合計 ${formatNumber(r.top_total)} 元 ÷ 實募金額合計`,
    });
  }
  if (r.result_due !== null && r.result_late !== null && r.result_due > 0) {
    rows.push({
      key: "late",
      label: "成果備查逾期比率",
      value: formatPct(r.result_late, r.result_due),
      how: `已到期 ${formatNumber(r.result_due)} 案中，衛福部標示「逾期備查」的 ${formatNumber(r.result_late)} 案（含事後已補交的案件）`,
    });
  }
  rows.push({
    key: "penalties",
    label: "公益勸募類裁罰",
    value: `${formatNumber(r.penalty_count)} 件／${formatNumber(r.penalty_orgs)} 個團體`,
    how: `處分日期在 ${r.year + 1911} 年、已對上本站組織的公益勸募類處分；不含勞動、環保等其他類`,
  });
  return rows;
}

// ── LK-306 視覺版用的小工具：大數字、年度狀態標籤、和前一年比 ──

/** 主視覺大數字：拆成數字與單位（一億以上寫億元、兩位小數；未滿一億寫萬元） */
export function reportAmount(v: number): { num: string; unit: string } {
  if (Math.abs(v) >= 1e8) return { num: (v / 1e8).toFixed(2), unit: "億元" };
  return { num: formatNumber(Math.round(v / 1e4)), unit: "萬元" };
}

/** 年度狀態標籤：今年申報中、去年未滿一年、滿一年定案（門檻同 LK-303） */
export function reportStatus(r: Pick<YearReport, "ongoing" | "settled">): { kind: "ongoing" | "recent" | "settled"; label: string } {
  if (r.ongoing) return { kind: "ongoing", label: "還在申報中・數字會再增加" };
  if (!r.settled) return { kind: "recent", label: "未滿一年・數字可能再變" };
  return { kind: "settled", label: "已滿一年・數字定案" };
}

/** 和前一年比：只有滿一年、有前一年才給（後端未滿一年不給 prev，這裡再擋一次） */
export function reportChange(r: YearReport): { up: boolean; pct: string; prevYear: number; prevTotal: number } | null {
  if (!r.settled || !r.prev || r.prev.total <= 0) return null;
  const diff = r.total - r.prev.total;
  return { up: diff >= 0, pct: formatPct(Math.abs(diff), r.prev.total), prevYear: r.prev.year, prevTotal: r.prev.total };
}
