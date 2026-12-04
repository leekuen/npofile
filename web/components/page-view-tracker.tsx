"use client";

import { useEffect, useState } from "react";

import { installActionTracking } from "@/lib/action-tracking";

const OPT_OUT_KEY = "npofile-notrack";

/**
 * 自己人不算（LK-134）：網址帶 ?notrack=1 → 這個瀏覽器記住不送統計；?notrack=0 → 恢復。
 * 存 localStorage（不是 cookie，也不送給伺服器）。讀寫失敗（無痕、封鎖儲存）就照常統計。
 * 回傳 [是否不送, 這次有沒有改設定]。
 */
function readOptOut(): [boolean, "on" | "off" | null] {
  try {
    const flag = new URLSearchParams(location.search).get("notrack");
    if (flag === "1") {
      localStorage.setItem(OPT_OUT_KEY, "1");
      return [true, "on"];
    }
    if (flag === "0") {
      localStorage.removeItem(OPT_OUT_KEY);
      return [false, "off"];
    }
    return [localStorage.getItem(OPT_OUT_KEY) === "1", null];
  } catch {
    return [false, null];
  }
}

/** 這個瀏覽器是不是自己人（開過 ?notrack=1）：只讀，不改設定。搜尋紀錄（LK-182）也照這個不送 */
export function trackingOff(): boolean {
  try {
    const flag = new URLSearchParams(location.search).get("notrack");
    if (flag === "1") return true;
    if (flag === "0") return false;
    return localStorage.getItem(OPT_OUT_KEY) === "1";
  } catch {
    return false;
  }
}

function send(path: string, referrer: string, utm = "") {
  const body = JSON.stringify({ path, referrer, utm });
  try {
    if (navigator.sendBeacon?.("/api/pv", new Blob([body], { type: "text/plain" }))) return;
    void fetch("/api/pv", { method: "POST", body, keepalive: true, headers: { "Content-Type": "text/plain" } }).catch(() => {});
  } catch {
    // 統計失敗不能影響使用者看頁面
  }
}

/** 沒有 document.referrer 時，用網址的 utm_source 當來源（LK-148）：ChatGPT 等 AI 助理的連結會帶
 *  ?utm_source=chatgpt.com，但有些 App 不送 referrer，不補就全算成「直接開啟」 */
function utmReferrer(): string {
  const src = new URLSearchParams(location.search).get("utm_source")?.trim().toLowerCase() ?? "";
  return /^[a-z0-9.-]+\.[a-z]{2,}$/.test(src) ? `https://${src}/` : "";
}

/** 網址的 utm_source 原值（LK-180）：後端只收合格的短標籤，徽章連結帶的 npofile-badge 靠它算「徽章帶來」 */
function utmSource(): string {
  return new URLSearchParams(location.search).get("utm_source")?.trim().slice(0, 60) ?? "";
}

/**
 * 網站流量（LK-94）：每換一頁送一筆給 /api/pv，不設 cookie。平常不渲染任何東西，
 * 只有用 ?notrack= 改設定時短暫顯示一句確認（LK-134）。
 *
 * 不用 usePathname：它在動態路由要包 <Suspense>，實測組織頁的那一塊要等使用者點了東西才 hydrate，
 * 只看一頁就走的人會漏記。改成掛載時記第一頁，之後聽 history（Next 站內換頁用 pushState／replaceState）。
 * 只有路徑變了才送：同頁換分頁（?tab=）不算新的一頁。
 * 外站來源（document.referrer）只在第一頁送：站內換頁時它不會變，每頁都送會把整趟都算成「從 Google 來」。
 * 關鍵動作（LK-207：換分頁、去官網捐款、外連、分享推薦小卡、搜尋結果點擊）也在這裡掛上，共用換頁監聽與 ?notrack 判斷。
 */
export function PageViewTracker() {
  const [notice, setNotice] = useState<"on" | "off" | null>(null);

  useEffect(() => {
    if (!notice) return;
    const t = setTimeout(() => setNotice(null), 4000);
    return () => clearTimeout(t);
  }, [notice]);

  useEffect(() => {
    const [optedOut, changed] = readOptOut();
    // localStorage 只有瀏覽器有，伺服器端渲染時讀不到，所以掛載後才決定要不要顯示提示
    if (changed) queueMicrotask(() => setNotice(changed));
    if (optedOut) return;

    let last = location.pathname;
    send(last, document.referrer || utmReferrer(), utmSource());

    const [onUrlChange, uninstallActions] = installActionTracking();
    const check = () => {
      onUrlChange();
      if (location.pathname === last) return;
      last = location.pathname;
      send(last, "");
    };
    const { pushState, replaceState } = history;
    history.pushState = function (...args: Parameters<History["pushState"]>) {
      pushState.apply(this, args);
      check();
    };
    history.replaceState = function (...args: Parameters<History["replaceState"]>) {
      replaceState.apply(this, args);
      check();
    };
    window.addEventListener("popstate", check);
    return () => {
      history.pushState = pushState;
      history.replaceState = replaceState;
      window.removeEventListener("popstate", check);
      uninstallActions();
    };
  }, []);

  if (!notice) return null;
  return (
    <div
      role="status"
      className="animate-rise fixed inset-x-4 bottom-4 z-50 mx-auto max-w-sm rounded-xl bg-brand-900 px-4 py-3 text-center text-sm text-white shadow-lg sm:inset-x-auto sm:right-4"
    >
      {notice === "on" ? "✓ 這個瀏覽器的瀏覽不會再算進流量" : "✓ 已恢復計算這個瀏覽器的瀏覽"}
    </div>
  );
}
