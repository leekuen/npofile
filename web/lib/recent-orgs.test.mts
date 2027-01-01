// 最近看過的組織（LK-318）
import assert from "node:assert/strict";
import { test } from "node:test";

import { addRecent, readRecent, RECENT_MAX } from "./recent-orgs.ts";

const A = { ubn: "00969129", name: "財團法人創世社會福利基金會" };
const B = { ubn: "21741677", name: "財團法人台北市自閉兒社會福利基金會" };

test("剛看的放最前面，再看一次同一個不重複列", () => {
  assert.deepEqual(addRecent(addRecent([], A), B), [B, A]);
  assert.deepEqual(addRecent([B, A], A), [A, B]);
});

test("超過上限丟掉最舊的", () => {
  let list = [A];
  for (let i = 0; i < RECENT_MAX; i++) list = addRecent(list, { ubn: String(10000000 + i), name: `組織 ${i}` });
  assert.equal(list.length, RECENT_MAX);
  assert.ok(!list.some((o) => o.ubn === A.ubn));
});

test("沒存過、存壞了、統編不是 8 碼數字都不會壞", () => {
  assert.deepEqual(readRecent(null), []);
  assert.deepEqual(readRecent("不是 JSON"), []);
  assert.deepEqual(readRecent('{"ubn":"00969129"}'), []);
  assert.deepEqual(readRecent(JSON.stringify([null, 1, { ubn: "../admin", name: "壞" }, { ubn: "00969129", name: "" }, A])), [A]);
});
