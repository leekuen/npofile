"use client";

import { usePathname, useRouter } from "next/navigation";
import { type FormEvent, useId, useState } from "react";

/** 頁首搜尋（LK-142）：看完一個組織不必回首頁就能查下一個。送出到 `/?q=`，跟首頁搜尋同一個結果頁。
 * 電腦（md 以上）是一格輸入框；手機是一顆搜尋圖示，點了在頁首下方展開輸入框。
 * 首頁本身已經有大搜尋框（登陸頁與查資料庫都有），頁首不再重複放。 */
function SearchIcon({ className }: { className: string }) {
  return (
    <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" className={className} aria-hidden>
      <circle cx="8.5" cy="8.5" r="5.5" />
      <path d="m13 13 4.5 4.5" />
    </svg>
  );
}

function useSubmit() {
  const router = useRouter();
  return (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const input = e.currentTarget.elements.namedItem("q") as HTMLInputElement;
    const q = input.value.trim();
    if (!q) {
      input.focus();
      return;
    }
    router.push(`/?q=${encodeURIComponent(q)}`);
    input.blur();
  };
}

function HeaderSearchInner({ pathname }: { pathname: string | null }) {
  // 記住在哪一頁展開的：換頁就自動收起手機的搜尋列
  const [openedOn, setOpenedOn] = useState<string | null | undefined>(undefined);
  const open = openedOn === pathname;
  const setOpen = (v: boolean) => setOpenedOn(v ? pathname : undefined);
  const submit = useSubmit();
  const panelId = useId();

  if (pathname === "/") return null;

  return (
    <>
      {/* 電腦 */}
      <form role="search" action="/" onSubmit={submit} className="hidden md:block">
        <label className="relative block">
          <span className="sr-only">搜尋組織名稱、簡稱或統一編號</span>
          <SearchIcon className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-ink-500" />
          <input
            type="search"
            name="q"
            placeholder="找組織"
            className="w-44 rounded-full border border-ink-300 bg-white py-1.5 pr-3 pl-9 text-sm text-ink-900 placeholder:text-ink-500 hover:border-ink-400 focus:border-brand-600 focus:outline-none lg:w-52"
          />
        </label>
      </form>

      {/* 手機（768px 以下） */}
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen(!open)}
        className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-full md:hidden ${open ? "bg-brand-50 text-brand-900" : "text-ink-700 hover:bg-ink-100"}`}
      >
        <SearchIcon className="h-5 w-5" />
        <span className="sr-only">{open ? "收起搜尋" : "搜尋組織"}</span>
      </button>
      {open && (
        <div id={panelId} className="absolute inset-x-0 top-full border-b border-ink-200 bg-white px-4 py-3 shadow-sm md:hidden">
          <form
            role="search"
            action="/"
            onSubmit={submit}
            onKeyDown={(e) => {
              if (e.key === "Escape") setOpen(false);
            }}
            className="flex gap-2"
          >
            <label className="min-w-0 flex-1">
              <span className="sr-only">搜尋組織名稱、簡稱或統一編號</span>
              <input
                autoFocus
                type="search"
                name="q"
                placeholder="找組織"
                className="w-full rounded-xl border border-ink-300 bg-white px-3 py-2.5 text-base text-ink-900 placeholder:text-ink-500 focus:border-brand-600 focus:outline-none"
              />
            </label>
            <button type="submit" className="min-h-[44px] shrink-0 rounded-xl bg-brand-700 px-4 text-base font-bold text-white hover:bg-brand-800">
              搜尋
            </button>
          </form>
        </div>
      )}
    </>
  );
}

/** 讀網址決定首頁要不要藏；跟 SiteNav 一樣包在 Suspense 裡，外面用 HeaderSearchFallback 當替身 */
export function HeaderSearch() {
  return <HeaderSearchInner pathname={usePathname()} />;
}

export function HeaderSearchFallback() {
  return <HeaderSearchInner pathname={null} />;
}
