// 「引用與媒體」頁的引用範本（LK-180）：make test-web
import assert from "node:assert/strict";
import { test } from "node:test";

import { citeTemplates, taipeiToday, zhDate } from "./cite.ts";

test("擷取日期用台灣時間的今天", () => {
  // UTC 12/01 17:00 ＝ 台灣 12/02 01:00
  assert.deepEqual(taipeiToday(new Date("2026-12-01T17:00:00Z")), { y: 2026, m: 12, d: 2 });
  assert.deepEqual(taipeiToday(new Date("2026-12-02T15:59:00Z")), { y: 2026, m: 12, d: 2 });
  assert.equal(zhDate({ y: 2026, m: 12, d: 2 }), "2026 年 12 月 2 日");
});

test("每個範本（中文）都有擷取日期與網址", () => {
  const today = { y: 2026, m: 12, d: 2 };
  const list = citeTemplates("https://npofile.example", today);
  assert.deepEqual(list.map((t) => t.key), ["org", "donor", "site", "dataset"]);
  for (const t of list) {
    assert.ok(t.zh.includes("2026 年 12 月 2 日"), t.zh);
    assert.ok(t.zh.includes("https://npofile.example"), t.zh);
    assert.ok(t.zh.includes("非營利檔案 NPOFile"), t.zh);
  }
  const org = list[0];
  assert.equal(org.zh, "<組織名稱>，非營利檔案 NPOFile，資料截至民國 <年/月/日>，https://npofile.example/orgs/<統一編號>（擷取日期：2026 年 12 月 2 日）");
});
