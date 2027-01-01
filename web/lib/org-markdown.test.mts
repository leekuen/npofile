// 組織頁 Markdown 版（LK-148）：make test-web
import assert from "node:assert/strict";
import { test } from "node:test";

import { orgMarkdown } from "./org-markdown.ts";

const org = {
  ubn: "00969129",
  name: "財團法人測試基金會",
  city: "臺北市",
  org_type: "財團法人",
  status: "active" as const,
  status_label: "營運中",
  registered_address: "臺北市中正區某路 1 號",
  website: "https://example.org",
  mission: { summary: "陪伴街友｜自立生活。", intro: [] } as never,
  public_raised: { total: 3000, permit: 2000, crowdfunding: 1000, crowdfunding_counted: 1000 },
  grants: [{ year: 114, agency: "衛福部", purpose: "安置", amount: 500 }] as never,
  penalty_count_5y: 1,
  penalty_major_count: 0,
  penalties: [
    { shown: true, level: "general", category: "labor", decided_on: "2025-02-03", authority: "臺北市勞動局", reason: "延長工時", level_note: "", law: "", fine_text: "2 萬元" },
    { shown: false, level: "minor", category: "labor", decided_on: "2025-01-01", authority: "勞保局", reason: "滯納金", level_note: "", law: "", fine_text: "" },
  ] as never,
  updated_at: "2026-11-30T03:00:00+08:00",
  levels: { level: 3, name: "金", max_level: 4 } as never,
  annual_records: [{ year: 113, raised: 2000, target: 5000, source_name: "衛福部" }] as never,
  financials: [] as never,
  corporate_donors: [{ name: "甲公司", kind_label: "企業", total: 900, count: 2 }] as never,
  categories: { fields: [{ code: "welfare", label: "社會福利", subs: [] }], targets: [] } as never,
  since_roc_year: 111,
  has_data: true,
};

test("Markdown 版有標題、摘要、各節表格與引用建議", () => {
  const md = orgMarkdown(org, "https://npofile.example/orgs/00969129");
  assert.match(md, /^# 財團法人測試基金會（統一編號 00969129）\n/);
  assert.match(md, /- 揭露層級：3 級（金；滿分 4 級/);
  assert.match(md, /\| 民國 113 年 \| 2,000 元 \| 5,000 元 \| 衛福部 \|/);
  assert.match(md, /\| 甲公司 \| 企業 \| 900 元 \| 2 \|/);
  assert.match(md, /延長工時/);
  assert.doesNotMatch(md, /滯納金/, "輕微、不直接顯示的裁罰不列");
  assert.match(md, /一般裁罰（輕微的行政手續類不列；不含刑事案件與法院判決）：/, "有裁罰的也寫範圍（LK-348）");
  assert.match(md, /陪伴街友｜自立生活。/);
  assert.match(md, /引用建議：「財團法人測試基金會，非營利檔案 NPOFile，資料截至民國 115\/11\/30，https:\/\/npofile.example\/orgs\/00969129」/);
});

test("名稱被遮住的只寫筆數與合計（LK-332），沒有就不出現", () => {
  const url = "https://npofile.example/orgs/00969129";
  const masked = { count: 1234, amount: 56000 };
  assert.match(
    orgMarkdown({ ...org, masked_donations: masked }, url),
    /\| 甲公司 \| 企業 \| 900 元 \| 2 \|\n\n另有名稱被遮住的企業與團體捐款 1,234 筆，合計 56,000 元。\n/,
  );
  assert.match(
    orgMarkdown({ ...org, corporate_donors: [], masked_donations: masked }, url),
    /## 公開的企業與團體捐款人（近 5 年）\n\n清冊上的企業或團體名稱都被遮住：1,234 筆，合計 56,000 元。\n/,
  );
  assert.match(orgMarkdown({ ...org, masked_donations: { count: 2, amount: 0 } }, url), /捐款 2 筆。/, "金額是範圍的不寫合計");
  for (const none of [null, undefined]) assert.doesNotMatch(orgMarkdown({ ...org, masked_donations: none }, url), /遮住/);
});

test("沒有裁罰時寫一句話", () => {
  const md = orgMarkdown({ ...org, penalty_count_5y: 0, penalties: [] as never }, "https://x/orgs/00969129");
  assert.match(md, /## 裁罰紀錄\n\n本站查的 7 個行政裁罰來源沒有近 5 年重大或一般紀錄（不含刑事案件與法院判決；查了哪些來源見\[資料從哪來\]\(https:\/\/x\/about#sources\)）。/);
  // LK-183：沒資料的組織
  const empty = orgMarkdown({ ...org, has_data: false, penalty_count_5y: 0, penalties: [] as never }, "https://x/orgs/00969129");
  assert.match(empty, /## 裁罰紀錄\n\n本站查的 7 個行政裁罰來源都沒有找到紀錄（不含刑事案件與法院判決；/);
});

test("有簡稱時基本資料多一行「又稱」（LK-302），沒有就不出現", () => {
  const url = "https://npofile.example/orgs/00969129";
  assert.match(orgMarkdown({ ...org, aliases: ["測試", "測試基金會"] }, url), /\n- 又稱：測試、測試基金會\n/);
  assert.doesNotMatch(orgMarkdown(org, url), /又稱/);
});

test("政府機關給的錢在捐款人表下面交代一行（LK-335），沒有就不出現", () => {
  const url = "https://npofile.example/orgs/00969129";
  const line = "另有政府機關 1,234 筆，合計 5,678 元，不算捐款人，所以不列在排行裡。";
  const agency_donations = { count: 1234, amount: 5678 };
  assert.ok(orgMarkdown({ ...org, agency_donations }, url).includes(`| 甲公司 | 企業 | 900 元 | 2 |\n\n${line}`));
  assert.ok(orgMarkdown({ ...org, agency_donations, corporate_donors: [] as never }, url).includes(`清冊上沒有企業或團體捐款人。${line}`));
  for (const none of [null, undefined]) {
    assert.doesNotMatch(orgMarkdown({ ...org, agency_donations: none }, url), /政府機關/);
  }
});

test("機關與遮名同時有（LK-332、LK-335）：兩句都在，標題只出現一次", () => {
  const url = "https://npofile.example/orgs/00969129";
  const both = { agency_donations: { count: 2, amount: 300 }, masked_donations: { count: 3, amount: 400 } };
  for (const corporate_donors of [org.corporate_donors, [] as never]) {
    const md = orgMarkdown({ ...org, ...both, corporate_donors }, url);
    assert.equal(md.split("## 公開的企業與團體捐款人").length, 2);
    assert.match(md, /另有政府機關 2 筆，合計 300 元/);
    assert.match(md, /名稱(都)?被遮住.*3 筆，合計 400 元/);
  }
});
