"use client";

import Link from "next/link";
import { useMemo, useSyncExternalStore, type ReactNode } from "react";

import { TextLink } from "./ui";

/**
 * 「回到搜尋結果」（LK-205）：在列表（首頁查資料庫、/diamond、領域頁）點組織時，把當下網址記在 sessionStorage；
 * 組織頁只有「是從那份列表點進來的組織」才換成回列表的連結。從外部直接進來的維持原麵包屑。
 * 不用 cookie、不改組織頁網址（分享出去的連結乾淨）；分頁關掉就沒了。
 */
const KEY = "npofile:list-origin";
const EVENT = "npofile:list-origin";
const MAX_UBNS = 50;

export interface ListOrigin {
  /** 原列表的站內網址（含 q、篩選、頁碼） */
  href: string;
  /** 「回到〈label〉」 */
  label: string;
  /** 從這份列表（或接著從「同樣做…」）點進去過的組織 */
  ubns: string[];
}

function read(): ListOrigin | null {
  try {
    const v = JSON.parse(sessionStorage.getItem(KEY) ?? "null");
    if (v && typeof v.href === "string" && v.href.startsWith("/") && !v.href.startsWith("//") && Array.isArray(v.ubns)) {
      return { href: v.href, label: String(v.label ?? "搜尋結果"), ubns: v.ubns.map(String) };
    }
  } catch {
    // 讀不到（隱私模式、壞資料）就當沒有
  }
  return null;
}

function write(v: ListOrigin) {
  try {
    sessionStorage.setItem(KEY, JSON.stringify({ ...v, ubns: v.ubns.slice(-MAX_UBNS) }));
    window.dispatchEvent(new Event(EVENT));
  } catch {
    // 存不了就不提供回列表連結，不影響瀏覽
  }
}

/** 被點的是不是組織頁連結；是就回統編 */
function clickedUbn(target: EventTarget | null): string | null {
  const a = (target as Element | null)?.closest?.("a[href]");
  const m = a?.getAttribute("href")?.match(/^\/orgs\/(\d{8})(?:[?#]|$)/);
  return m ? m[1] : null;
}

/** 包住列表：裡面點了組織，就記下這份列表的網址 */
export function ListOriginTracker({ label, className, children }: { label: string; className?: string; children: ReactNode }) {
  return (
    <div
      className={className}
      onClickCapture={(e) => {
        const ubn = clickedUbn(e.target);
        if (!ubn) return;
        const href = window.location.pathname + window.location.search;
        const prev = read();
        const ubns = prev && prev.href === href ? [...prev.ubns.filter((u) => u !== ubn), ubn] : [ubn];
        write({ href, label, ubns });
      }}
    >
      {children}
    </div>
  );
}

/** 包住組織頁的「同樣做…」：這頁是從列表來的，接著點下一個組織，回列表的連結延續下去 */
export function ListOriginChain({ ubn, className, children }: { ubn: string; className?: string; children: ReactNode }) {
  return (
    <div
      className={className}
      onClickCapture={(e) => {
        const next = clickedUbn(e.target);
        const prev = read();
        if (!next || !prev || !prev.ubns.includes(ubn)) return;
        write({ ...prev, ubns: [...prev.ubns.filter((u) => u !== next), next] });
      }}
    >
      {children}
    </div>
  );
}

function subscribe(cb: () => void) {
  window.addEventListener(EVENT, cb);
  window.addEventListener("storage", cb);
  return () => {
    window.removeEventListener(EVENT, cb);
    window.removeEventListener("storage", cb);
  };
}

function snapshot() {
  try {
    return sessionStorage.getItem(KEY);
  } catch {
    return null;
  }
}

/** 這個組織頁是不是從某份列表點進來的；伺服器端與第一次渲染一律當作不是（不閃錯內容、不出現 hydration 不一致） */
function useListOrigin(ubn: string): ListOrigin | null {
  const raw = useSyncExternalStore(subscribe, snapshot, () => null);
  return useMemo(() => {
    if (!raw) return null;
    const v = read();
    return v && v.ubns.includes(ubn) ? v : null;
  }, [raw, ubn]);
}

/** 組織頁麵包屑：從列表來的是「‹ 回到搜尋結果」，其他維持「組織」連回首頁 */
export function OrgCrumb({ ubn, className }: { ubn: string; className: string }) {
  const origin = useListOrigin(ubn);
  if (!origin) {
    // data-crumb-home：組織頁手機版（LK-265）整列收起這個預設麵包屑，「‹ 回到搜尋結果」照舊出
    return (
      <Link href="/" className={className} data-crumb-home="">
        組織
      </Link>
    );
  }
  return (
    <Link href={origin.href} className={className}>
      <span aria-hidden className="mr-1">
        ‹
      </span>
      回到{origin.label}
    </Link>
  );
}

/** 「同樣做…」底下的回列表連結；不是從列表來的就不出 */
export function BackToListLink({ ubn }: { ubn: string }) {
  const origin = useListOrigin(ubn);
  if (!origin) return null;
  return (
    <TextLink href={origin.href} className="inline-flex min-h-11 items-center md:min-h-0">
      回到{origin.label}
    </TextLink>
  );
}
