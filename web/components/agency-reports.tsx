import { formatMoney } from "@/lib/format";
import type { AgencyMonth, AgencyReports, AgencyTotal } from "@/lib/types";

import { Card, TextLink } from "./ui";

/** 先列幾個月，更早的收起來 */
const SHOWN = 12;

type Month = AgencyReports["months"][number];

const monthText = ({ year, month }: AgencyMonth) => `${year} 年 ${month} 月`;
const amountText = (value: number | null) => (value === null ? "沒有資料" : formatMoney(value));

function Total({ label, total, reports }: { label: string; total: AgencyTotal; reports: number }) {
  return (
    <div>
      <dt className="text-ink-600">{label}</dt>
      <dd className="font-num text-lg font-semibold tabular-nums">
        {total.months ? formatMoney(total.amount) : "沒有資料"}
        {total.months > 0 && total.months < reports && (
          <span className="ml-1 text-xs font-normal text-ink-600">（{total.months} 個月有資料）</span>
        )}
      </dd>
    </div>
  );
}

function Bar({ value, max, className }: { value: number | null; max: number; className: string }) {
  return <div className={`h-2 rounded-r-md ${className}`} style={{ width: `${value && max ? (value / max) * 100 : 0}%` }} />;
}

function Rows({ months, max }: { months: Month[]; max: number }) {
  return months.map((m) => (
    <tr key={`${m.year}-${m.month}`} className="align-top">
      <td className="px-2 py-2 whitespace-nowrap sm:px-3">
        <TextLink href={m.url}>
          {m.year}/{String(m.month).padStart(2, "0")}
        </TextLink>
      </td>
      <td className="hidden w-full min-w-16 space-y-1 px-2 py-2.5 sm:table-cell sm:px-3" aria-hidden>
        <Bar value={m.raised} max={max} className="bg-brand-600" />
        <Bar value={m.spent} max={max} className="bg-ink-300" />
      </td>
      <td className="px-2 py-2 text-right whitespace-nowrap sm:px-3">
        {amountText(m.raised)}
        {!!m.topped_up && <span className="block text-xs text-ink-600">另填補 {formatMoney(m.topped_up)}</span>}
      </td>
      <td className="px-2 py-2 text-right whitespace-nowrap sm:px-3">{amountText(m.spent)}</td>
    </tr>
  ));
}

function Table({ months, max, head }: { months: Month[]; max: number; head: boolean }) {
  return (
    <table className="w-full text-sm">
      <thead className={head ? "bg-ink-50 text-ink-700" : "sr-only"}>
        <tr>
          <th scope="col" className="px-2 py-2 text-left font-medium whitespace-nowrap sm:px-3">月報</th>
          <th scope="col" className="hidden w-full px-2 py-2 sm:table-cell sm:px-3">
            <span className="sr-only">捐款與支出比較</span>
          </th>
          <th scope="col" className="px-2 py-2 text-right font-medium whitespace-nowrap sm:px-3">
            <span aria-hidden className="mr-1.5 hidden h-2 w-2 rounded-sm bg-brand-600 sm:inline-block" />
            捐款
          </th>
          <th scope="col" className="px-2 py-2 text-right font-medium whitespace-nowrap sm:px-3">
            <span aria-hidden className="mr-1.5 hidden h-2 w-2 rounded-sm bg-ink-300 sm:inline-block" />
            支出
          </th>
        </tr>
      </thead>
      <tbody className="divide-y divide-ink-100 tabular-nums">
        <Rows months={months} max={max} />
      </tbody>
    </table>
  );
}

/** 經一起夢想募得（LK-271）：最近 12 份月報的合計，與每個月的捐款、支出、原文連結 */
export function AgencyReportsCard({ reports }: { reports: AgencyReports }) {
  const { recent, months } = reports;
  const max = Math.max(0, ...months.flatMap((m) => [m.raised ?? 0, m.spent ?? 0]));
  const older = months.slice(SHOWN);
  return (
    <Card className="p-0! sm:p-0!">
      <div className="p-4 sm:p-5">
        <p className="text-sm text-ink-700">
          最近 {recent.reports} 份月報（{monthText(recent.since)}
          {recent.reports > 1 && `～${monthText(recent.until)}`}）
        </p>
        <dl className="mt-3 grid grid-cols-2 gap-3 text-sm sm:grid-cols-3">
          <Total label="捐款" total={recent.raised} reports={recent.reports} />
          {recent.topped_up.amount > 0 && (
            <div>
              <dt className="text-ink-600">一起夢想填補</dt>
              <dd className="font-num text-lg font-semibold tabular-nums">{formatMoney(recent.topped_up.amount)}</dd>
            </div>
          )}
          <Total label="支出" total={recent.spent} reports={recent.reports} />
        </dl>
      </div>
      <Table months={months.slice(0, SHOWN)} max={max} head />
      {older.length > 0 && (
        <details className="group border-t border-ink-100">
          <summary className="cursor-pointer list-none px-3 py-2.5 text-sm font-medium text-brand-800 hover:text-brand-950">
            <span className="group-open:hidden">再看 {older.length} 個月</span>
            <span className="hidden group-open:inline">收起</span>
          </summary>
          <Table months={older} max={max} head={false} />
        </details>
      )}
      <p className="border-t border-ink-100 px-3 py-2.5 text-xs leading-relaxed text-ink-600">
        由{reports.source_name}代為募款，不含組織其他收入，也不算進本站的「公開募款」。金額是組織自己填報，以月報原文為準。
        {recent.topped_up.amount > 0 && "「填補」是捐款不夠時一起夢想補上的錢。"}
      </p>
    </Card>
  );
}
