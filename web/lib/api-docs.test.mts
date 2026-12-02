// 開發者文件頁的 curl 範例（LK-176）：make test-web
import assert from "node:assert/strict";
import { test } from "node:test";

import { API_ENDPOINTS, curlCommand } from "./api-docs.ts";

test("沒有參數就是網址本身", () => {
  assert.equal(curlCommand("https://x.org", { path: "/api/v1/stats", query: {} }), "curl https://x.org/api/v1/stats");
});

test("英數參數直接接在網址後面，中文交給 --data-urlencode", () => {
  assert.equal(
    curlCommand("https://x.org", { path: "/api/v1/donors", query: { kind: "company" } }),
    'curl "https://x.org/api/v1/donors?kind=company"',
  );
  assert.equal(
    curlCommand("https://x.org", { path: "/api/v1/orgs", query: { q: "家扶" } }),
    'curl -G https://x.org/api/v1/orgs --data-urlencode "q=家扶"',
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
