import assert from "node:assert/strict";
import { test } from "node:test";

import { FUNDER_LIST_REFUND_RULE, funderListOffer } from "./funder-list.ts";

test("新年優惠到 2027-01-31 為止，隔天換成 1,599 元、不再顯示優惠", () => {
  assert.deepEqual(funderListOffer("2027-01-01"), { price: 990, laterPrice: 1599 });
  assert.deepEqual(funderListOffer("2027-01-31"), { price: 990, laterPrice: 1599 });
  assert.deepEqual(funderListOffer("2027-02-01"), { price: 1599, laterPrice: null });
});

test("退款規則照現行版：扣 12%，990 元退 871 元", () => {
  assert.match(FUNDER_LIST_REFUND_RULE, /扣除 12% 金流服務費（990 元退 871 元）/);
});
