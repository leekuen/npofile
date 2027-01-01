// 組織頁首屏的重點（LK-104）：狀態徽章、深色數字帶、總覽卡片的結論句。
// 只陳述數字、不用評價詞，全部由程式依規則組句（票〈數字口徑〉），不用 AI。
import { formatCompact, formatMoney, formatNumber } from "./format.ts";
import { activePermits, GIVE_ID, taipeiTodayIso } from "./give.ts";
import { PENALTY_CATEGORIES, type PenaltyCategory } from "./penalty-levels.ts";
import { noPenaltyText } from "./sources.ts";
import type { FinancialYear, OrgDetail, Penalty, Project } from "./types.ts";

type Org = Pick<
  OrgDetail,
  | "status"
  | "levels"
  | "projects"
  | "penalty_count_5y"
  | "penalty_major_count"
  | "penalties"
  | "public_raised"
  | "donation_trend"
  | "documents"
  | "financials"
  | "grants"
  | "court_dissolution"
  | "since_roc_year"
  | "has_data"
>;

const todayIso = () => new Date().toISOString().slice(0, 10);

/** 億／萬的大數字：拆成數字與單位，數字帶與主卡放大數字、單位小字 */
export function bigMoney(v: number): { value: string; unit: string } {
  if (v >= 1e8) return { value: (v / 1e8).toFixed(2).replace(/\.?0+$/, ""), unit: "億元" };
  if (v >= 1e4) return { value: Math.round(v / 1e4).toLocaleString("zh-TW"), unit: "萬元" };
  return { value: v.toLocaleString("zh-TW"), unit: "元" };
}

/** 民國年區間：111–114；只有一年就寫一年 */
export function yearRange(years: number[]): string {
  if (!years.length) return "";
  const lo = Math.min(...years);
  const hi = Math.max(...years);
  return lo === hi ? `${lo}` : `${lo}–${hi}`;
}

// ── 備查（條件確認第 1 條）────────────────────────────────────────────
/** 成果備查：到期的衛福部勸募活動（後端 levels.results_due，與揭露層級同一口徑）與其中已備查、逾期的次數 */
export function filingFacts(org: Pick<Org, "levels" | "projects">) {
  const due = org.levels.results_due;
  const filed = org.levels.results_filed;
  const late = org.projects.filter((p) => p.channel === "permit" && p.result_late).length;
  return { due, filed, late, unfiled: Math.max(0, due - filed) };
}

export type StatusBadge = {
  key: "permit" | "filing" | "penalty";
  text: string;
  tab: string;
  /** 有就連這裡（同頁錨點），不連分頁 */
  href?: string;
  /** ok＝綠色 ✓；neutral＝灰色、不打勾（LK-183：沒資料的組織查不到裁罰，不當成好消息） */
  tone: "ok" | "neutral";
};

/** 頁首徽章（只放「全部都準時」這種可驗證的事實；負面事實不上頁首） */
export function statusBadges(org: Org, today = taipeiTodayIso()): StatusBadge[] {
  if (org.status !== "active" || org.court_dissolution) return [];
  const out: StatusBadge[] = [];
  // 現在合法募款中（LK-200）：首屏只放這顆徽章，許可文號與去官網捐款在頁面下方的捐款區（#give）
  const permits = activePermits(org.projects, today);
  if (permits.length) {
    out.push({ key: "permit", text: `現在合法募款中・${formatNumber(permits.length)} 案`, tab: "projects", href: `#${GIVE_ID}`, tone: "ok" });
  }
  const f = filingFacts(org);
  if (f.due > 0 && f.unfiled === 0 && f.late === 0) {
    out.push({ key: "filing", text: `近 5 年 ${formatNumber(f.due)} 次勸募成果都已備查`, tab: "projects", tone: "ok" });
  }
  if (org.penalty_count_5y === 0) {
    out.push({ key: "penalty", text: noPenaltyText(org.has_data), tab: "penalties", tone: org.has_data ? "ok" : "neutral" });
  }
  return out;
}

/** 紀錄卡的備查那一行：全部準時／N 次中 M 次逾期備查（＋還沒備查的另寫） */
export function filingLine(org: Pick<Org, "levels" | "projects">): { ok: boolean; text: string } | null {
  const f = filingFacts(org);
  if (f.due === 0) return null;
  if (f.unfiled === 0 && f.late === 0) {
    return { ok: true, text: `${formatNumber(f.due)} 次勸募成果都已向衛福部備查` };
  }
  const parts = [];
  if (f.late > 0) parts.push(`${formatNumber(f.late)} 次逾期備查`);
  if (f.unfiled > 0) parts.push(`${formatNumber(f.unfiled)} 次還沒備查`);
  return { ok: false, text: `${formatNumber(f.due)} 次勸募成果中 ${parts.join("、")}` };
}

// ── 勸募案達成目標 ─────────────────────────────────────────────────────
function ended(p: Project, today: string) {
  return Boolean(p.result_filed_on) || (p.end_date !== null && p.end_date < today);
}

/** 衛福部勸募案：有目標且已到期（期滿或已成果備查）的為分母，實募 ≥ 目標的為分子；進行中另計 */
export function projectGoals(org: Pick<Org, "projects">, today = todayIso()) {
  const permits = org.projects.filter((p) => p.channel === "permit" && (p.target ?? 0) > 0);
  const done = permits
    .filter((p) => ended(p, today))
    .map((p) => ({ p, rate: Math.round(((p.raised ?? 0) / (p.target as number)) * 100) }))
    .sort((a, b) => (b.p.end_date ?? "").localeCompare(a.p.end_date ?? ""));
  const running = permits.filter((p) => !ended(p, today) && p.end_date !== null);
  const met = done.filter((d) => (d.p.raised ?? 0) >= (d.p.target as number)).length;
  const maxRate = done.length ? Math.max(...done.map((d) => d.rate)) : null;
  return { total: done.length, met, maxRate, recent: done.slice(0, 3), running };
}

export function projectsSentence(g: ReturnType<typeof projectGoals>): string | null {
  if (!g.total) return null;
  if (g.met === g.total) return `${formatNumber(g.total)} 個勸募案全部達成目標`;
  return `${formatNumber(g.total)} 個勸募案中 ${formatNumber(g.met)} 個達成目標`;
}

// ── 錢從哪來（主卡）─────────────────────────────────────────────────────
type RaisedRow = { year: number; amount: number; permit: number; partial: boolean };

/** 財報上最近一年的捐款收入（LK-168）：年度最新、捐款收入 > 0 的那一筆；沒有回 null。
 * 只拿來跟公開募款並列，不相加（財報是全部捐款、含勸募所得，年度口徑也不同） */
export function latestContributions(financials: FinancialYear[]): FinancialYear | null {
  return [...financials].sort((a, b) => b.year - a.year).find((f) => (f.contributions ?? 0) > 0) ?? null;
}

/** 每年公開募款（勸募＋群眾集資），從第一個有錢的年度起。
 * partial＝今年（近 5 年的最後一年，跟趨勢圖同一個 partialYear）：還沒過完，數字會再長 */
export function raisedByYear(org: Pick<Org, "donation_trend" | "since_roc_year">): RaisedRow[] {
  const partialYear = org.since_roc_year + 4;
  const rows = (org.donation_trend ?? []).map((r) => ({
    year: r.year,
    amount: r.permit + r.crowdfunding,
    permit: r.permit,
    partial: r.year === partialYear,
  }));
  const first = rows.findIndex((r) => r.amount > 0);
  return first < 0 ? [] : rows.slice(first);
}

/** 結論句與大數字用的年度：有過完的年度就不拿今年（還沒過完）來比 */
function settled<T extends { amount: number; partial?: boolean }>(rows: T[]): T[] {
  const funded = rows.filter((r) => r.amount > 0);
  const done = funded.filter((r) => !r.partial);
  return done.length ? done : funded;
}

/** 主卡的結論句：第一個有錢的年度 → 最新有錢的（過完的）年度；有成長才寫倍數 */
export function growthSentence(rows: { year: number; amount: number; partial?: boolean }[]): string | null {
  const funded = settled(rows);
  if (!funded.length) return null;
  const first = funded[0];
  const last = funded[funded.length - 1];
  const ratio = last.amount / first.amount;
  if (funded.length >= 2 && ratio >= 1.05) {
    return `近 ${last.year - first.year + 1} 年募款成長 ${ratio.toFixed(1)} 倍`;
  }
  return `民國 ${last.year} 年募得 ${formatCompact(last.amount)}${last.amount >= 1e4 ? "" : " "}元`;
}

// ── 錢怎麼用（財務卡，條件確認第 2 條）──────────────────────────────────
const ITEM_LABELS: [keyof FinancialYear, string][] = [
  ["total_revenue", "總收入"],
  ["total_expenses", "總支出"],
  ["contributions", "捐款收入"],
  ["government_grants", "政府補助收入"],
  ["program_expenses", "業務支出"],
  ["total_assets", "年底總資產"],
  ["net_assets", "年底淨資產"],
];

/** 財務卡要顯示的數字：最近有總收入的年度（收入＋支出）；都沒有總收入時，最近一年有數字的項目（最多 2 項）。不出現「—」 */
export function financeFigures(financials: FinancialYear[]) {
  const years = [...financials].sort((a, b) => b.year - a.year);
  const withRevenue = years.find((f) => f.total_revenue !== null);
  if (withRevenue) {
    const items = [{ label: "總收入", value: withRevenue.total_revenue as number }];
    if (withRevenue.total_expenses !== null) items.push({ label: "總支出", value: withRevenue.total_expenses });
    return { year: withRevenue.year, items };
  }
  for (const f of years) {
    const items = ITEM_LABELS.filter(([k]) => typeof f[k] === "number").map(([k, label]) => ({ label, value: f[k] as number }));
    if (items.length) return { year: f.year, items: items.slice(0, 2) };
  }
  return null;
}

/** 捐款佔收入 N%：同一年度兩個都有才算，取最近的那一年 */
export function contributionShare(financials: FinancialYear[]) {
  const f = [...financials]
    .sort((a, b) => b.year - a.year)
    .find((x) => x.contributions !== null && x.total_revenue !== null && x.total_revenue > 0);
  if (!f) return null;
  return { year: f.year, pct: Math.round(((f.contributions as number) / (f.total_revenue as number)) * 100) };
}

/** 公開年報與財報：份數＋從最新年度往回連續有文件的年數 */
export function documentRun(org: Pick<Org, "documents">) {
  const years = [...new Set(org.documents.map((d) => d.year))].sort((a, b) => b - a);
  let run = 0;
  while (run < years.length && years[run] === years[0] - run) run++;
  return { count: org.documents.length, years, run, runFrom: run ? years[run - 1] : null, runTo: years[0] ?? null };
}

// ── 裁罰的等級與類型（LK-143）───────────────────────────────────────────
// 數字帶、紀錄卡、meta 描述、分享圖同一套寫法：寫出是哪一級、什麼類型，不只寫「N 筆」。
// 筆數口徑不變（LK-57）：直接顯示的＝任何時期的重大＋近 5 年的一般，輕微不算。

/** 「重大 1 筆・一般 2 筆」；只有一級就只寫那一級 */
export function penaltyLevelText(count: number, major: number): string {
  const general = Math.max(0, count - major);
  return [major > 0 ? `重大 ${formatNumber(major)} 筆` : "", general > 0 ? `一般 ${formatNumber(general)} 筆` : ""]
    .filter(Boolean)
    .join("・");
}

/** 直接顯示的裁罰有哪幾類：筆數多的在前，同筆數照 PENALTY_CATEGORIES 的順序（跟後端分享圖資料同一套） */
export function shownPenaltyCategories(penalties: Pick<Penalty, "category" | "shown">[]): PenaltyCategory[] {
  const counts = new Map<PenaltyCategory, number>();
  for (const p of penalties) if (p.shown) counts.set(p.category, (counts.get(p.category) ?? 0) + 1);
  const order = Object.keys(PENALTY_CATEGORIES);
  return [...counts.keys()].sort((a, b) => (counts.get(b) as number) - (counts.get(a) as number) || order.indexOf(a) - order.indexOf(b));
}

/** 一類寫類型名稱；兩類以上寫「勞動法令等 2 類」（第一個是筆數最多的）；沒有就空字串 */
export function penaltyCategoryText(categories: PenaltyCategory[]): string {
  const known = categories.filter((c) => c in PENALTY_CATEGORIES);
  if (!known.length) return "";
  const first = PENALTY_CATEGORIES[known[0]];
  return known.length === 1 ? first : `${first}等 ${known.length} 類`;
}

const NOTE_MAX = 24;

/** 只有 1 筆時的事由摘要：重大的白話狀況（level_note）優先；否則取處分內容「；」後面那段（前面通常是法條），
 * 沒有「；」就用整段；超過 24 字截斷加「…」。資料沒有乾淨的「事由」欄位，這是從原文取的近似（票的開發備註） */
export function penaltyNote(p: Pick<Penalty, "content" | "level_note">): string {
  let text = p.level_note.trim();
  if (!text) {
    const content = p.content.trim();
    const cut = content.indexOf("；");
    text = (cut >= 0 ? content.slice(cut + 1) : content).trim();
  }
  text = text.replace(/[。．.]+$/, "");
  return text.length > NOTE_MAX ? `${text.slice(0, NOTE_MAX)}…` : text;
}

export type PenaltySummary = {
  /** 有重大就是 major（深紅），只有一般是 general（警示色） */
  tone: "major" | "general";
  /** 標題（LK-352）：重大不論多久以前都會列，有重大就不寫「近 5 年」；只有一般的本來就只列近 5 年 */
  title: "裁罰紀錄" | "近 5 年裁罰";
  /** 「一般 1 筆・勞動法令」「重大 1 筆・一般 2 筆・勞動法令等 2 類」 */
  text: string;
  /** 只有 1 筆時的事由摘要；其他情況 null */
  note: string | null;
};

/** 組織頁用：從組織資料組出裁罰卡的副標與摘要；沒有直接顯示的裁罰回 null */
export function penaltySummary(org: Pick<Org, "penalty_count_5y" | "penalty_major_count" | "penalties">): PenaltySummary | null {
  const count = org.penalty_count_5y;
  if (count <= 0) return null;
  const major = org.penalty_major_count;
  const shown = (org.penalties ?? []).filter((p) => p.shown);
  const text = [penaltyLevelText(count, major), penaltyCategoryText(shownPenaltyCategories(shown))].filter(Boolean).join("・");
  const note = count === 1 && shown.length === 1 ? penaltyNote(shown[0]) || null : null;
  return major > 0 ? { tone: "major", title: "裁罰紀錄", text, note } : { tone: "general", title: "近 5 年裁罰", text, note };
}

// ── 深色數字帶 ─────────────────────────────────────────────────────────
export type StatCell = {
  key: "penalty" | "raised" | "goals" | "docs" | "grants";
  tab: string;
  label: string;
  value: string;
  unit: string;
  sub: string;
  /** 裁罰格（LK-143）：只有重大才上數字帶，深紅 */
  tone?: "alert";
  /** 副標下多一行（裁罰只有 1 筆時的事由摘要） */
  note?: string;
  spark?: number[];
};

/** 有資料才出，順序：重大裁罰（深紅）> 募款 > 達成 > 年報 > 補助，最多 4 格。
 * 只有一般裁罰不上數字帶（LK-257）：數字帶是首屏重點，因勞動法令這類一般裁罰被罰的組織不該一進頁就是裁罰；
 * 一般裁罰仍在「受裁罰紀錄」分頁（分頁上有紅色筆數）與總覽的紀錄卡 */
export function statCells(org: Org, today = todayIso()): StatCell[] {
  const cells: StatCell[] = [];
  const penalty = penaltySummary(org);
  if (penalty?.tone === "major") {
    cells.push({
      key: "penalty",
      tab: "penalties",
      label: penalty.title,
      value: formatNumber(org.penalty_count_5y),
      unit: "筆",
      sub: penalty.text,
      tone: "alert",
      note: penalty.note ?? undefined,
    });
  }
  const raised = org.public_raised.total;
  if (raised > 0) {
    const rows = raisedByYear(org);
    const funded = rows.filter((r) => r.amount > 0).map((r) => r.year);
    const src = [org.public_raised.permit > 0 && "衛福部公益勸募", org.public_raised.crowdfunding_counted > 0 && "群眾集資"]
      .filter(Boolean)
      .join("、");
    const m = bigMoney(raised);
    cells.push({
      key: "raised",
      tab: "donations",
      label: "近 5 年公開募款",
      value: m.value,
      unit: m.unit,
      sub: [src, funded.length ? `民國 ${yearRange(funded)} 年` : ""].filter(Boolean).join("・"),
      spark: rows.filter((r) => !r.partial).length >= 2 ? rows.filter((r) => !r.partial).map((r) => r.amount) : undefined,
    });
  }
  const g = projectGoals(org, today);
  if (g.total > 0) {
    const sub = [g.maxRate !== null ? `最高 ${g.maxRate}%` : "", g.running.length ? `另 ${g.running.length} 案進行中` : ""];
    cells.push({
      key: "goals",
      tab: "projects",
      label: "勸募案達成目標",
      value: formatNumber(g.met),
      unit: `/ ${formatNumber(g.total)} 案`,
      sub: sub.filter(Boolean).join("・"),
    });
  }
  const d = documentRun(org);
  if (d.count > 0) {
    cells.push({
      key: "docs",
      tab: "finance",
      label: "公開年報與財報",
      value: formatNumber(d.count),
      unit: "份",
      sub: d.run >= 2 ? `連續 ${d.run} 年（民國 ${d.runFrom}–${d.runTo} 年）` : `民國 ${d.runTo} 年`,
    });
  }
  if (org.grants.length > 0) {
    const m = bigMoney(org.grants.reduce((s, x) => s + x.amount, 0));
    cells.push({
      key: "grants",
      tab: "grants",
      label: "近 5 年政府補助",
      value: m.value,
      unit: m.unit,
      sub: `${formatNumber(org.grants.length)} 筆`,
    });
  }
  return cells.slice(0, 4);
}

/** 錢從哪來的最新一年（過完的）：大數字與副標 */
export function latestRaised(rows: RaisedRow[]) {
  const funded = settled(rows);
  const last = funded[funded.length - 1];
  if (!last) return null;
  const kind = last.permit === last.amount ? "公益勸募實募" : last.permit > 0 ? "公益勸募與群眾集資" : "群眾集資";
  return { year: last.year, amount: last.amount, text: `民國 ${last.year} 年${kind}`, money: formatMoney(last.amount) };
}
