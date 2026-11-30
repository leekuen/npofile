"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { TabInk } from "./motion";

/** count：有資料的標筆數（LK-104）；alert＝裁罰的紅色筆數；dim＝沒資料，字變淡（仍可點） */
type Tab = { key: string; label: string; href: string; count: string | null; alert?: boolean; dim?: boolean };

/**
 * 組織頁的資料分頁列（LK-82 從 org-detail 拆出來）：點下去底線馬上滑到新分頁，
 * 不等資料回來；網址 ?tab= 照舊由連結換、伺服器回來的 active 為準。
 * LK-102 手機：分頁列比螢幕寬，左右邊緣淡出提示還有更多，目前分頁自動捲進可見範圍；
 * `md:`（768px）以上分頁列塞得下、不捲，淡出與捲動都不作用，外觀與改前相同。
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

  const scrollRef = useRef<HTMLDivElement>(null);
  const activeRef = useRef<HTMLAnchorElement>(null);
  // 左右還有沒有捲得到的分頁（決定要不要顯示淡出）；塞得下時兩邊都是 false
  const [edges, setEdges] = useState({ left: false, right: false });

  function updateEdges() {
    const el = scrollRef.current;
    if (!el) return;
    setEdges({
      left: el.scrollLeft > 2,
      right: el.scrollLeft + el.clientWidth < el.scrollWidth - 2,
    });
  }

  // 寬度／字體變了都重算淡出
  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    updateEdges();
    const ro = new ResizeObserver(updateEdges);
    ro.observe(el);
    return () => ro.disconnect();
  }, [tabs.length]);

  // 目前分頁捲到中間（只動水平捲軸，不會讓整頁上下跳）
  useEffect(() => {
    const el = scrollRef.current;
    const a = activeRef.current;
    if (!el || !a) return;
    const er = el.getBoundingClientRect();
    const ar = a.getBoundingClientRect();
    el.scrollLeft += ar.left - er.left - (el.clientWidth - a.clientWidth) / 2;
    updateEdges();
  }, [active]);

  return (
    <div className="relative -mx-4 lg:mx-0">
      <nav
        ref={scrollRef}
        onScroll={updateEdges}
        aria-label="資料分類"
        className="overflow-x-auto px-4 pb-px lg:px-0"
      >
        <ul className="flex min-w-max gap-1 border-b border-ink-200">
          {tabs.map((t) => {
            const on = t.key === shown;
            return (
              <li key={t.key}>
                <Link
                  ref={t.key === active ? activeRef : undefined}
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
                    on ? "font-bold text-brand-900" : t.dim ? "text-ink-400 hover:text-ink-700" : "text-ink-600 hover:text-ink-900"
                  }`}
                >
                  {t.label}
                  {t.count !== null && (
                    <span
                      className={`rounded-full px-1.5 text-xs font-semibold tabular-nums ${
                        t.alert ? "bg-red-100 text-red-800" : "bg-ink-100 text-ink-700"
                      }`}
                    >
                      {t.count}
                    </span>
                  )}
                  {t.dim && <span className="sr-only">（沒有資料）</span>}
                  {on && <TabInk group="org" />}
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>
      {/* 手機淡出提示（`md:` 以上不顯示）：底色接頁面背景 ink-50，捲得到才淡出 */}
      <div
        aria-hidden
        style={{ opacity: edges.left ? 1 : 0 }}
        className="pointer-events-none absolute inset-y-0 left-0 w-8 bg-gradient-to-r from-ink-50 to-transparent transition-opacity duration-150 md:hidden"
      />
      <div
        aria-hidden
        style={{ opacity: edges.right ? 1 : 0 }}
        className="pointer-events-none absolute inset-y-0 right-0 w-8 bg-gradient-to-l from-ink-50 to-transparent transition-opacity duration-150 md:hidden"
      />
    </div>
  );
}
