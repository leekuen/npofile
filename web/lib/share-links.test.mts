import assert from "node:assert/strict";
import test from "node:test";

import { SHARE_CHANNELS, sharePageUrl, shareHref } from "./share-links.ts";

const URL_ = "https://npofile.leekuen.com/orgs/72818419";

test("each channel carries the page url", () => {
  for (const c of SHARE_CHANNELS) {
    const href = shareHref(c.key, URL_, "均一｜非營利檔案");
    assert.ok(href.includes(encodeURIComponent(URL_)), `${c.key}: ${href}`);
  }
});

test("channel urls", () => {
  assert.equal(shareHref("line", URL_, "t"), `https://social-plugins.line.me/lineit/share?url=${encodeURIComponent(URL_)}`);
  assert.equal(shareHref("facebook", URL_, "t"), `https://www.facebook.com/sharer/sharer.php?u=${encodeURIComponent(URL_)}`);
  assert.equal(shareHref("messenger", URL_, "t"), `fb-messenger://share/?link=${encodeURIComponent(URL_)}`);
  assert.equal(shareHref("x", URL_, "a b"), `https://x.com/intent/tweet?text=a%20b&url=${encodeURIComponent(URL_)}`);
  assert.equal(shareHref("threads", URL_, "a"), `https://www.threads.net/intent/post?text=${encodeURIComponent(`a ${URL_}`)}`);
});

test("only messenger is mobile-only", () => {
  assert.deepEqual(SHARE_CHANNELS.filter((c) => c.mobileOnly).map((c) => c.key), ["messenger"]);
});

test("sharePageUrl drops query and hash", () => {
  assert.equal(sharePageUrl("https://a.tw/", "/orgs/1?tab=finance#x"), "https://a.tw/orgs/1");
  assert.equal(sharePageUrl("https://a.tw", "categories/A"), "https://a.tw/categories/A");
});
