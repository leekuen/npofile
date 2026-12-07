"use client";

import { useEffect } from "react";

import { trackingOff } from "./page-view-tracker";

/**
 * 搜尋紀錄（LK-182）：關鍵字搜尋出結果後送一次 {q, count} 給 /api/sq，畫面上不顯示任何東西。
 * 同一位訪客同一天同一字只記一次由後端擋；這裡只在關鍵字變了才送（翻頁、換篩選不送）。
 * 自己人（?notrack=1）不送，同流量統計（LK-134）。統計失敗不能影響搜尋。
 */
export function SearchTracker({
  q,
  count,
  approximate = false,
  filtered = false,
}: {
  q: string;
  count: number;
  /** 完全符合 0 筆、列的是相近結果（LK-252） */
  approximate?: boolean;
  /** 搜的當下有縣市、領域這類篩選條件（LK-252） */
  filtered?: boolean;
}) {
  useEffect(() => {
    const keyword = q.trim();
    if (!keyword || trackingOff()) return;
    const body = JSON.stringify({ q: keyword, count, approximate, filtered });
    try {
      if (navigator.sendBeacon?.("/api/sq", new Blob([body], { type: "text/plain" }))) return;
      void fetch("/api/sq", { method: "POST", body, keepalive: true, headers: { "Content-Type": "text/plain" } }).catch(() => {});
    } catch {
      // 統計失敗不影響使用者
    }
    // count、approximate、filtered 不放進依賴：同一個字換篩選時會變，但這一趟只記第一次
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q]);
  return null;
}
