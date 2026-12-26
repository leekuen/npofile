import assert from "node:assert/strict";
import test from "node:test";

import { PENALTY_NOTE } from "./cite.ts";
import {
  LEVEL_DISCLAIMER,
  LEVEL_PENALTY_DISCLAIMER,
  PENALTY_DISCLAIMER,
  PENALTY_SCOPE,
  PENALTY_SCOPE_SHORT,
  penaltyReportHref,
  shareImageFooter,
} from "./disclaimers.ts";
import { noPenaltyText, PENALTY_SOURCE_PHRASE } from "./sources.ts";

test("清單用的一行由層級與裁罰兩句組成（全站同一句，LK-158）", () => {
  assert.ok(LEVEL_PENALTY_DISCLAIMER.startsWith(LEVEL_DISCLAIMER));
  assert.ok(LEVEL_PENALTY_DISCLAIMER.includes(PENALTY_DISCLAIMER));
  assert.ok(PENALTY_DISCLAIMER.includes("以原機關公告為準"));
});

// LK-348：來源都是行政機關，查不到裁罰不等於沒有刑事案件；範圍寫在共用句裡，不各寫各的
test("裁罰說明寫明不含刑事案件與法院判決", () => {
  assert.equal(
    LEVEL_PENALTY_DISCLAIMER,
    "層級只代表公開了多少資料，不代表本站背書或評價；裁罰只收行政機關的處分，不含刑事案件與法院判決；處分可能仍在救濟中或已撤銷，以原機關公告為準。",
  );
  assert.ok(PENALTY_SCOPE.startsWith(PENALTY_SCOPE_SHORT), "圖上的短句跟全站那句同一個說法");
  assert.ok(PENALTY_NOTE.includes(PENALTY_SCOPE), "引用與媒體頁");
});

test("沒有裁罰的那句剛好切成兩段：總覽卡在中間放來源連結，切不開會整句重複印", () => {
  for (const hasData of [true, false]) assert.equal(noPenaltyText(hasData).split(PENALTY_SOURCE_PHRASE).length, 2);
});

test("回報連結打開組織頁的裁罰分頁與回報表單", () => {
  assert.equal(penaltyReportHref("12345678"), "/orgs/12345678?tab=penalties&report=wrong#data-notice");
});

test("分享圖小字：有裁罰才加「以原機關公告為準」", () => {
  assert.equal(shareImageFooter(false), "資料整理自政府公開資訊");
  assert.equal(shareImageFooter(true), "資料整理自政府公開資訊・裁罰以原機關公告為準");
});
