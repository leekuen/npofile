"use client";

import { useState } from "react";

import { formatMoney } from "@/lib/format";
import type { YearSpending } from "@/lib/types";

import { TextLink } from "./ui";

/** 每 100 元花在哪（LK-53）：一條 100% 長條分三～四段，可切年度。
 *  顏色沿用趨勢圖那組（色盲可分）；每段同時有文字標籤與數字，不只靠顏色。 */
const COLORS: Record<string, string> = {
  service: "#0f3a42",
  admin: "#c2610f",
  fundraising: "#0f8a6c",
  // 照報告科目性質（LK-215）：跟服務／行政／募款不同的顏色，免得被當成同一種分類比較
  personnel: "#3f5f9a",
  office: "#8a5a1c",
  activity: "#2f7d5b",
  other: "#90a5a7",
};

export function SpendingBar({ years }: { years: YearSpending[] }) {
  const [year, setYear] = useState(years[0].year);
  const s = years.find((y) => y.year === year) ?? years[0];

  return (
    <div className="space-y-3">
      {years.length > 1 && (
        <div role="group" aria-label="年度" className="flex flex-wrap gap-1.5">
          {years.map((y) => (
            <button
              key={y.year}
              type="button"
              aria-pressed={y.year === s.year}
              onClick={() => setYear(y.year)}
              className={`min-h-9 rounded-full border px-3 text-sm tabular-nums transition-colors ${
                y.year === s.year
                  ? "border-brand-600 bg-brand-600 text-white"
                  : "border-ink-200 bg-white text-ink-700 hover:border-brand-300"
              }`}
            >
              {y.year} 年
            </button>
          ))}
        </div>
      )}

      <div
        className="flex h-9 w-full overflow-hidden rounded-md"
        role="img"
        aria-label={s.parts.map((p) => `${p.label} ${p.per100 > 0 ? p.per100 : "不到 1"} 元`).join("、")}
      >
        {s.parts.map((p) => (
          <div
            key={p.key}
            className="flex items-center justify-center text-sm font-semibold text-white tabular-nums"
            style={{ width: `${p.per100}%`, backgroundColor: COLORS[p.key] }}
          >
            {p.per100 >= 8 && p.per100}
          </div>
        ))}
      </div>

      <ul className="grid gap-x-6 gap-y-1.5 text-sm sm:grid-cols-2">
        {s.parts.map((p) => (
          <li key={p.key} className="flex items-baseline gap-2">
            <span aria-hidden className="inline-block size-3 shrink-0 rounded-sm" style={{ backgroundColor: COLORS[p.key] }} />
            <span className="min-w-0">
              <span className="whitespace-nowrap text-ink-900">
                {p.label} <span className="font-semibold tabular-nums">{p.per100 > 0 ? p.per100 : "不到 1"}</span> 元
              </span>
              <span className="block text-xs text-ink-600">
                {p.hint}・{formatMoney(p.amount)}
              </span>
            </span>
          </li>
        ))}
      </ul>

      <p className="text-xs text-ink-600">
        {s.year} 年{s.source_label}・總支出 {formatMoney(s.total)}
        {s.source === "fundraising" && `・只含公益勸募募到的錢（${s.project_count} 個活動加總）`}
        {s.basis === "nature" && "・報告只按科目分，沒有分業務、行政、募款"}
        {s.unlisted.length > 0 && `・沒有分開列${s.unlisted.join("、")}`}
        {s.document_url && (
          <>
            ・<TextLink href={s.document_url}>原始報告</TextLink>
          </>
        )}
        {s.machine_read && (
          <span className="ml-1.5 inline-block rounded bg-ink-100 px-1.5 text-ink-700">機器讀取、可能有誤</span>
        )}
      </p>
    </div>
  );
}
