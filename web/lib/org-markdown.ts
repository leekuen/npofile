// 組織頁的 Markdown 版（LK-148）：給 AI 助理、研究者直接讀的純文字，網址 /orgs/<統編>/summary.md。
// 內容只用組織頁上本來就公開的欄位，數字口徑同頁面（近 5 年、實募金額、直接顯示的裁罰）。純函式，方便測試。
import { agencyNote } from "./agency-note.ts";
import { PENALTY_SCOPE } from "./disclaimers.ts";
import { formatCountAndTotal, formatMoney, formatRocDate } from "./format.ts";
import { orgCitation, orgSummarySentence } from "./org-seo.ts";
import { PENALTY_CATEGORIES, PENALTY_LEVELS } from "./penalty-levels.ts";
import { noPenaltyText, PENALTY_SOURCES_HREF } from "./sources.ts";
import type { OrgDetail } from "./types.ts";

type MdOrg = { aliases?: string[] } & Pick<
  OrgDetail,
  | "ubn"
  | "name"
  | "city"
  | "org_type"
  | "status"
  | "status_label"
  | "registered_address"
  | "website"
  | "mission"
  | "public_raised"
  | "grants"
  | "penalty_count_5y"
  | "penalty_major_count"
  | "penalties"
  | "updated_at"
  | "levels"
  | "annual_records"
  | "financials"
  | "corporate_donors"
  | "masked_donations"
  | "categories"
  | "since_roc_year"
  | "has_data"
> &
  Partial<Pick<OrgDetail, "agency_donations">>;

const TOP = 10;

/** 年度：小於 1911 的是民國年 */
function yearText(y: number): string {
  return y < 1911 ? `民國 ${y} 年` : `${y} 年`;
}

/** 表格格子裡不能有直線與換行 */
function cell(text: string | number | null | undefined): string {
  if (text === null || text === undefined || text === "") return "—";
  return String(text).replace(/\|/g, "｜").replace(/\s*\n\s*/g, " ");
}

function table(head: string[], rows: (string | number | null | undefined)[][]): string {
  return [`| ${head.join(" | ")} |`, `|${head.map(() => "---").join("|")}|`, ...rows.map((r) => `| ${r.map(cell).join(" | ")} |`)].join(
    "\n",
  );
}

export function orgMarkdown(org: MdOrg, pageUrl: string): string {
  const out: string[] = [];
  out.push(`# ${org.name}（統一編號 ${org.ubn}）`);
  out.push(`> ${orgSummarySentence(org)}`);

  const facts = [
    `- 統一編號：${org.ubn}`,
    // LK-302：常用簡稱，用簡稱問的 AI 助理對得上
    org.aliases?.length ? `- 又稱：${org.aliases.join("、")}` : null,
    org.org_type ? `- 組織類型：${org.org_type}` : null,
    org.city ? `- 縣市：${org.city}` : null,
    org.status_label ? `- 狀態：${org.status_label}` : null,
    org.registered_address ? `- 登記地址：${org.registered_address}` : null,
    org.website ? `- 官網：${org.website}` : null,
    org.categories?.fields?.length ? `- 領域：${org.categories.fields.map((f) => f.label).join("、")}` : null,
    org.categories?.targets?.length ? `- 服務對象：${org.categories.targets.map((t) => t.label).join("、")}` : null,
    org.levels ? `- 揭露層級：${org.levels.level} 級（${org.levels.name}；滿分 ${org.levels.max_level} 級，只看公開了多少，不評好壞）` : null,
    `- 完整頁面：${pageUrl}`,
    `- 資料截至：民國 ${formatRocDate(org.updated_at)}`,
  ].filter(Boolean);
  out.push(`## 基本資料\n\n${facts.join("\n")}`);

  if (org.mission?.summary) {
    const intro = org.mission.intro?.length ? `\n\n${org.mission.intro.join("\n\n")}` : "";
    out.push(`## 在做什麼\n\n${org.mission.summary}${intro}`);
  }

  const annual = (org.annual_records ?? []).filter((a) => a.raised > 0 || a.target > 0);
  out.push(
    `## 公益勸募（近 5 年）\n\n近 5 年公開募款合計 ${formatMoney(org.public_raised.total)}（勸募實募 ${formatMoney(org.public_raised.permit)}、群眾集資 ${formatMoney(org.public_raised.crowdfunding_counted)}）。` +
      (annual.length
        ? `\n\n${table(
            ["年度", "實募金額", "目標金額", "來源"],
            annual.map((a) => [yearText(a.year), formatMoney(a.raised), a.target ? formatMoney(a.target) : "—", a.source_name]),
          )}`
        : ""),
  );

  const fins = (org.financials ?? []).filter((f) => f.total_revenue !== null || f.total_expenses !== null).slice(0, 5);
  if (fins.length) {
    out.push(
      `## 財務（組織公開的財務報告）\n\n${table(
        ["年度", "總收入", "總支出", "其中捐款收入", "其中政府補助", "業務支出占比"],
        fins.map((f) => [
          yearText(f.year),
          formatMoney(f.total_revenue),
          formatMoney(f.total_expenses),
          formatMoney(f.contributions),
          formatMoney(f.government_grants),
          f.program_expense_ratio === null ? "—" : `${f.program_expense_ratio}%`,
        ]),
      )}`,
    );
  }

  if (org.grants?.length) {
    const total = org.grants.reduce((s, g) => s + g.amount, 0);
    out.push(
      `## 政府補助（近 5 年）\n\n合計 ${formatMoney(total)}，共 ${org.grants.length} 筆；金額最大的 ${Math.min(TOP, org.grants.length)} 筆：\n\n${table(
        ["年度", "補助機關", "事項", "金額"],
        org.grants.slice(0, TOP).map((g) => [yearText(g.year), g.agency, g.purpose, formatMoney(g.amount)]),
      )}`,
    );
  }

  // 不進排行、只交代筆數與合計的：政府機關（LK-335）、名稱被清冊遮住的（LK-332），接在同一節後面
  const agencies = agencyNote(org.agency_donations);
  const masked = org.masked_donations && formatCountAndTotal(org.masked_donations);
  if (org.corporate_donors?.length) {
    out.push(
      `## 公開的企業與團體捐款人（近 5 年，前 ${Math.min(TOP, org.corporate_donors.length)} 名）\n\n${table(
        ["捐款人", "類型", "金額", "筆數"],
        org.corporate_donors.slice(0, TOP).map((d) => [d.name, d.kind_label, formatMoney(d.total), d.count]),
      )}`,
    );
    if (agencies) out.push(agencies);
    if (masked) out.push(`另有名稱被遮住的企業與團體捐款 ${masked}。`);
  } else if (agencies || masked) {
    const none = masked ? `清冊上的企業或團體名稱都被遮住：${masked}。` : "清冊上沒有企業或團體捐款人。";
    out.push(`## 公開的企業與團體捐款人（近 5 年）\n\n${none}${agencies ?? ""}`);
  }

  const shown = (org.penalties ?? []).filter((p) => p.shown);
  out.push(
    `## 裁罰紀錄\n\n` +
      (shown.length
        ? `列出任何時期的重大與近 5 年的一般裁罰（輕微的行政手續類不列；${PENALTY_SCOPE}）：\n\n${table(
            ["處分日期", "等級", "類別", "機關", "事由", "罰鍰"],
            shown.map((p) => [
              formatRocDate(p.decided_on),
              PENALTY_LEVELS[p.level]?.label ?? p.level,
              PENALTY_CATEGORIES[p.category] ?? p.category,
              p.authority,
              p.level_note || p.reason || p.law,
              p.fine_text,
            ]),
          )}`
        : `${noPenaltyText(org.has_data)}（${PENALTY_SCOPE}；查了哪些來源見[資料從哪來](${new URL(PENALTY_SOURCES_HREF, pageUrl).href})）。`),
  );

  out.push(
    `## 資料說明與引用\n\n` +
      `- 資料來自衛福部公益勸募管理系統、財政部、勞動部、環境部等政府公開資料與組織官網，每天凌晨更新；本站不評論組織好壞。\n` +
      `- 「近 5 年」從民國 ${org.since_roc_year} 年起算；募款金額是公開募款（公益勸募申報與群眾集資）的實募金額；定期定額、會員、企業等不必申請勸募許可的捐款不在內，實際捐款可能更多，可參考財報的捐款收入。\n` +
      `- 引用建議：「${orgCitation(org, pageUrl)}」`,
  );

  return `${out.join("\n\n")}\n`;
}
