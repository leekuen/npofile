// 捐款日期的顯示（LK-118）：每月公開徵信只有月份，不能寫成某一天
import assert from "node:assert/strict";
import { test } from "node:test";

import { formatDonationWhen } from "./format.ts";

test("有日期的照民國日期", () => {
  assert.equal(formatDonationWhen({ donated_on: "2025-03-05", year: null }), "114/03/05");
});

test("年度清冊只有年度", () => {
  assert.equal(formatDonationWhen({ donated_on: null, year: 113 }), "113 年度");
});

test("每月徵信只寫年月，不寫該月最後一天", () => {
  assert.equal(formatDonationWhen({ donated_on: "2026-09-30", year: null, month_only: true }), "115 年 9 月");
});

test("formatBytes：檔案大小", async () => {
  const { formatBytes } = await import("./format.ts");
  assert.equal(formatBytes(512), "512 B");
  assert.equal(formatBytes(2048), "2 KB");
  assert.equal(formatBytes(3 * 1024 * 1024), "3.0 MB");
  assert.equal(formatBytes(30 * 1024 * 1024), "30 MB");
});

test("formatRankMoney：排行金額（LK-320）", async () => {
  const { formatRankMoney } = await import("./format.ts");
  assert.equal(formatRankMoney(3_019_648_417), "30.2 億元");
  assert.equal(formatRankMoney(123_456_789_000), "1,234.6 億元");
  assert.equal(formatRankMoney(100_000_000), "1.0 億元");
  assert.equal(formatRankMoney(99_996_000), "1.0 億元"); // 不寫 10,000 萬元
  assert.equal(formatRankMoney(99_994_999), "9,999 萬元");
  assert.equal(formatRankMoney(52_500_000), "5,250 萬元");
  assert.equal(formatRankMoney(10_000), "1 萬元");
  assert.equal(formatRankMoney(9_999), "9,999 元");
  assert.equal(formatRankMoney(0), "0 元");
  assert.equal(formatRankMoney(null), "—");
});
