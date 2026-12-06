// 政黨顏色與簡稱（LK-230）：make test-web
import assert from "node:assert/strict";
import { test } from "node:test";

import { inPartyGroup, partyGroups, partyStyle } from "./party.ts";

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

test("政黨切換：人數多的在前，不到 3 人的與沒寫政黨的併成「其他」放最後（LK-233）", () => {
  const people = [
    ...Array(4).fill("民主進步黨"), ...Array(3).fill("中國國民黨"), "臺灣民眾黨", "台灣民眾黨",
    "無黨籍", "無黨籍及未經政黨推薦", "無黨籍", "新黨", "",
  ];
  const groups = partyGroups(people);
  assert.deepEqual(groups.map((g) => [g.key, g.count]), [["民進黨", 4], ["國民黨", 3], ["無黨籍", 3], ["其他", 4]]);
  assert.equal(groups.at(-1)?.color, null);
  assert.ok(inPartyGroup("台灣民眾黨", "其他", groups));
  assert.ok(inPartyGroup("", "其他", groups));
  assert.ok(!inPartyGroup("民主進步黨", "其他", groups));
  assert.ok(inPartyGroup("無黨籍及未經政黨推薦", "無黨籍", groups));
  assert.equal(partyGroups([]).length, 0);
});
