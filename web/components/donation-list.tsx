import type { ReactNode } from "react";

import { Card } from "./ui";

export type DonationListItem = {
  id: number;
  when: string;
  amount: string;
  /** 受贈組織（捐款人頁）或捐款人（組織頁） */
  name: ReactNode;
  project?: string;
  purpose: string;
  source: ReactNode;
};

/** 手機版（md 以下）的捐款明細：一筆一格，名稱與用途用整行寬度（LK-290）。
 * 欄位跟電腦版表格一樣，表格在 md 以上顯示 */
export function DonationList({ items }: { items: DonationListItem[] }) {
  return (
    <Card className="p-0! sm:p-0! md:hidden">
      <ul className="divide-y divide-ink-100">
        {items.map((d) => (
          <li key={d.id} className="px-4 py-3 text-sm break-words">
            <div className="flex items-baseline justify-between gap-3 tabular-nums">
              <span className="whitespace-nowrap text-ink-600">{d.when}</span>
              {/* 金額有時是一段原文（只寫範圍），所以讓它可以換行 */}
              <span className="min-w-0 text-right text-base font-semibold text-ink-900">{d.amount}</span>
            </div>
            <div className="mt-1">{d.name}</div>
            {d.project && <p className="text-xs text-ink-600">{d.project}</p>}
            {d.purpose && <p className="mt-1 text-ink-700">{d.purpose}</p>}
            {d.source && <p className="mt-1 text-xs text-ink-600">{d.source}</p>}
          </li>
        ))}
      </ul>
    </Card>
  );
}
