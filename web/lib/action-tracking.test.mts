// 關鍵動作統計（LK-207）：make test-web
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  orgTab,
  orgUbn,
  outboundEvent,
  pageShareEvent,
  rescueClickEvent,
  searchClickEvent,
  shareEvent,
  tabChange,
  unlockEvent,
} from "./action-tracking.ts";

const site = (path: string) => new URL(path, "https://npofile.leekuen.com");

test("組織統編與分頁", () => {
  assert.equal(orgUbn("/orgs/12345678"), "12345678");
  assert.equal(orgUbn("/orgs/12345678/"), "12345678");
  assert.equal(orgUbn("/orgs"), "");
  assert.equal(orgUbn("/orgs/1234"), "");
  assert.equal(orgTab(""), "overview");
  assert.equal(orgTab("?tab=finance&report=image"), "finance");
});

test("同一組織頁換分頁才算", () => {
  const org = { pathname: "/orgs/12345678", search: "" };
  assert.deepEqual(tabChange(org, { pathname: "/orgs/12345678", search: "?tab=finance" }), {
    kind: "tab",
    ubn: "12345678",
    tab: "finance",
  });
  // 換回總覽也算
  assert.deepEqual(tabChange({ ...org, search: "?tab=grants" }, org), { kind: "tab", ubn: "12345678", tab: "overview" });
  // 同一分頁只改了別的參數、換到別的組織、不是組織頁：都不算
  assert.equal(tabChange({ ...org, search: "?tab=finance" }, { ...org, search: "?tab=finance&report=image" }), null);
  assert.equal(tabChange(org, { pathname: "/orgs/87654321", search: "?tab=finance" }), null);
  assert.equal(tabChange({ pathname: "/", search: "" }, { pathname: "/", search: "?tab=finance" }), null);
});

test("外連只給網域；去官網捐款要在組織頁", () => {
  const here = site("/orgs/12345678?tab=finance");
  const href = new URL("https://www.example.org/donate?id=1");
  assert.deepEqual(outboundEvent(href, here, true), { kind: "donate", ubn: "12345678", host: "www.example.org" });
  assert.deepEqual(outboundEvent(href, here, false), { kind: "outbound", ubn: "12345678", host: "www.example.org" });
  assert.deepEqual(outboundEvent(href, site("/about"), true), { kind: "outbound", ubn: "", host: "www.example.org" });
  assert.equal(outboundEvent(site("/orgs/87654321"), here, false), null); // 站內
  assert.equal(outboundEvent(new URL("mailto:a@b.c"), here, false), null);
});

test("搜尋結果點擊：第幾筆含翻頁", () => {
  const org = site("/orgs/87654321");
  assert.deepEqual(searchClickEvent(org, site("/?q=%E5%AE%B6%E6%89%B6"), 1), {
    kind: "search_click",
    ubn: "87654321",
    q: "家扶",
    rank: 2,
  });
  assert.equal(searchClickEvent(org, site("/?q=家扶&page=2"), 0)?.rank, 21);
  assert.equal(searchClickEvent(org, site("/diamond?q=家扶"), 0)?.rank, 1);
  assert.equal(searchClickEvent(org, site("/"), 0), null); // 沒有關鍵字
  assert.equal(searchClickEvent(org, site("/orgs/12345678?q=家扶"), 0), null); // 不是搜尋頁
  assert.equal(searchClickEvent(site("/about"), site("/?q=家扶"), 0), null); // 不是組織頁
  assert.equal(searchClickEvent(new URL("https://other.example/orgs/87654321"), site("/?q=家扶"), 0), null);
});

test("分享推薦小卡只收四種", () => {
  const here = site("/orgs/12345678");
  assert.deepEqual(shareEvent("copy", here), { kind: "share", ubn: "12345678", method: "copy" });
  assert.equal(shareEvent("tweet", here), null);
  assert.equal(shareEvent("copy", site("/")), null);
});

test("零結果點「你可能在找」（LK-252）：另一種動作、名次不看頁碼", () => {
  const here = site("/?q=%E5%A9%A6%E5%A5%B3%E6%95%91%E6%8F%B4%E5%9F%BA%E9%87%91%E6%9C%83&page=3");
  assert.deepEqual(rescueClickEvent(site("/orgs/00969916"), here, 0), {
    kind: "rescue_click",
    ubn: "00969916",
    q: "婦女救援基金會",
    rank: 1,
  });
  assert.equal(rescueClickEvent(site("/categories/welfare"), here, 0), null);
  assert.equal(rescueClickEvent(site("/orgs/00969916"), site("/"), 0), null);
});

test("同議題資助者解鎖（LK-255）：只在組織頁上算", () => {
  assert.deepEqual(unlockEvent(site("/orgs/12345678?tab=donations")), { kind: "unlock_click", ubn: "12345678" });
  assert.equal(unlockEvent(site("/orgs/12345678/manage")), null);
  assert.equal(unlockEvent(site("/")), null);
});

test("分享視窗按鈕（LK-263）", () => {
  assert.deepEqual(pageShareEvent("line", site("/orgs/12345678?tab=finance")), {
    kind: "page_share",
    ubn: "12345678",
    channel: "line",
    page: "/orgs/12345678",
  });
  assert.deepEqual(pageShareEvent("copy", site("/donors/68")), { kind: "page_share", ubn: "", channel: "copy", page: "/donors/68" });
  assert.deepEqual(pageShareEvent("x", site("/categories/welfare.family/")), {
    kind: "page_share",
    ubn: "",
    channel: "x",
    page: "/categories/welfare.family",
  });
  assert.equal(pageShareEvent("email", site("/donors/68")), null);
  assert.equal(pageShareEvent("line", site("/")), null);
  assert.equal(pageShareEvent(undefined, site("/donors/68")), null);
});
