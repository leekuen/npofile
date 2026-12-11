import type { OrgDocument } from "./types";

/** 組織頁一個年度的報告列（LK-287）：一般報告一筆一行；同一系列的每月報告收合成一行，月份由新到舊。 */
export type DocumentRow =
  | { type: "doc"; doc: OrgDocument }
  | { type: "series"; key: string; kind_label: string; series: string; docs: OrgDocument[] };

/** 依原本順序排出一列一列；系列出現在它第一份月報的位置。 */
export function documentRows(docs: OrgDocument[]): DocumentRow[] {
  const rows: DocumentRow[] = [];
  const groups = new Map<string, Extract<DocumentRow, { type: "series" }>>();
  for (const d of docs) {
    if (!d.series) {
      rows.push({ type: "doc", doc: d });
      continue;
    }
    const key = `${d.year}|${d.kind}|${d.series}`;
    let g = groups.get(key);
    if (!g) {
      g = { type: "series", key, kind_label: d.kind_label, series: d.series, docs: [] };
      groups.set(key, g);
      rows.push(g);
    }
    g.docs.push(d);
  }
  // 標題字串排序會把 10 月排在 2 月前，依月份排
  for (const g of groups.values()) g.docs.sort((a, b) => (b.month ?? 0) - (a.month ?? 0));
  return rows;
}
