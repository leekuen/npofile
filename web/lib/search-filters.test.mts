// 查資料庫手機版收合（LK-184）
import assert from "node:assert/strict";
import { test } from "node:test";

import { filterCount, filterToggleLabel, isSearching } from "./search-filters.ts";

test("沒有關鍵字也沒有條件：不收（查資料庫初始畫面維持原樣）", () => {
  assert.equal(isSearching({}), false);
  assert.equal(isSearching({ q: "", city: "", field: "" }), false);
});

test("有關鍵字就收", () => {
  assert.equal(isSearching({ q: "家扶" }), true);
});

test("只選了下拉條件或領域也收", () => {
  assert.equal(isSearching({ city: "臺北市" }), true);
  assert.equal(isSearching({ field: "welfare" }), true);
  assert.equal(isSearching({ sub: "elderly" }), true);
});

test("已選幾項：一個下拉一項，裁罰類型另算，關鍵字與領域不算", () => {
  assert.equal(filterCount({ q: "家扶", field: "welfare" }), 0);
  assert.equal(filterCount({ city: "臺北市", level: "gte2" }), 2);
  assert.equal(filterCount({ city: "臺北市", status: "active", target: "child", level: "4", penalty: "any", ptype: "labor" }), 6);
});

test("按鈕文字", () => {
  assert.equal(filterToggleLabel(0), "篩選");
  assert.equal(filterToggleLabel(2), "篩選（已選 2 項）");
});
