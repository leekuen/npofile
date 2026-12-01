// 組織頁給搜尋引擎與 AI 讀的文字（LK-79）：make test-web
import assert from "node:assert/strict";
import { test } from "node:test";

import { jsonLdString, orgJsonLd, orgMetaDescription, orgSummarySentence } from "./org-seo.ts";

const base = {
  ubn: "00969129",
  name: "財團法人測試基金會",
  city: "臺北市",
  org_type: "財團法人",
  status: "active" as const,
  status_label: "營運中",
  registered_address: "臺北市中正區某路 1 號",
  website: "https://example.org",
  mission: null,
  public_raised: { total: 1234567, permit: 1234567, crowdfunding: 0, crowdfunding_counted: 0 },
  grants: [{ amount: 1000 }, { amount: 2000 }] as never,
  penalty_count_5y: 0,
  penalty_major_count: 0,
  penalties: [] as never,
  updated_at: "2026-11-30T03:00:00+08:00",
};

test("摘要一句話講完募款、補助、裁罰、日期與來源", () => {
  assert.equal(
    orgSummarySentence(base),
    "財團法人測試基金會（統一編號 00969129，臺北市）：近 5 年公開募款 1,234,567 元，政府補助 3,000 元，近 5 年沒有重大或一般裁罰紀錄。資料截至民國 115/11/30，來源為衛福部公益勸募管理系統、財政部等政府公開資料。",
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

test("理念句結尾已有句號時不會變成「。。」（LK-148）", () => {
  const d = orgMetaDescription({ ...base, mission: { summary: "幫助學生自主學習。" } as never });
  assert.match(d, /^幫助學生自主學習。財團法人測試基金會/);
  assert.doesNotMatch(d, /。。/);
});
