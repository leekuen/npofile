// LK-188：哪些網址要先查有沒有這一筆、後端回應怎麼解讀：make test-web
import assert from "node:assert/strict";
import { test } from "node:test";

import { ExistsCache, existsPath, isMissing, missingPath, pageTarget } from "./missing-page.ts";

test("組織頁：8 碼統編要問後端，其他格式直接 404", () => {
  assert.deepEqual(pageTarget("/orgs/52628812"), { kind: "org", id: "52628812", malformed: false });
  assert.deepEqual(pageTarget("/orgs/00000000/"), { kind: "org", id: "00000000", malformed: false });
  assert.equal(pageTarget("/orgs/abc")?.malformed, true);
  assert.equal(pageTarget("/orgs/1234567")?.malformed, true);
  assert.equal(pageTarget("/orgs/%E7%B5%84%E7%B9%94")?.malformed, true);
  assert.equal(pageTarget("/orgs/%E0%A4%A")?.malformed, true); // 解不開的編碼也不會丟例外
});

test("/orgs/apply 是申請收錄須知，不是格式錯的統編（LK-220）", () => {
  assert.equal(pageTarget("/orgs/apply"), null);
  assert.equal(pageTarget("/orgs/apply/"), null);
  assert.equal(pageTarget("/orgs/apply/new"), null); // LK-221 的申請表
  assert.equal(pageTarget("/orgs/applyx")?.malformed, true);
});

test("組織頁底下的其他網址不管（分享圖、小卡、Markdown）", () => {
  for (const p of ["/orgs/52628812/share.png", "/orgs/52628812/summary.md", "/orgs/52628812/kit", "/orgs", "/"]) {
    assert.equal(pageTarget(p), null, p);
  }
});

test("捐款企業頁只管數字編號，/donors/submit 等固定頁照舊", () => {
  assert.deepEqual(pageTarget("/donors/123"), { kind: "donor", id: "123", malformed: false });
  assert.equal(pageTarget("/donors/submit"), null);
  assert.equal(pageTarget("/donors"), null);
});

test("政治人物頁（LK-227）：數字編號問後端，其他格式直接 404", () => {
  assert.deepEqual(pageTarget("/politicians/12"), { kind: "politician", id: "12", malformed: false });
  assert.equal(pageTarget("/politicians/abc")?.malformed, true);
  assert.equal(existsPath({ kind: "politician", id: "12", malformed: false }), "/api/politicians/12");
  assert.equal(missingPath("politician"), "/missing/politician");
});

test("後端查詢與改送的網址", () => {
  assert.equal(existsPath({ kind: "org", id: "52628812", malformed: false }), "/api/orgs/52628812/exists");
  assert.equal(existsPath({ kind: "donor", id: "9", malformed: false }), "/api/donors/9/exists");
  assert.equal(missingPath("org"), "/missing/org");
});

test("只有後端明確回 404 才算查無；連不上、5xx 照常交給頁面", () => {
  assert.equal(isMissing(404), true);
  for (const s of [204, 200, 500, 502, 429, null]) assert.equal(isMissing(s), false, String(s));
});

test("查過的結果：有的記 10 分鐘、沒有的記 1 分鐘；滿了就清掉重來", () => {
  const c = new ExistsCache(600, 60, 2);
  c.set("org:1", false, 0);
  c.set("org:2", true, 0);
  assert.equal(c.get("org:1", 59), false);
  assert.equal(c.get("org:2", 59), true);
  assert.equal(c.get("org:2", 60), undefined);
  assert.equal(c.get("org:1", 599), false);
  assert.equal(c.get("org:3", 0), undefined);
  c.set("org:3", false, 0);
  c.set("org:4", false, 0); // 超過上限：清掉
  assert.equal(c.get("org:1", 0), undefined);
});
