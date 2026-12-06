// 政黨顏色與簡稱（LK-230）：make test-web
import assert from "node:assert/strict";
import { test } from "node:test";

import { partyStyle } from "./party.ts";

test("名冊上的全名換成簡稱與慣用色", () => {
  assert.deepEqual(partyStyle("中國國民黨"), { short: "國民黨", full: "中國國民黨", color: "#000099" });
  assert.equal(partyStyle("民主進步黨")?.short, "民進黨");
  assert.equal(partyStyle("台灣民眾黨")?.color, "#28C8C8");
  assert.equal(partyStyle("臺灣民眾黨")?.short, "民眾黨");
});

test("無黨籍兩種寫法都是灰色「無黨籍」", () => {
  assert.equal(partyStyle("無黨籍及未經政黨推薦")?.short, "無黨籍");
  assert.equal(partyStyle("無黨籍")?.color, partyStyle("無黨籍及未經政黨推薦")?.color);
});

test("表上沒有的小黨寫全名、空白不顯示", () => {
  assert.deepEqual(partyStyle("信心希望聯盟"), { short: "信心希望聯盟", full: "信心希望聯盟", color: "#64748B" });
  assert.equal(partyStyle(""), null);
  assert.equal(partyStyle(null), null);
});
