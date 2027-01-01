import assert from "node:assert/strict";
import { test } from "node:test";

import { FUNDER_LIST_REFUND_RULE, funderListOffer } from "./funder-list.ts";

test("新年優惠到 2027-01-31 為止，隔天換回定價、不再顯示優惠", () => {
  assert.deepEqual(funderListOffer("2027-01-01"), { price: 990, listPrice: 1599 });
  assert.deepEqual(funderListOffer("2027-01-31"), { price: 990, listPrice: 1599 });
  assert.deepEqual(funderListOffer("2027-02-01"), { price: 1599, listPrice: null });
});

test("退款規則兩種價格都寫出扣 12% 後退多少", () => {
  assert.match(FUNDER_LIST_REFUND_RULE, /付 990 元退 871 元，付 1599 元退 1407 元/);
});
