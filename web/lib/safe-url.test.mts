// 登入後跳轉與連結網址的安全判斷（LK-154）
import assert from "node:assert/strict";
import { test } from "node:test";

import { isSafeHref, safeNext } from "./safe-url.ts";

test("外站或會被瀏覽器當外站的跳轉都回首頁", () => {
  for (const bad of ["/\\evil.com", "/%09/evil.com", "/\t/evil.com", "/%5Cevil.com", "/%2F/evil.com",
    "https://evil.com", "//evil.com", "javascript:alert(1)", "evil.com", "", null]) {
    assert.equal(safeNext(bad), "/", String(bad));
  }
});

test("站內路徑原樣保留 path、search、hash", () => {
  assert.equal(safeNext("/orgs/12345678?tab=x"), "/orgs/12345678?tab=x");
  assert.equal(safeNext("/orgs/12345678#comments-title"), "/orgs/12345678#comments-title");
  assert.equal(safeNext("/"), "/");
});

test("連結只給 http(s)、mailto、tel 與站內路徑", () => {
  for (const ok of ["https://example.org", "http://example.org/a", "mailto:a@b.org", "tel:0223456789",
    "/orgs/1", "/about#report", "#comments-title", "?tab=x"]) {
    assert.equal(isSafeHref(ok), true, ok);
  }
  for (const bad of ["javascript:alert(1)", " javascript:alert(1)", "JavaScript:alert(1)", "data:text/html,x",
    "ftp://example.org", "//evil.com", "/\\evil.com", "/\t/evil.com", "vbscript:x"]) {
    assert.equal(isSafeHref(bad), false, bad);
  }
});
