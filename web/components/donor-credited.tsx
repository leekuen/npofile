import Link from "next/link";

import type { DonorCredited } from "@/lib/types";

import { Card, PageHeader } from "./ui";

/** 母公司公告的捐款都記在子公司名下時的說明頁（LK-357）：沒有金額與名次，只說明並連到子公司 */
export function DonorCreditedView({ donor }: { donor: DonorCredited }) {
  return (
    <div className="space-y-8">
      <PageHeader crumbs={[{ href: "/donors", label: "捐款企業" }]} title={donor.name}>
        <p className="flex flex-wrap items-center gap-2 text-sm text-ink-600">
          <span className="rounded bg-ink-100 px-1.5 text-ink-700">{donor.kind_label}</span>
          {donor.ubn && <span className="font-num tabular-nums">統一編號 {donor.ubn}</span>}
        </p>
      </PageHeader>
      <Card className="max-w-2xl">
        <h2 className="font-display text-xl font-bold text-ink-900">捐款記在子公司名下</h2>
        <p className="mt-2 text-ink-800">
          這家公司公告的捐款，實際上是子公司捐的，所以記在子公司名下。捐款紀錄請看：
        </p>
        <ul className="mt-3 divide-y divide-dashed divide-ink-300 rounded-xl border border-ink-200 bg-white">
          {donor.subsidiaries.map((s) => (
            <li key={s.id}>
              <Link href={`/donors/${s.id}`} className="group flex min-h-11 items-center justify-between gap-3 px-4 py-3 hover:bg-brand-50/40">
                <span className="min-w-0 font-medium break-words text-brand-800 underline underline-offset-2 group-hover:text-brand-950">{s.name}</span>
                <span aria-hidden className="text-ink-500">
                  ›
                </span>
              </Link>
            </li>
          ))}
        </ul>
        <p className="mt-3 text-xs text-ink-600">來源：公開資訊觀測站重大訊息</p>
      </Card>
    </div>
  );
}

/** 捐款企業搜尋：關鍵字對到這種母公司時列在排行下面，不編名次、不算在「共 N 個」裡 */
export function DonorCreditedList({ rows }: { rows: DonorCredited[] }) {
  return (
    <ul aria-label="捐款記在子公司名下的公司" className="surface divide-y divide-dashed divide-ink-300 overflow-hidden">
      {rows.map((d) => (
        <li key={d.id}>
          <Link href={`/donors/${d.id}`} className="group block px-4 py-4 transition-colors hover:bg-brand-50/40 md:px-6">
            <p className="font-display text-lg leading-snug font-bold break-words text-brand-900 underline-offset-2 group-hover:underline">{d.name}</p>
            <p className="mt-1 text-sm break-words text-ink-600">捐款記在子公司名下：{d.subsidiaries.map((s) => s.name).join("、")}</p>
          </Link>
        </li>
      ))}
    </ul>
  );
}
