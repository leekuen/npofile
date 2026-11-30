"use client";

import Link from "next/link";
import { useState } from "react";

import { TabInk } from "./motion";

type Tab = { key: string; label: string; href: string; count: number | null };

/**
 * 組織頁的資料分頁列（LK-82 從 org-detail 拆出來）：點下去底線馬上滑到新分頁，
 * 不等資料回來；網址 ?tab= 照舊由連結換、伺服器回來的 active 為準。
 */
export function OrgTabs({ tabs, active }: { tabs: Tab[]; active: string }) {
  const [clicked, setClicked] = useState<string | null>(null);
  const [seen, setSeen] = useState(active);
  // 伺服器那邊換好分頁了：以它為準，清掉剛剛點的
  if (seen !== active) {
    setSeen(active);
    setClicked(null);
  }
  const shown = clicked ?? active;

  return (
    <nav aria-label="資料分類" className="-mx-4 overflow-x-auto px-4 pb-px lg:mx-0 lg:px-0">
      <ul className="flex min-w-max gap-1 border-b border-ink-200">
        {tabs.map((t) => {
          const on = t.key === shown;
          return (
            <li key={t.key}>
              <Link
                href={t.href}
                scroll={false}
                onClick={(e) => {
                  // 按著 Ctrl／⌘／Shift 開新分頁時，這一頁沒有換，底線不動
                  if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
                  setClicked(t.key);
                }}
                aria-current={t.key === active ? "page" : undefined}
                data-ink
                className={`relative -mb-px inline-flex items-center gap-1 border-b-2 border-transparent px-2.5 py-3 text-sm font-medium lg:px-2 xl:px-3 ${
                  on ? "font-bold text-brand-900" : "text-ink-600 hover:text-ink-900"
                }`}
              >
                {t.label}
                {t.count !== null && (
                  <span className="rounded-full bg-red-100 px-1.5 text-xs tabular-nums text-red-800">{t.count}</span>
                )}
                {on && <TabInk group="org" />}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
