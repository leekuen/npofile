// 營收設定（LK-289）：AdSense 發布商 ID、版位 ID、支持連結、ads.txt：make test-web
import assert from "node:assert/strict";
import { test } from "node:test";

import { adsTxt, normalizeAdClient, normalizeAdSlot, normalizeSupportUrl } from "./ads.ts";

test("發布商 ID：只收 ca-pub- 加 16 位數字，其他當沒設", () => {
  assert.equal(normalizeAdClient(" CA-PUB-1234567890123456 "), "ca-pub-1234567890123456");
  assert.equal(normalizeAdClient(""), "");
  assert.equal(normalizeAdClient("pub-1234567890123456"), "");
  assert.equal(normalizeAdClient("ca-pub-123"), "");
  assert.equal(normalizeAdClient("ca-pub-1234567890123456<script>"), "");
});

test("版位 ID：只收數字", () => {
  assert.equal(normalizeAdSlot(" 1234567890 "), "1234567890");
  assert.equal(normalizeAdSlot(""), "");
  assert.equal(normalizeAdSlot("12ab"), "");
});

test("支持連結：只收 https://", () => {
  assert.equal(normalizeSupportUrl("https://portaly.cc/npofile"), "https://portaly.cc/npofile");
  assert.equal(normalizeSupportUrl(""), "");
  assert.equal(normalizeSupportUrl("http://example.com"), "");
  assert.equal(normalizeSupportUrl("javascript:alert(1)"), "");
  assert.equal(normalizeSupportUrl("不是網址"), "");
});

test("ads.txt：有發布商 ID 才產生，ca- 前綴要拿掉", () => {
  assert.equal(adsTxt("ca-pub-1234567890123456"), "google.com, pub-1234567890123456, DIRECT, f08c47fec0942fa0\n");
  assert.equal(adsTxt(""), "");
});
