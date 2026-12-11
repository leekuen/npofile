// 組織頁報告列：每月報告收合（LK-287）：make test-web
import assert from "node:assert/strict";
import { test } from "node:test";

import { documentRows } from "./org-documents.ts";
import type { OrgDocument } from "./types.ts";

let id = 0;
function doc(year: number, title: string, series = "", month: number | null = null, kind: OrgDocument["kind"] = "work"): OrgDocument {
  id += 1;
  return { id, year, kind, kind_label: "工作／成果報告", title, url: `https://x/${id}`, found_on: "", series, month };
}

test("沒有系列的報告照原樣一筆一行", () => {
  const docs = [doc(114, "年報", "", null, "annual"), doc(114, "成果報告")];
  assert.deepEqual(documentRows(docs).map((r) => (r.type === "doc" ? r.doc.title : "")), ["年報", "成果報告"]);
});

test("同一年同一系列收成一行，月份由新到舊（10 月在 2 月前面）", () => {
  const docs = [
    doc(115, "2026 年 1 月", "支持一起夢想運作", 1),
    doc(115, "2026 年 10 月", "支持一起夢想運作", 10),
    doc(115, "財報", "", null, "financial"),
    doc(115, "2026 年 2 月", "支持一起夢想運作", 2),
    doc(115, "2026 年 9 月", "支持全台微型社福", 9),
  ];
  const rows = documentRows(docs);
  assert.equal(rows.length, 3);
  assert.equal(rows[0].type, "series");
  if (rows[0].type === "series") {
    assert.equal(rows[0].series, "支持一起夢想運作");
    assert.deepEqual(rows[0].docs.map((d) => d.month), [10, 2, 1]);
  }
  assert.equal(rows[1].type, "doc");
  assert.equal(rows[2].type === "series" && rows[2].docs.length, 1);
});
