// 年度公益勸募數據報告（LK-303）：結論句要帶日期與來源、申報中的年度不出比率
import assert from "node:assert/strict";
import { test } from "node:test";

import { formatYi, reportAmount, reportChange, reportFindings, reportRows, reportStatus,
  purposeShare, type YearReport } from "./report.ts";

const closed: YearReport = {
  year: 114,
  years: [115, 114, 113],
  ongoing: false,
  settled: true,
  data_date: "2026-12-17",
  source: "衛生福利部公益勸募管理系統",
  total: 10044358072,
  org_count: 819,
  prev: { year: 113, total: 8886790794 },
  project_count: 969,
  top_total: 5288066383,
  result_due: 944,
  result_late: 56,
  penalty_count: 28,
  penalty_orgs: 23,
  top: [],
};

test("已結束的年度：五句，含增減、占比、逾期", () => {
  const f = reportFindings(closed);
  assert.equal(f.length, 5);
  assert.equal(
    f[0],
    "截至 2026 年 12 月 17 日，民國 114 年度（2025 年）向衛福部公益勸募管理系統申報實募的團體共 819 個，實募金額合計新台幣 100.44 億元，實募金額較 113 年增加 13.0%（不含地方政府核准的勸募、群眾集資與不需許可的捐款）。",
  );
  assert.match(f[2], /前 10 大團體合計新台幣 52\.88 億元，占當年度申報實募總額 100\.44 億元的 52\.6%/);
  assert.match(f[3], /944 案有 56 案（5\.9%）被衛福部標示逾期備查（含事後已補交的案件）/);
  assert.match(f[4], /處分日期在民國 114 年（2025 年）、本站已對上團體的公益勸募類裁罰紀錄共 28 件，涉及 23 個團體/);
  for (const s of f) assert.match(s, /^截至 2026 年 12 月 17 日，/);
});

test("申報中的年度：不出增減、占比、逾期", () => {
  const r = { ...closed, year: 115, ongoing: true, settled: false, prev: null, top_total: null, result_due: null, result_late: null };
  const f = reportFindings(r);
  assert.equal(f.length, 3);
  assert.match(f[0], /還在申報中/);
  assert.ok(!f.join("").includes("%"));
  assert.match(f[1], /活動開始於民國 115 年/);
  assert.deepEqual(
    reportRows(r).map((x) => x.key),
    ["total", "orgs", "projects", "penalties"],
  );
});

test("剛結束未滿一年：不出比率，註明可能還有補申報", () => {
  const r = { ...closed, settled: false, prev: null, top_total: null, result_due: null, result_late: null };
  const f = reportFindings(r);
  assert.equal(f.length, 3);
  assert.match(f[0], /結束還不滿一年，可能還有補申報/);
  assert.ok(!f.join("").includes("%"));
});

test("減少時寫減少", () => {
  const f = reportFindings({ ...closed, total: 8e9 });
  assert.match(f[0], /較 113 年減少 10\.0%/);
});

test("表格與結論句同一份數字", () => {
  const rows = Object.fromEntries(reportRows(closed).map((x) => [x.key, x.value]));
  assert.equal(rows.change, "+13.0%");
  assert.equal(rows.top10, "52.6%");
  assert.equal(rows.late, "5.9%");
  assert.equal(rows.penalties, "28 件／23 個團體");
});

test("金額短寫", () => {
  assert.equal(formatYi(10044358072), "100.44 億元");
  assert.equal(formatYi(36910000), "3,691 萬元");
});

test("LK-306 大數字：億元兩位小數、未滿一億寫萬元", () => {
  assert.deepEqual(reportAmount(8895311562), { num: "88.95", unit: "億元" });
  assert.deepEqual(reportAmount(10045574411), { num: "100.46", unit: "億元" });
  assert.deepEqual(reportAmount(56_780_000), { num: "5,678", unit: "萬元" });
});

test("LK-306 年度狀態與增減：未滿一年不給增減", () => {
  assert.equal(reportStatus({ ongoing: true, settled: false }).kind, "ongoing");
  assert.equal(reportStatus({ ongoing: false, settled: false }).kind, "recent");
  assert.equal(reportStatus({ ongoing: false, settled: true }).label, "已滿一年・數字定案");
  assert.deepEqual(reportChange(closed), { up: true, pct: "13.0%", prevYear: 113, prevTotal: 8886790794 });
  assert.equal(reportChange({ ...closed, settled: false }), null);
  assert.equal(reportChange({ ...closed, prev: null }), null);
  const down = reportChange({ ...closed, total: 8895311562, prev: { year: 112, total: 9128743767 } });
  assert.equal(down?.up, false);
  assert.equal(down?.pct, "2.6%");
});

test("LK-308：用途占比不到 0.1% 寫 <0.1%、0 寫 0.0%、分母 0 寫 —", () => {
  assert.equal(purposeShare(513, 1000), "51.3%");
  assert.equal(purposeShare(5, 10000), "<0.1%");
  assert.equal(purposeShare(0, 1000), "0.0%");
  assert.equal(purposeShare(1, 0), "—");
});
