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
  latestRaised,
  projectGoals,
  raisedByYear,
  statCells,
  statusBadges,
} from "./org-highlights.ts";

const TODAY = "2026-11-30";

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
};

test("均一：兩顆徽章、數字帶 3 格（募款、達成、年報）", () => {
  assert.deepEqual(
    statusBadges(junyi).map((b) => b.text),
    ["近 5 年 5 次勸募成果都已備查", "近 5 年沒有重大或一般裁罰"],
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

test("有逾期備查：不出備查徽章，紀錄卡寫 N 次中 M 次逾期備查", () => {
  const org = {
    ...junyi,
    projects: [project({ result_late: true }), project({})],
    levels: { results_due: 2, results_filed: 2 } as never,
  };
  assert.deepEqual(statusBadges(org).map((b) => b.key), ["penalty"]);
  assert.deepEqual(filingLine(org), { ok: false, text: "2 次勸募成果中 1 次逾期備查" });
  const unfiled = { ...org, projects: [], levels: { results_due: 3, results_filed: 1 } as never };
  assert.deepEqual(filingLine(unfiled), { ok: false, text: "3 次勸募成果中 2 次還沒備查" });
  assert.equal(filingLine({ ...org, levels: { results_due: 0, results_filed: 0 } as never }), null);
});

test("有裁罰：沒有裁罰徽章、數字帶第一格是紅色裁罰；非營運中不出徽章", () => {
  const org = { ...junyi, penalty_count_5y: 3, penalty_major_count: 1 };
  assert.deepEqual(statusBadges(org).map((b) => b.key), ["filing"]);
  const cells = statCells(org, TODAY);
  assert.equal(cells[0].key, "penalty");
  assert.equal(cells[0].alert, true);
  assert.equal(cells[0].sub, "其中重大 1 筆");
  assert.equal(statusBadges({ ...junyi, status: "dissolved" as never }).length, 0);
  assert.equal(statusBadges({ ...junyi, court_dissolution: {} as never }).length, 0);
});

test("數字帶最多 4 格，補助排最後被擠掉；完全沒資料就是空的", () => {
  const org = { ...junyi, penalty_count_5y: 1, grants: [{ amount: 1000 }] as never };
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
