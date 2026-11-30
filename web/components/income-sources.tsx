import { formatNumber } from "@/lib/format";
import type { FinancialYear } from "@/lib/types";
import { FinancialSourceLine } from "./source-line";
import { Card } from "./ui";

/** 收入的五個分項，順序照報告常見的列法 */
const INCOME_ITEMS = [
  { key: "contributions", label: "捐款收入" },
  { key: "government_grants", label: "政府補助" },
  { key: "program_service_revenue", label: "服務收入" },
  { key: "investment_income", label: "投資收入" },
  { key: "other_revenue", label: "其他收入" },
] as const satisfies readonly { key: keyof FinancialYear; label: string }[];

/** 最近一年有沒有任何一個收入分項；五項都沒有就沒辦法拆分，整張清單不出 */
export function latestIncomeYear(years: FinancialYear[]): FinancialYear | null {
  const latest = [...years].sort((a, b) => b.year - a.year)[0];
  if (!latest) return null;
  return INCOME_ITEMS.some((it) => latest[it.key] !== null) ? latest : null;
}

function Row({ label, value, total = false }: { label: string; value: number | null; total?: boolean }) {
  return (
    <div className={`flex items-baseline gap-2 ${total ? "mt-1 border-t border-ink-200 pt-2 font-semibold text-ink-900" : "text-ink-700"}`}>
      <dt className="min-w-0 break-words">{label}</dt>
      <span aria-hidden className="min-w-4 flex-1 border-b border-dotted border-ink-300" />
      <dd className="shrink-0 whitespace-nowrap font-num tabular-nums text-ink-900">
        {value === null ? "—" : `${formatNumber(value)} 元`}
      </dd>
    </div>
  );
}

/** 收入來源清單（LK-92，參照 Charity Navigator 的 Source of Contributions）：
 * 最近一年五個分項照報告原值列出，缺的顯示「—」不省略；最後一行是報告的總收入（不是五項相加）。 */
export function IncomeSources({ f }: { f: FinancialYear }) {
  return (
    <Card>
      <dl className="space-y-2 text-sm sm:max-w-md">
        {INCOME_ITEMS.map((it) => (
          <Row key={it.key} label={it.label} value={f[it.key]} />
        ))}
        <Row label="總收入" value={f.total_revenue} total />
      </dl>
      <FinancialSourceLine f={f} className="mt-3" />
    </Card>
  );
}
