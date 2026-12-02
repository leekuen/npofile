import assert from "node:assert/strict";
import test from "node:test";

import {
  LEVEL_DISCLAIMER,
  LEVEL_PENALTY_DISCLAIMER,
  PENALTY_DISCLAIMER,
  penaltyReportHref,
  shareImageFooter,
} from "./disclaimers.ts";

test("清單用的一行由層級與裁罰兩句組成（全站同一句，LK-158）", () => {
  assert.ok(LEVEL_PENALTY_DISCLAIMER.startsWith(LEVEL_DISCLAIMER));
  assert.ok(LEVEL_PENALTY_DISCLAIMER.includes(PENALTY_DISCLAIMER));
  assert.ok(PENALTY_DISCLAIMER.includes("以原機關公告為準"));
});

test("回報連結打開組織頁的裁罰分頁與回報表單", () => {
  assert.equal(penaltyReportHref("12345678"), "/orgs/12345678?tab=penalties&report=wrong#data-notice");
});

test("分享圖小字：有裁罰才加「以原機關公告為準」", () => {
  assert.equal(shareImageFooter(false), "資料整理自政府公開資訊");
  assert.equal(shareImageFooter(true), "資料整理自政府公開資訊・裁罰以原機關公告為準");
});
