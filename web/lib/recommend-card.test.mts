import assert from "node:assert/strict";
import test from "node:test";

import {
  RECOMMEND_SLOGANS,
  canRecommendOrg,
  cardDisclaimer,
  cardNameFontSize,
  cardSummary,
  recommendFilename,
  resolveSlogan,
} from "./recommend-card.ts";

test("canRecommendOrg requires both has_data and active status", () => {
  assert.equal(canRecommendOrg({ has_data: true, status: "active" }), true);
  assert.equal(canRecommendOrg({ has_data: false, status: "active" }), false);
  assert.equal(canRecommendOrg({ has_data: true, status: "cancelled" }), false);
  assert.equal(canRecommendOrg({ has_data: true, status: "revoked" }), false);
  assert.equal(canRecommendOrg({ has_data: true, status: "closed" }), false);
});

test("resolveSlogan accepts known keys and falls back safely to default", () => {
  assert.equal(RECOMMEND_SLOGANS.length, 3);
  assert.equal(resolveSlogan("donor").key, "donor");
  assert.equal(resolveSlogan("support").key, "support");
  assert.equal(resolveSlogan("check").key, "check");
  assert.equal(resolveSlogan("custom-injected-text").key, "donor");
  assert.equal(resolveSlogan(null).key, "donor");
  assert.equal(resolveSlogan(undefined).key, "donor");
});

test("cardNameFontSize scales down cleanly for long org names", () => {
  assert.equal(cardNameFontSize("創世基金會"), 56);
  const medium = cardNameFontSize("財團法人台灣兒童暨家庭扶助基金會");
  assert.ok(medium >= 36 && medium <= 48, `medium=${medium}`);
  // prod 最長 52 字等級的組織名稱：縮到三行內放得下（30～38px）
  const longest = cardNameFontSize(
    "財團法人臺灣省一貫道天一慈善事業教育文化社會福利基金會附設私立長照機構暨社區整合照顧服務中心",
  );
  assert.ok(longest >= 30 && longest <= 38, `longest=${longest}`);
});

test("cardSummary returns null when empty and truncates long summaries cleanly", () => {
  assert.equal(cardSummary(""), null);
  assert.equal(cardSummary("   "), null);
  assert.equal(cardSummary(null), null);
  assert.equal(cardSummary("陪伴偏鄉孩子閱讀。"), "陪伴偏鄉孩子閱讀。");
  const long = "一".repeat(60);
  const cut = cardSummary(long, 48);
  assert.ok(cut !== null && Array.from(cut).length === 48 && cut.endsWith("⋯"));
});

test("cardDisclaimer appends penalty clause only when penalized", () => {
  const clean = cardDisclaimer(false);
  assert.ok(clean.includes("不代表本站推薦或背書"));
  assert.ok(!clean.includes("裁罰"));
  const withPenalty = cardDisclaimer(true);
  assert.ok(withPenalty.includes("裁罰以原機關公告為準"));
});

test("recommendFilename sanitizes illegal characters", () => {
  assert.equal(recommendFilename("00969129", "財團法人創世社會福利基金會"), "npofile-創世社會福利基金會-推薦小卡.png");
  assert.equal(recommendFilename("12345678", 'A/B:C*?"<>|'), "npofile-ABC-推薦小卡.png");
  assert.equal(recommendFilename("12345678", "   "), "npofile-12345678-推薦小卡.png");
});
