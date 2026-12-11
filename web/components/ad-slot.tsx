"use client";

import { useEffect, useSyncExternalStore } from "react";

import { ADSENSE_CLIENT } from "@/lib/ads";

import { trackingOff } from "./page-view-tracker";

type AdsWindow = Window & { adsbygoogle?: unknown[] };

const SCRIPT_ID = "adsbygoogle-js";

const noop = () => () => {};

/**
 * LK-289：全站唯一的 AdSense 版位（搜尋／組織列表結果最下方）。
 * 沒設發布商 ID 或版位 ID 就什麼都不畫、不載入 Google 的程式；開過 ?notrack=1 的瀏覽器（站方自己）也不載入，
 * 免得自己看到的曝光被算進去。固定預留高度，廣告晚到也不會把頁尾往下推。
 * 不開自動廣告：只有這一格，手機不黏底。換關鍵字或翻頁由外層換 key 重新掛載，每次 push 一個新的 <ins>。
 */
export function AdSlot({ slot }: { slot: string }) {
  // ?notrack=1 只在瀏覽器讀得到：伺服器端先當沒關，掛載後再讀（不會變動，不需要訂閱）
  const off = useSyncExternalStore(noop, trackingOff, () => false);

  useEffect(() => {
    if (!ADSENSE_CLIENT || !slot || off) return;
    if (!document.getElementById(SCRIPT_ID)) {
      const s = document.createElement("script");
      s.id = SCRIPT_ID;
      s.async = true;
      s.crossOrigin = "anonymous";
      s.src = `https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=${encodeURIComponent(ADSENSE_CLIENT)}`;
      document.head.appendChild(s);
    }
    try {
      const w = window as AdsWindow;
      (w.adsbygoogle = w.adsbygoogle || []).push({});
    } catch {
      // 被擋廣告外掛擋掉或重複 push：留著預留框，不影響頁面
    }
  }, [slot, off]);

  if (!ADSENSE_CLIENT || !slot || off) return null;

  return (
    // Google 沒有廣告可播時會在 <ins> 標 data-ad-status="unfilled"：整格收起來，不留一塊空白
    <aside aria-label="廣告" className="border-t border-ink-200 pt-3 has-[ins[data-ad-status=unfilled]]:hidden">
      <p className="mb-1 text-xs text-ink-500">廣告</p>
      <div className="h-[100px] overflow-hidden md:h-[90px]">
        <ins
          className="adsbygoogle block h-full w-full"
          data-ad-client={ADSENSE_CLIENT}
          data-ad-slot={slot}
          data-ad-format="horizontal"
          data-full-width-responsive="false"
        />
      </div>
    </aside>
  );
}
