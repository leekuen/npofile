// 組織頁給搜尋引擎與 AI 讀的文字（LK-79）：make test-web
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { test } from "node:test";

import { jsonLdString, orgCitation, orgFaq, orgJsonLd, orgMetaDescription, orgSummarySentence, orgTitle } from "./org-seo.ts";

const base = {
  ubn: "00969129",
  name: "財團法人測試基金會",
  city: "臺北市",
  org_type: "財團法人",
  status: "active" as const,
  status_label: "營運中",
  registered_address: "臺北市中正區某路 1 號",
  website: "https://example.org",
  wikidata_qid: "",
  mission: null,
  public_raised: { total: 1234567, permit: 1234567, crowdfunding: 0, crowdfunding_counted: 0 },
  grants: [{ amount: 1000 }, { amount: 2000 }] as never,
  penalty_count_5y: 0,
  penalty_major_count: 0,
  penalties: [] as never,
  updated_at: "2026-11-30T03:00:00+08:00",
  has_data: true,
};

test("摘要一句話講完募款、補助、裁罰、日期與來源", () => {
  assert.equal(
    orgSummarySentence(base),
    "財團法人測試基金會（統一編號 00969129，臺北市）：近 5 年公開募款 1,234,567 元，政府補助 3,000 元，本站查的 7 個行政裁罰來源沒有近 5 年重大或一般紀錄。資料截至民國 115/11/30，來源為衛福部公益勸募管理系統、財政部等政府公開資料。",
  );
});

test("沒資料、有裁罰、已解散的寫法", () => {
  const s = orgSummarySentence({
    ...base,
    city: "",
    status: "closed",
    status_label: "已解散",
    public_raised: { ...base.public_raised, total: 0 },
    grants: [],
    penalty_count_5y: 3,
    penalty_major_count: 1,
    penalties: [
      { category: "fundraising", shown: true },
      { category: "labor", shown: true },
      { category: "labor", shown: true },
      { category: "environment", shown: false },
    ] as never,
  });
  assert.match(s, /^財團法人測試基金會（統一編號 00969129）：目前狀態為「已解散」；近 5 年沒有公開募款紀錄，裁罰紀錄重大 1 筆・一般 2 筆（勞動法令等 2 類）。/);
  assert.doesNotMatch(s, /政府補助/);
});

test("裁罰寫出等級與類型（LK-143）：只有一般才寫近 5 年，重大不限年份", () => {
  const labor = [{ category: "labor", shown: true }] as never;
  assert.match(
    orgSummarySentence({ ...base, penalty_count_5y: 1, penalties: labor }),
    /，近 5 年裁罰紀錄一般 1 筆（勞動法令）。/,
  );
  assert.match(
    orgSummarySentence({ ...base, penalty_count_5y: 2, penalty_major_count: 2, penalties: [] as never }),
    /，裁罰紀錄重大 2 筆。/,
  );
});

test("description 太長會截斷", () => {
  const d = orgMetaDescription({ ...base, mission: { summary: "很".repeat(200) } as never });
  assert.equal(d.length, 160);
  assert.ok(d.endsWith("…"));
});

test("JSON-LD 帶統編與地址，字串化時擋掉 </script>", () => {
  const ld = orgJsonLd({ ...base, name: "</script><b>x" }, "https://npofile.example/orgs/00969129");
  assert.equal(ld["@type"], "NGO");
  assert.equal(ld.taxID, "00969129");
  assert.deepEqual(ld.sameAs, ["https://example.org"]);
  assert.doesNotMatch(jsonLdString(ld), /<\/script>/);
});

test("JSON-LD sameAs：有 Wikidata 對照就加在官網後面，沒官網也照加（LK-238）", () => {
  const url = "https://npofile.example/orgs/00969129";
  assert.deepEqual(orgJsonLd({ ...base, wikidata_qid: "Q717899" }, url).sameAs, [
    "https://example.org",
    "https://www.wikidata.org/wiki/Q717899",
  ]);
  assert.deepEqual(orgJsonLd({ ...base, website: "", wikidata_qid: "Q717899" }, url).sameAs, [
    "https://www.wikidata.org/wiki/Q717899",
  ]);
  // 兩樣都沒有：不出現 sameAs（跟改之前一樣）
  assert.equal("sameAs" in orgJsonLd({ ...base, website: "" }, url), false);
});

test("理念句結尾已有句號時不會變成「。。」（LK-148）", () => {
  const d = orgMetaDescription({ ...base, mission: { summary: "幫助學生自主學習。" } as never });
  assert.match(d, /^幫助學生自主學習。財團法人測試基金會/);
  assert.doesNotMatch(d, /。。/);
});

// ── 常見問答（LK-162）──────────────────────────────────────────────
const silver = {
  level: 2,
  medal: "銀",
  name: "活動可查",
  max_level: 4,
  active: true,
  layers: [{ met: true }, { met: true }, { met: false }, { met: false }],
};
const faqBase = { ...base, since_roc_year: 111, levels: silver as never };
const answers = (o: Parameters<typeof orgFaq>[0]) => orgFaq(o).map((f) => f.a);

test("常見問答：四題，答案口徑同摘要句", () => {
  const faq = orgFaq(faqBase);
  assert.deepEqual(
    faq.map((f) => f.q),
    [
      "財團法人測試基金會有被裁罰過嗎？",
      "財團法人測試基金會近 5 年募了多少錢？",
      "財團法人測試基金會的揭露層級是幾級？",
      "財團法人測試基金會的統一編號是多少？",
    ],
  );
  assert.deepEqual(answers(faqBase), [
    "財團法人測試基金會：本站查的 7 個行政裁罰來源沒有近 5 年重大或一般紀錄（輕微的行政手續類不列）。刑事案件、法院判決與本站沒有收錄的機關公告不在內，查了哪些來源見本站「資料從哪來」。",
    "近 5 年（民國 111 年起）公開募款實募 1,234,567 元；同期政府補助 3,000 元。這裡只算衛福部與臺北市社會局許可的公益勸募、群眾集資等公開募款紀錄；定期定額、會員、企業等不必申請勸募許可的捐款不在內，實際捐款可能更多，可參考財報的捐款收入。",
    "財團法人測試基金會的揭露層級是銀級（活動可查），4 層已達 2 層。層級只代表公開了多少資料，不代表本站背書或評價。",
    "財團法人測試基金會的統一編號是 00969129，屬於財團法人、位在臺北市。",
  ]);
});

test("常見問答：有裁罰、沒募款、資料不足、已解散", () => {
  const [penalty, raised] = answers({
    ...faqBase,
    public_raised: { ...base.public_raised, total: 0 },
    grants: [],
    penalty_count_5y: 1,
    penalties: [{ category: "labor", shown: true }] as never,
  });
  assert.equal(penalty, "有，近 5 年裁罰紀錄一般 1 筆（勞動法令）。處分日期、機關與事由列在本頁「受裁罰紀錄」。");
  assert.match(raised, /^近 5 年（民國 111 年起）沒有公開募款紀錄。這裡只算/);

  // LK-183：沒資料的組織不寫成沒有裁罰
  const [empty] = answers({ ...faqBase, has_data: false });
  assert.equal(empty, "財團法人測試基金會：本站查的 7 個行政裁罰來源都沒有找到紀錄。刑事案件、法院判決與本站沒有收錄的機關公告不在內，查了哪些來源見本站「資料從哪來」。");

  const unrated = answers({ ...faqBase, levels: { ...silver, level: 0, medal: "未分級", name: "資料不足" } as never });
  assert.match(unrated[2], /^財團法人測試基金會的揭露層級目前是資料不足（還沒到銅級）。/);

  const closed = answers({
    ...faqBase,
    city: "",
    org_type: "",
    status: "closed",
    status_label: "已解散",
    levels: { ...silver, active: false } as never,
  });
  assert.equal(closed[2], "財團法人測試基金會目前狀態為「已解散」，不分揭露層級。");
  assert.equal(closed[3], "財團法人測試基金會的統一編號是 00969129，目前狀態為「已解散」。");
});

test("引用本頁（LK-164）：名稱、站名、民國日期、網址", () => {
  assert.equal(
    orgCitation(base, "https://npofile.com/orgs/00969129"),
    "財團法人測試基金會，非營利檔案 NPOFile，資料截至民國 115/11/30，https://npofile.com/orgs/00969129",
  );
});

// LK-176：公開 API v1 的摘要是後端算的（server/orgs/api_v1/summary.py），兩邊讀同一份案例檔，寫法不一致就紅
test("摘要跟後端 API v1 同一套寫法（共用案例檔）", () => {
  const file = new URL("../../server/orgs/tests/fixtures/org_summary_cases.json", import.meta.url);
  if (!existsSync(file)) return; // 只有前台原始碼時（例：前台映像檔）略過
  const cases = JSON.parse(readFileSync(file, "utf-8")) as { name: string; org: never; expected: string }[];
  assert.ok(cases.length >= 5);
  for (const c of cases) assert.equal(orgSummarySentence(c.org), c.expected, c.name);
});

// ── 常用簡稱與最近裁罰（LK-302）──────────────────────────────────────
test("有簡稱：標題、問句、統編答案、description、JSON-LD alternateName 都帶上；沒簡稱完全不變", () => {
  const withAlias = { ...faqBase, aliases: ["測試", "測試基金會", "測基", "第四個"] };
  assert.equal(orgTitle(withAlias), "財團法人測試基金會（測試，00969129）募款、捐款與裁罰紀錄");
  assert.equal(orgTitle(faqBase), "財團法人測試基金會（00969129）募款、捐款與裁罰紀錄");
  const faq = orgFaq(withAlias);
  assert.equal(faq[0].q, "財團法人測試基金會（測試）有被裁罰過嗎？");
  assert.equal(faq[1].q, "財團法人測試基金會（測試）近 5 年募了多少錢？");
  assert.equal(faq[2].q, "財團法人測試基金會的揭露層級是幾級？");
  assert.equal(faq[3].a, "財團法人測試基金會（又稱測試、測試基金會、測基）的統一編號是 00969129，屬於財團法人、位在臺北市。");
  assert.match(orgMetaDescription(withAlias), /^測試、測試基金會：財團法人測試基金會（統一編號/);
  assert.deepEqual(orgJsonLd(withAlias, "https://npofile.com/orgs/00969129").alternateName, ["測試", "測試基金會", "測基", "第四個"]);
  // 空陣列＝沒有簡稱
  assert.deepEqual(orgFaq({ ...faqBase, aliases: [] }), orgFaq(faqBase));
  assert.equal(orgJsonLd({ ...base, aliases: [] }, "https://npofile.com/orgs/00969129").alternateName, undefined);
  // 摘要句不帶簡稱（跟後端 API v1 同一套寫法）
  assert.equal(orgSummarySentence(withAlias), orgSummarySentence(base));
});

test("有被裁罰過嗎：列最近 2 筆的日期、機關、事由，其餘筆數指回本頁；不完整的紀錄不列", () => {
  const p = (decided_on: string | null, authority: string, content: string, shown = true) => ({
    category: "labor",
    shown,
    decided_on,
    authority,
    content,
    level_note: "",
  });
  const penalties = [
    p("2024-03-01", "臺北市政府勞動局", "勞動基準法第24條；延長工時未依法給付加班費"),
    p("2025-06-10", "新北市政府勞工局", "勞動基準法第32條；延長工時超過上限"),
    p("2023-01-05", "臺中市政府勞工局", "勞動基準法第30條；未置備出勤紀錄"),
    p("2010-01-05", "臺中市政府勞工局", "很久以前的一般紀錄", false),
    p(null, "某機關", "沒有日期"),
  ];
  const [a] = answers({ ...faqBase, penalty_count_5y: 4, penalties: penalties as never });
  assert.equal(
    a,
    "有，近 5 年裁罰紀錄一般 4 筆（勞動法令）。最近 2 筆：民國 114/06/10 新北市政府勞工局（延長工時超過上限）；民國 113/03/01 臺北市政府勞動局（延長工時未依法給付加班費）。其餘 2 筆與處分內容列在本頁「受裁罰紀錄」。",
  );
  const [one] = answers({ ...faqBase, penalty_count_5y: 1, penalties: [penalties[0]] as never });
  assert.equal(one, "有，近 5 年裁罰紀錄一般 1 筆（勞動法令）。最近一筆：民國 113/03/01 臺北市政府勞動局（延長工時未依法給付加班費）。處分內容列在本頁「受裁罰紀錄」。");
});
