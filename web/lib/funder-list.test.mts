import assert from "node:assert/strict";
import { test } from "node:test";

import { FUNDER_LIST_NO_REFUND_AFTER, FUNDER_LIST_REFUND_AFTER, FUNDER_LIST_REFUND_BEFORE, funderListOffer } from "./funder-list.ts";

test("新年優惠到 2027-01-31 為止，隔天換成 1,599 元、不再顯示優惠", () => {
  assert.deepEqual(funderListOffer("2027-01-01"), { price: 990, laterPrice: 1599 });
  assert.deepEqual(funderListOffer("2027-01-31"), { price: 990, laterPrice: 1599 });
  assert.deepEqual(funderListOffer("2027-02-01"), { price: 1599, laterPrice: null });
});

test("退款規則：寄出前全額退、寄出後不退，不再有扣手續費或收到幾天內可退", () => {
  assert.match(FUNDER_LIST_REFUND_BEFORE, /寄出前可以取消.*全額退款/);
  assert.match(FUNDER_LIST_REFUND_AFTER, /寄出後.*不接受退款/);
  assert.match(FUNDER_LIST_NO_REFUND_AFTER, /寄出後不接受退款/);
  assert.doesNotMatch(FUNDER_LIST_REFUND_BEFORE + FUNDER_LIST_REFUND_AFTER, /12%|871|天內/);
});
