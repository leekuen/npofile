// 組織頁首屏重點（LK-104）：make test-web
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  bigMoney,
  contributionShare,
  documentRun,
  filingLine,
  financeFigures,
  growthSentence,
  latestContributions,
  latestRaised,
  penaltyCategoryText,
  penaltyLevelText,
  penaltyNote,
  penaltySummary,
  projectGoals,
  raisedByYear,
  shownPenaltyCategories,
  statCells,
  statusBadges,
} from "./org-highlights.ts";

const TODAY = "2026-11-30";
// 徽章的舊測試不看「現在合法募款中」（LK-200）：拿一個所有許可都已結束的日子
const NO_PERMIT_DAY = "2099-01-01";

function project(o: Record<string, unknown>) {
  return {
    channel: "permit",
    target: 100,
    raised: 100,
    end_date: "2024-12-31",
    result_filed_on: null,
    result_late: false,
    ...o,
  } as never;
}

function fin(o: Record<string, unknown>) {
  return {
    year: 113,
    total_revenue: null,
    total_expenses: null,
    contributions: null,
    government_grants: null,
    program_expenses: null,
    total_assets: null,
    net_assets: null,
    ...o,
  } as never;
}

// 均一（/orgs/72818419，2026-11-30 正式站資料）
const junyi = {
  status: "active" as const,
  court_dissolution: null,
  levels: { results_due: 5, results_filed: 5 } as never,
  penalty_count_5y: 0,
  penalty_major_count: 0,
  penalties: [],
  public_raised: { total: 161303200, permit: 161303200, crowdfunding: 0, crowdfunding_counted: 0 },
  donation_trend: [
    { year: 111, permit: 17618123, crowdfunding: 0, grants: 0 },
    { year: 112, permit: 40259813, crowdfunding: 0, grants: 0 },
    { year: 113, permit: 44098690, crowdfunding: 0, grants: 0 },
    { year: 114, permit: 59326574, crowdfunding: 0, grants: 0 },
  ],
  projects: [
    project({ target: 15000000, raised: 16007615, end_date: null, result_filed_on: "2022-03-02" }),
    project({ target: 40000000, raised: 0, end_date: "2026-12-31" }),
    project({ target: 36000000, raised: 59326574, end_date: "2025-12-31", result_filed_on: "2026-01-30" }),
    project({ target: 36000000, raised: 44098690, end_date: "2024-12-31" }),
    project({ target: 25000000, raised: 40259813, end_date: "2023-12-31" }),
    project({ target: 14000000, raised: 17618123, end_date: "2022-12-31" }),
  ],
  documents: [114, 114, 113, 113, 112, 112, 111, 111].map((year, i) => ({ id: i, year })) as never,
  financials: [],
  grants: [],
  since_roc_year: 111,
  has_data: true,
};

test("均一：兩顆徽章、數字帶 3 格（募款、達成、年報）", () => {
  assert.deepEqual(
    statusBadges(junyi, NO_PERMIT_DAY).map((b) => b.text),
    ["近 5 年 5 次勸募成果都已備查", "本站查的 8 個行政裁罰來源沒有近 5 年重大或一般紀錄"],
  );
  assert.deepEqual(
    statusBadges(junyi, NO_PERMIT_DAY).map((b) => b.tone),
    ["ok", "ok"],
  );
  const cells = statCells(junyi, TODAY);
  assert.deepEqual(cells.map((c) => c.key), ["raised", "goals", "docs"]);
  assert.equal(cells[0].value, "1.61");
  assert.equal(cells[0].unit, "億元");
  assert.equal(cells[0].sub, "衛福部公益勸募・民國 111–114 年");
  assert.equal(cells[1].value, "5");
  assert.equal(cells[1].unit, "/ 5 案");
  assert.equal(cells[1].sub, "最高 165%・另 1 案進行中");
  assert.equal(cells[2].sub, "連續 4 年（民國 111–114 年）");
});

test("成長倍數：第一個有錢的年度到最新一年；下降或持平改寫募得金額", () => {
  assert.equal(growthSentence(raisedByYear(junyi)), "近 4 年募款成長 3.4 倍");
  assert.equal(
    growthSentence([
      { year: 112, amount: 500 },
      { year: 113, amount: 400 },
    ]),
    "民國 113 年募得 400 元",
  );
  assert.equal(growthSentence([{ year: 113, amount: 50000000 }]), "民國 113 年募得 5,000 萬元");
  assert.equal(growthSentence([]), null);
});

test("今年還沒過完：結論句與大數字用去年，不拿今年來比", () => {
  const org = { ...junyi, donation_trend: [...junyi.donation_trend, { year: 115, permit: 1850000, crowdfunding: 0, grants: 0 }] };
  const rows = raisedByYear(org);
  assert.equal(rows[rows.length - 1].partial, true);
  assert.equal(growthSentence(rows), "近 4 年募款成長 3.4 倍");
  assert.equal(latestRaised(rows)?.year, 114);
  assert.equal(statCells(org, TODAY)[0].spark?.length, 4);
  // 只有今年有錢：還是寫今年
  assert.equal(growthSentence([{ year: 115, amount: 50000, partial: true }]), "民國 115 年募得 5 萬元");
});

test("raisedByYear 從第一個有錢的年度起，中間的 0 年保留", () => {
  const rows = raisedByYear({
    since_roc_year: 109,
    donation_trend: [
      { year: 110, permit: 0, crowdfunding: 0, grants: 9 },
      { year: 111, permit: 0, crowdfunding: 5, grants: 0 },
      { year: 112, permit: 0, crowdfunding: 0, grants: 0 },
      { year: 113, permit: 10, crowdfunding: 0, grants: 0 },
    ],
  });
  assert.deepEqual(rows.map((r) => r.year), [111, 112, 113]);
});

// LK-183：沒資料的組織（正式站 9 成以上）查不到裁罰，不打綠勾、不寫成「沒有裁罰」
test("沒資料的組織：裁罰徽章灰色、寫查了幾個來源", () => {
  const empty = { ...junyi, has_data: false, projects: [], levels: { results_due: 0, results_filed: 0 } as never };
  assert.deepEqual(statusBadges(empty, NO_PERMIT_DAY), [
    { key: "penalty", text: "本站查的 8 個行政裁罰來源都沒有找到紀錄", tab: "penalties", tone: "neutral" },
  ]);
});

test("有逾期備查：不出備查徽章，紀錄卡寫 N 次中 M 次逾期備查", () => {
  const org = {
    ...junyi,
    projects: [project({ result_late: true }), project({})],
    levels: { results_due: 2, results_filed: 2 } as never,
  };
  assert.deepEqual(statusBadges(org, NO_PERMIT_DAY).map((b) => b.key), ["penalty"]);
  assert.deepEqual(filingLine(org), { ok: false, text: "2 次勸募成果中 1 次逾期備查" });
  const unfiled = { ...org, projects: [], levels: { results_due: 3, results_filed: 1 } as never };
  assert.deepEqual(filingLine(unfiled), { ok: false, text: "3 次勸募成果中 2 次還沒備查" });
  assert.equal(filingLine({ ...org, levels: { results_due: 0, results_filed: 0 } as never }), null);
});

test("有裁罰：沒有裁罰徽章、數字帶第一格是裁罰；有重大是深紅；非營運中不出徽章", () => {
  const penalties = [
    { category: "fundraising", shown: true, level: "major", content: "", level_note: "勸募許可被廢止" },
    { category: "labor", shown: true, level: "general", content: "勞基法第24條；延長工時未加給", level_note: "" },
    { category: "labor", shown: true, level: "general", content: "勞基法第38條；未給特休", level_note: "" },
  ] as never;
  const org = { ...junyi, penalty_count_5y: 3, penalty_major_count: 1, penalties };
  assert.deepEqual(statusBadges(org, NO_PERMIT_DAY).map((b) => b.key), ["filing"]);
  const cells = statCells(org, TODAY);
  assert.equal(cells[0].key, "penalty");
  assert.equal(cells[0].tone, "alert");
  assert.equal(cells[0].label, "裁罰紀錄"); // LK-352：重大不限年份，不寫「近 5 年」
  assert.equal(cells[0].value, "3");
  assert.equal(cells[0].sub, "重大 1 筆・一般 2 筆・勞動法令等 2 類");
  assert.equal(cells[0].note, undefined);
  assert.equal(statusBadges({ ...junyi, status: "dissolved" as never }, NO_PERMIT_DAY).length, 0);
  assert.equal(statusBadges({ ...junyi, court_dissolution: {} as never }, NO_PERMIT_DAY).length, 0);
});

test("只有一般 1 筆（家扶那一筆）：摘要寫等級與類型＋事由，但不上數字帶（LK-257）", () => {
  const penalties = [
    {
      category: "labor",
      shown: true,
      level: "general",
      level_note: "",
      content:
        "職業安全衛生法第37條第2項第3款暨職業安全衛生法第37條第2項；事業單位勞動場所發生災害之罹災人數在一人以上，且需住院治療之職業災害時，雇主應於8小時內通報勞動檢查機構。（職業災害罹災 1 人）",
    },
    { category: "environment", shown: false, level: "minor", level_note: "", content: "罰" },
  ] as never;
  const s = penaltySummary({ penalty_count_5y: 1, penalty_major_count: 0, penalties });
  assert.deepEqual(s, {
    tone: "general",
    title: "近 5 年裁罰",
    text: "一般 1 筆・勞動法令",
    note: "事業單位勞動場所發生災害之罹災人數在一人以上，且…",
  });
  const cells = statCells({ ...junyi, penalty_count_5y: 1, penalty_major_count: 0, penalties }, TODAY);
  assert.equal(cells.some((c) => c.key === "penalty"), false);
  assert.equal(cells[0].key, "raised");
  assert.equal(penaltySummary({ penalty_count_5y: 0, penalty_major_count: 0, penalties }), null);
});

test("裁罰標題（LK-352）：有重大不寫近 5 年，因為重大不限年份都會列；只有一般才寫", () => {
  const title = (count: number, major: number) =>
    penaltySummary({ penalty_count_5y: count, penalty_major_count: major, penalties: [] })?.title;
  assert.equal(title(1, 1), "裁罰紀錄");
  assert.equal(title(4, 1), "裁罰紀錄");
  assert.equal(title(3, 0), "近 5 年裁罰");
  assert.equal(title(0, 0), undefined);
});

test("事由摘要：重大的白話狀況優先；沒有「；」用整段；短的不加…、去掉句號", () => {
  assert.equal(penaltyNote({ level_note: "勸募許可被廢止", content: "法條；別的" }), "勸募許可被廢止");
  assert.equal(penaltyNote({ level_note: "", content: "處該會新臺幣2萬元罰鍰" }), "處該會新臺幣2萬元罰鍰");
  assert.equal(penaltyNote({ level_note: "", content: "勞動基準法第38條；未依規定給予特別休假。" }), "未依規定給予特別休假");
  assert.equal(penaltyNote({ level_note: "", content: "法；" + "字".repeat(24) }), "字".repeat(24));
  assert.equal(penaltyNote({ level_note: "", content: "法；" + "字".repeat(25) }), `${"字".repeat(24)}…`);
});

test("類型：筆數多的在前，同筆數照固定順序；收起來的不算；兩類以上寫「等 N 類」", () => {
  const cats = shownPenaltyCategories([
    { category: "environment", shown: true },
    { category: "fundraising", shown: true },
    { category: "fundraising", shown: true },
    { category: "labor", shown: true },
    { category: "labor", shown: true },
    { category: "procurement", shown: false },
  ]);
  assert.deepEqual(cats, ["labor", "fundraising", "environment"]);
  assert.equal(penaltyCategoryText(cats), "勞動法令等 3 類");
  assert.equal(penaltyCategoryText(["procurement"]), "政府採購停權");
  assert.equal(penaltyCategoryText([]), "");
  assert.equal(penaltyLevelText(2, 2), "重大 2 筆");
  assert.equal(penaltyLevelText(3, 0), "一般 3 筆");
});

test("數字帶最多 4 格，補助排最後被擠掉；完全沒資料就是空的", () => {
  const org = { ...junyi, penalty_count_5y: 1, penalty_major_count: 1, grants: [{ amount: 1000 }] as never };
  assert.deepEqual(statCells(org, TODAY).map((c) => c.key), ["penalty", "raised", "goals", "docs"]);
  const empty = {
    ...junyi,
    public_raised: { total: 0, permit: 0, crowdfunding: 0, crowdfunding_counted: 0 },
    donation_trend: [],
    projects: [],
    documents: [],
  };
  assert.deepEqual(statCells(empty, TODAY), []);
  assert.deepEqual(statCells({ ...empty, grants: [{ amount: 25000 }] as never }, TODAY)[0].value, "3");
});

test("達成目標：沒有目標的、群眾集資、進行中的不算進分母", () => {
  const g = projectGoals(
    {
      projects: [
        project({ target: 0 }),
        project({ channel: "crowdfunding" }),
        project({ target: 100, raised: 50 }),
        project({ end_date: "2027-01-01" }),
      ],
    },
    TODAY,
  );
  assert.equal(g.total, 1);
  assert.equal(g.met, 0);
  assert.equal(g.running.length, 1);
});

test("財務卡：最近一年都空就往前找有總收入的年度；都沒有就顯示有數字的項目，不出現 —", () => {
  const a = financeFigures([fin({ year: 114 }), fin({ year: 113, total_revenue: 90, total_expenses: 80 })]);
  assert.deepEqual(a, { year: 113, items: [{ label: "總收入", value: 90 }, { label: "總支出", value: 80 }] });
  const b = financeFigures([fin({ year: 114, contributions: 70 }), fin({ year: 113 })]);
  assert.deepEqual(b, { year: 114, items: [{ label: "捐款收入", value: 70 }] });
  const c = financeFigures([fin({ year: 113, total_revenue: 90 })]);
  assert.deepEqual(c?.items, [{ label: "總收入", value: 90 }]);
  assert.equal(financeFigures([fin({})]), null);
});

test("財報捐款收入（LK-168）：取年度最新、捐款收入 > 0 的一筆；null 與 0 跳過；都沒有回 null", () => {
  const list = [fin({ year: 112, contributions: 30 }), fin({ year: 114, contributions: null }), fin({ year: 113, contributions: 0 }), fin({ year: 111, contributions: 50 })];
  assert.equal(latestContributions(list)?.year, 112);
  assert.equal(latestContributions([fin({ year: 114 })]), null);
  assert.equal(latestContributions([]), null);
});

test("捐款佔收入：同一年度兩個都有才算", () => {
  assert.deepEqual(
    contributionShare([fin({ year: 114, contributions: 5 }), fin({ year: 113, contributions: 99, total_revenue: 100 })]),
    { year: 113, pct: 99 },
  );
  assert.equal(contributionShare([fin({ year: 114, contributions: 5 })]), null);
});

test("年報連續年數：從最新年度往回數，中斷就停", () => {
  const d = documentRun({ documents: [{ year: 114 }, { year: 113 }, { year: 111 }] as never });
  assert.equal(d.run, 2);
  assert.equal(d.runFrom, 113);
});

test("bigMoney：億取到小數 2 位、萬取整數", () => {
  assert.deepEqual(bigMoney(161303200), { value: "1.61", unit: "億元" });
  assert.deepEqual(bigMoney(200000000), { value: "2", unit: "億元" });
  assert.deepEqual(bigMoney(59326574), { value: "5,933", unit: "萬元" });
  assert.deepEqual(bigMoney(500), { value: "500", unit: "元" });
});

test("LK-200：期間內有勸募許可 → 第一顆徽章「現在合法募款中・N 案」，連到頁面下方捐款區", () => {
  const org = {
    ...junyi,
    projects: [

      project({ start_date: "2026-05-01", end_date: "2027-04-30" }),
      project({ start_date: "2026-09-01", end_date: "2027-08-31" }),
      project({ start_date: "2027-01-01", end_date: "2027-12-31" }), // 還沒開始，不算
    ],
  };
  const b = statusBadges(org, TODAY);
  assert.equal(b[0].key, "permit");
  assert.equal(b[0].text, "現在合法募款中・2 案");
  assert.equal(b[0].href, "#give");
  assert.equal(statusBadges({ ...org, status: "dissolved" } as never, TODAY).length, 0);
});
