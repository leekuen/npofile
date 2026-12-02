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

test("每個範本（中文與 APA）都有擷取日期與網址", () => {
  const today = { y: 2026, m: 12, d: 2 };
  const list = citeTemplates("https://npofile.example", today);
  assert.deepEqual(list.map((t) => t.key), ["org", "donor", "site", "dataset"]);
  for (const t of list) {
    for (const text of [t.zh, t.apa]) {
      assert.ok(text.includes("2026 年 12 月 2 日"), text);
      assert.ok(text.includes("https://npofile.example"), text);
      assert.ok(text.includes("非營利檔案 NPOFile"), text);
    }
  }
  const org = list[0];
  assert.equal(org.zh, "<組織名稱>，非營利檔案 NPOFile，資料截至民國 <年/月/日>，https://npofile.example/orgs/<統一編號>（擷取日期：2026 年 12 月 2 日）");
  assert.ok(org.apa.startsWith("非營利檔案 NPOFile. (<西元年>, <月>月<日>日). <組織名稱>. "));
});
