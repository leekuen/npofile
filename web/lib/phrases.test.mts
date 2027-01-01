// 標題換行的切法（LK-318）
import assert from "node:assert/strict";
import { test } from "node:test";

import { phrases } from "./phrases.ts";

const TITLES = [
  "創世社會福利基金會",
  "中華民國佛教慈濟慈善事業基金會",
  "台北市自閉兒社會福利基金會",
  "高雄市幸福狗尾巴友善動物協會",
  "台灣展翅協會（原終止童妓協會）",
  "NPO Channel 非營利頻道",
  "捐款收據與報稅抵稅：列舉扣除上限與要準備什麼",
  "",
];

test("接回來跟原文一模一樣", () => {
  for (const t of TITLES) assert.equal(phrases(t).join(""), t);
});

test("詞不會從中間拆開", () => {
  assert.deepEqual(phrases("創世社會福利基金會"), ["創世", "社會福利", "基金會"]);
});

test("單獨一個字與標點不會落到下一行開頭", () => {
  for (const t of TITLES) for (const p of phrases(t).slice(1)) assert.ok([...p].length > 1, `${t}：「${p}」`);
});

test("開頭的括號跟著後面的字", () => {
  for (const t of TITLES) for (const p of phrases(t)) assert.ok(!/[（「]$/.test(p), `${t}：「${p}」`);
});
