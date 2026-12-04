"use client";

import { useEffect } from "react";

import { GA_MEASUREMENT_ID, gaEvent, readTrackMark } from "@/lib/ga";

import { trackingOff } from "./page-view-tracker";

type GtagWindow = Window & { dataLayer?: unknown[]; gtag?: (...args: unknown[]) => void } & Record<string, unknown>;

/**
 * Google Analytics 4（LK-208）。有設評估 ID、這個瀏覽器沒開過 ?notrack=1（LK-134）才載入；
 * 掛載後才插 gtag.js（等同 afterInteractive），不擋首屏。
 *
 * 換頁不自己送 page_view：GA4 預設的「加強型評估 → 依瀏覽器記錄事件計算網頁變化」會聽 pushState，
 * 自己再送會重複算。站內搜尋（?q=）、外連點擊、CSV 下載也由加強型評估自動收。
 * 關掉 Google signals 與廣告個人化：本站沒有廣告，只看整體使用情況。
 *
 * 按鈕上的 data-track 標記（見 lib/ga.ts readTrackMark）由這裡統一送成 GA4 事件。
 */
export function GoogleAnalytics() {
  useEffect(() => {
    if (!GA_MEASUREMENT_ID) return;
    const w = window as unknown as GtagWindow;
    if (trackingOff()) {
      // 同一個分頁先前已載入過（例：站內連到 ?notrack=1）：要求 gtag 停送
      w[`ga-disable-${GA_MEASUREMENT_ID}`] = true;
      return;
    }

    if (!w.gtag) {
      w.dataLayer = w.dataLayer || [];
      w.gtag = function gtag() {
        // gtag.js 要的是 arguments 物件本身，不能換成陣列
        // eslint-disable-next-line prefer-rest-params
        w.dataLayer!.push(arguments);
      };
      w.gtag("js", new Date());
      w.gtag("config", GA_MEASUREMENT_ID, {
        allow_google_signals: false,
        allow_ad_personalization_signals: false,
      });
      const s = document.createElement("script");
      s.async = true;
      s.src = `https://www.googletagmanager.com/gtag/js?id=${encodeURIComponent(GA_MEASUREMENT_ID)}`;
      document.head.appendChild(s);
    }

    const onClick = (e: MouseEvent) => {
      const mark = readTrackMark(e.target);
      if (mark) gaEvent(mark[0], mark[1]);
    };
    // 捕獲階段：按鈕自己的處理（開新分頁、複製）不會擋到統計
    document.addEventListener("click", onClick, true);
    return () => document.removeEventListener("click", onClick, true);
  }, []);

  return null;
}
