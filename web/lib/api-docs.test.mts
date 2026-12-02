// 開發者文件頁的 curl 範例（LK-176）：make test-web
import assert from "node:assert/strict";
import { test } from "node:test";

import { API_ENDPOINTS, curlCommand } from "./api-docs.ts";

test("沒有參數就是網址本身", () => {
  assert.equal(curlCommand("https://x.org", { path: "/api/v1/stats", query: {} }), "curl https://x.org/api/v1/stats");
});

test("參數接在網址後面，中文先編碼（Windows 的 curl 不會自己轉 UTF-8）", () => {
  assert.equal(
    curlCommand("https://x.org", { path: "/api/v1/donors", query: { kind: "company" } }),
    'curl "https://x.org/api/v1/donors?kind=company"',
  );
  assert.equal(
    curlCommand("https://x.org", { path: "/api/v1/orgs", query: { q: "家扶" } }),
    'curl "https://x.org/api/v1/orgs?q=%E5%AE%B6%E6%89%B6"',
  );
});

test("每個端點都有範例與回應範例", () => {
  assert.equal(API_ENDPOINTS.length, 10);
  for (const e of API_ENDPOINTS) {
    assert.ok(e.example.path.startsWith("/api/v1/"), e.id);
    assert.ok(!e.example.path.includes("{"), `${e.id} 範例網址還有沒填的 {…}`);
    assert.ok(e.response, `${e.id} 沒有回應範例`);
  }
});
