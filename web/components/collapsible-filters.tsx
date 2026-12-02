"use client";

import { type ReactNode, useId, useState } from "react";

// 手機搜尋後篩選收合（LK-184）：只在 <768px 收成一顆「篩選（已選 N 項）」，點開才展開；
// 電腦版（md 以上）按鈕不出現、下拉永遠攤開，版面和原本一模一樣（收起只用 max-md:hidden）。
// 收起的下拉仍在表單裡，按「搜尋」時條件照樣送出。
export function CollapsibleFilters({
  collapsed,
  label,
  className,
  children,
}: {
  /** 一開始要不要收：有關鍵字或條件時收，初始畫面不收 */
  collapsed: boolean;
  label: string;
  /** 下拉那一格原本的 class，原封不動 */
  className: string;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(!collapsed);
  const id = useId();
  return (
    <>
      {collapsed && (
        <button
          type="button"
          aria-expanded={open}
          aria-controls={id}
          onClick={() => setOpen((v) => !v)}
          className="flex min-h-11 w-full items-center justify-between rounded-xl border border-white/25 bg-white/10 px-4 py-2.5 text-sm font-medium text-white hover:border-white/50 md:hidden"
        >
          {label}
          <svg aria-hidden viewBox="0 0 20 20" fill="currentColor" className={`size-5 transition-transform ${open ? "rotate-180" : ""}`}>
            <path
              fillRule="evenodd"
              d="M5.23 7.21a.75.75 0 0 1 1.06.02L10 11.168l3.71-3.938a.75.75 0 1 1 1.08 1.04l-4.25 4.5a.75.75 0 0 1-1.08 0l-4.25-4.5a.75.75 0 0 1 .02-1.06Z"
              clipRule="evenodd"
            />
          </svg>
        </button>
      )}
      <div id={id} className={open ? className : `${className} max-md:hidden`}>
        {children}
      </div>
    </>
  );
}
