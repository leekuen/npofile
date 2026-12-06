// 「再推薦三個」的輪次（LK-239）：make test-web
import assert from "node:assert/strict";
import { test } from "node:test";

import { readRound, roundOf } from "./rounds.ts";

test("一批三個往下換；最後一輪不滿三個也照給", () => {
  const all = [1, 2, 3, 4, 5, 6, 7];
  assert.deepEqual(roundOf(all, 0), { items: [1, 2, 3], round: 0, rounds: 3, total: 7 });
  assert.deepEqual(roundOf(all, 2).items, [7]);
});

test("輪次超出範圍當第 1 輪；不到 4 個只有一輪", () => {
  assert.equal(roundOf([1, 2, 3, 4], 9).round, 0);
  assert.equal(roundOf([1, 2], 1).rounds, 1);
  assert.equal(roundOf([], 0).rounds, 1);
});

test("網址上的輪次：不是正整數都當 0", () => {
  assert.equal(readRound("2"), 2);
  assert.equal(readRound(["3", "1"]), 3);
  for (const v of [undefined, "", "-1", "1.5", "abc"]) assert.equal(readRound(v), 0);
});
