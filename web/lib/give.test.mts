// 組織頁「現在合法募款中」與去官網捐款（LK-186）：make test-web
import assert from "node:assert/strict";
import { test } from "node:test";

import { activePermits, giveBlock, taipeiTodayIso } from "./give.ts";
import type { Project } from "./types.ts";

const TODAY = "2026-12-02";

function project(o: Partial<Project>): Project {
  return {
    id: 1,
    external_id: "",
    name: "案",
    category: "",
    start_date: "2026-01-01",
    end_date: "2027-12-31",
    target: 100,
    raised: null,
    permit_no: "衛部救字第1150000001號",
    authority: "",
    region: "",
    result_filed_on: null,
    closed_filed_on: null,
    result_due_on: null,
    result_done: null,
    result_late: false,
    closed_due_on: null,
    closed_done: null,
    closed_late: false,
    description: "",
    source_name: "衛福部公益勸募管理系統",
    source_url: "https://example.invalid/p",
    channel: "permit",
    monthly_raised: null,
    backers: null,
    ...o,
  };
}

function org(o: Record<string, unknown>) {
  return { projects: [], website: "https://example.org/", status: "active", court_dissolution: null, ...o } as unknown as Parameters<typeof giveBlock>[0];
}

test("台灣日期：UTC 前一天 16:00 起就是台灣的隔天", () => {
  assert.equal(taipeiTodayIso(new Date("2026-12-01T16:00:00Z")), "2026-12-02");
  assert.equal(taipeiTodayIso(new Date("2026-12-02T15:59:00Z")), "2026-12-02");
});

test("只列今天在許可期間內的勸募許可，先到期的排前面；結束日當天還算", () => {
  const ps = [
    project({ id: 1, end_date: "2027-06-30" }),
    project({ id: 2, end_date: TODAY }),
    project({ id: 3, end_date: "2026-12-01" }), // 昨天結束
    project({ id: 4, end_date: null }),
    project({ id: 5, start_date: "2027-01-01", end_date: "2027-12-31" }), // 還沒開始
    project({ id: 6, start_date: null, end_date: "2027-01-31" }),
    project({ id: 7, channel: "crowdfunding", end_date: "2027-12-31" }), // 群眾集資不算
  ];
  assert.deepEqual(activePermits(ps, TODAY).map((p) => p.id), [2, 6, 1]);
});

test("有期間內的許可又有官網：兩個都放", () => {
  const b = giveBlock(org({ projects: [project({})] }), TODAY);
  assert.equal(b?.permits.length, 1);
  assert.equal(b?.website, "https://example.org/");
});

test("只有過去的許可、有官網：只放官網按鈕，不寫合法募款中", () => {
  const b = giveBlock(org({ projects: [project({ end_date: "2025-12-31" })] }), TODAY);
  assert.deepEqual(b?.permits, []);
  assert.equal(b?.website, "https://example.org/");
});

test("只有過去的許可、沒有官網：整塊不出現", () => {
  assert.equal(giveBlock(org({ projects: [project({ end_date: "2025-12-31" })], website: "" }), TODAY), null);
});

test("有許可、沒有官網：只列許可", () => {
  const b = giveBlock(org({ projects: [project({})], website: "" }), TODAY);
  assert.equal(b?.permits.length, 1);
  assert.equal(b?.website, null);
});

test("官網不是 http(s) 不做成按鈕", () => {
  assert.equal(giveBlock(org({ website: "javascript:alert(1)" }), TODAY), null);
  assert.equal(giveBlock(org({ website: "/orgs/1" }), TODAY), null);
});

test("有捐款頁（LK-268）：按鈕連捐款頁，不連官網", () => {
  const b = giveBlock(org({ donate_url: "https://example.org/donate/" }), TODAY);
  assert.equal(b?.website, "https://example.org/donate/");
});

test("捐款頁空白或不是 http(s)：退回官網", () => {
  assert.equal(giveBlock(org({ donate_url: "" }), TODAY)?.website, "https://example.org/");
  assert.equal(giveBlock(org({ donate_url: "javascript:alert(1)" }), TODAY)?.website, "https://example.org/");
});

test("沒有官網但有捐款頁：照樣放按鈕", () => {
  assert.equal(giveBlock(org({ website: "", donate_url: "https://example.org/donate/" }), TODAY)?.website, "https://example.org/donate/");
});

test("已解散、廢止或向法院辦理解散：不放官網捐款按鈕", () => {
  assert.equal(giveBlock(org({ status: "cancelled" }), TODAY), null);
  assert.equal(giveBlock(org({ court_dissolution: { posted_on: "2026-01-01" } }), TODAY), null);
  // 期間內的許可是政府資料，照列
  assert.equal(giveBlock(org({ status: "closed", projects: [project({})] }), TODAY)?.website, null);
});
