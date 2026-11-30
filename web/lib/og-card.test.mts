import assert from "node:assert/strict";
import { test } from "node:test";

import { OG_NAME_WIDTH, nameEm, nameFontSize, raisedText } from "./og-card.ts";

test("短名稱用最大字級、一行放得下", () => {
  assert.equal(nameFontSize("財團法人賑災基金會"), 76);
});

test("長名稱縮小到兩行放得下（prod 最長 52 字，含全形英文）", () => {
  const longest = "財團法人高雄市一貫道天一基金會ＫＡＯＨＳＩＵＮＧ　ＣＩＴＹ　Ｉ－ＫＵＡＮ－ＴＡＯ　ＴＩＡＮ－Ｉ　ＦＯＵＮ";
  const size = nameFontSize(longest);
  assert.ok(size >= 36, `字級 ${size} 太小`);
  assert.ok(nameEm(longest) * size <= OG_NAME_WIDTH * 2, "兩行放不下");
  const mid = "臺北市政府社會局委託財團法人中華民國唐氏症基金會經營管理景新身障社區長照機構（日間照顧）";
  assert.ok(nameEm(mid) * nameFontSize(mid) <= OG_NAME_WIDTH * 2);
});

test("半形英數算窄一點", () => {
  assert.ok(nameEm("ABC") < nameEm("ＡＢＣ"));
});

test("募款金額沿用站上的億、萬寫法；0 不顯示", () => {
  assert.equal(raisedText(0), null);
  assert.equal(raisedText(-5), null);
  assert.equal(raisedText(5000), "5,000 元");
  assert.equal(raisedText(36_910_000), "3,691 萬元");
  assert.equal(raisedText(120_000_000), "1.2 億元");
  assert.equal(raisedText(7_977_613_385), "80 億元");
});
