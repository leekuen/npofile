// 新聞室（LK-189）：make test-web
import assert from "node:assert/strict";
import { test } from "node:test";

import { inline, parseBody, plainBody, pressDate, pressRss, updatedLater } from "./press.ts";

test("內文：空行分段、## 小標、- 條列", () => {
  const blocks = parseBody("第一段\n同段第二行\n\n## 小標\n- 甲\n- 乙\n\n最後一段");
  assert.deepEqual(
    blocks.map((b) => b.kind),
    ["paragraph", "heading", "list", "paragraph"],
  );
  const p = blocks[0];
  assert.ok(p.kind === "paragraph" && p.lines.length === 2);
  const l = blocks[2];
  assert.ok(l.kind === "list" && l.items.length === 2);
});

test("段落後面直接接條列也分得開", () => {
  const blocks = parseBody("說明：\n- 一\n- 二\n收尾");
  assert.deepEqual(
    blocks.map((b) => b.kind),
    ["paragraph", "list", "paragraph"],
  );
});

test("網址與信箱變連結，中文標點與句點不算進網址", () => {
  const parts = inline("網站（https://npofile.com/press）。聯絡 press@example.org。看 https://a.tw/x.");
  const links = parts.filter((p) => p.kind === "link");
  assert.deepEqual(
    links.map((p) => p.kind === "link" && p.href),
    ["https://npofile.com/press", "mailto:press@example.org", "https://a.tw/x"],
  );
  assert.equal(parts.map((p) => p.text).join(""), "網站（https://npofile.com/press）。聯絡 press@example.org。看 https://a.tw/x.");
});

test("單獨一行 [圖N] 放圖；夾在句子裡的照字面；純文字版不出現（LK-314）", () => {
  const blocks = parseBody("段\n[圖1]\n- 甲\n\n[圖12]\n\n見 [圖1] 說明\n\n[圖0]");
  assert.deepEqual(
    blocks.map((b) => (b.kind === "image" ? b.number : b.kind)),
    ["paragraph", 1, "list", 12, "paragraph", "paragraph"],
  );
  assert.equal(plainBody("前\n\n[圖1]\n\n後"), "前\n\n後");
});

test("HTML 照字面，不會變成連結以外的東西", () => {
  const parts = inline('<script>alert(1)</script> javascript:alert(1)');
  assert.deepEqual(parts, [{ kind: "text", text: '<script>alert(1)</script> javascript:alert(1)' }]);
});

test("純文字版去掉排版符號", () => {
  assert.equal(plainBody("## 標\n- 甲\n\n段"), "標\n\n・甲\n\n段");
});

test("日期用台灣時間", () => {
  assert.equal(pressDate("2026-12-01T17:00:00Z"), "2026 年 12 月 2 日");
  assert.equal(updatedLater({ published_at: "2026-12-02T01:00:00Z", updated_at: "2026-12-02T09:00:00Z" }), false);
  assert.equal(updatedLater({ published_at: "2026-12-02T01:00:00Z", updated_at: "2026-12-05T09:00:00Z" }), true);
});

test("RSS：跳脫特殊字、每篇有連結與日期", () => {
  const rss = pressRss("https://x.tw", "站", [
    { slug: "a", title: "A & <B>", summary: "摘\u0001要", published_at: "2026-12-02T01:00:00Z", updated_at: "2026-12-02T01:00:00Z" },
  ]);
  assert.ok(rss.includes("<title>A &amp; &lt;B&gt;</title>"));
  assert.ok(rss.includes("<link>https://x.tw/press/a</link>"));
  assert.ok(rss.includes("<pubDate>Wed, 02 Dec 2026 01:00:00 GMT</pubDate>"));
  assert.ok(rss.includes("<description>摘要</description>"));
  assert.ok(rss.startsWith('<?xml version="1.0" encoding="UTF-8"?>'));
});

test("RSS：沒有新聞稿也是合法的空頻道", () => {
  const rss = pressRss("https://x.tw", "站", []);
  assert.ok(rss.includes("<channel>") && !rss.includes("<item>") && !rss.includes("lastBuildDate"));
});
