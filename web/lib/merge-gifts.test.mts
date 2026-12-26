import assert from "node:assert/strict";
import { test } from "node:test";

import { mergeSameGifts } from "./merge-gifts.ts";

const gift = (over = {}) => ({ who: "家扶", election: "105年立法委員選舉", gift_date: "2019-11-06", amount: 700, ...over });
const merge = (gifts: ReturnType<typeof gift>[]) => mergeSameGifts(gifts, (g) => g.who);

test("完全相同的列合成一列並記筆數，順序照第一次出現的位置", () => {
  const rows = merge([gift(), gift({ who: "教育局", amount: 60000 }), gift(), gift({ who: "教育局", amount: 60000 }), gift({ who: "伊甸" })]);
  assert.deepEqual(rows.map((r) => [r.gift.who, r.count]), [["家扶", 2], ["教育局", 2], ["伊甸", 1]]);
});

test("日期、金額、選舉、對象有一個不同就不合併", () => {
  const rows = merge([gift(), gift({ gift_date: "2019-12-06" }), gift({ amount: 701 }), gift({ election: "109年總統、副總統選舉" }), gift({ who: "伊甸" })]);
  assert.deepEqual(rows.map((r) => r.count), [1, 1, 1, 1, 1]);
});

test("沒有資料時回空陣列", () => {
  assert.deepEqual(merge([]), []);
});
