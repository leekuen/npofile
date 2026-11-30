"use client";

import { useEffect } from "react";

function send(path: string, referrer: string) {
  const body = JSON.stringify({ path, referrer });
  try {
    if (navigator.sendBeacon?.("/api/pv", new Blob([body], { type: "text/plain" }))) return;
    void fetch("/api/pv", { method: "POST", body, keepalive: true, headers: { "Content-Type": "text/plain" } }).catch(() => {});
  } catch {
    // 統計失敗不能影響使用者看頁面
  }
}

/**
 * 網站流量（LK-94）：每換一頁送一筆給 /api/pv，不渲染任何東西、不設 cookie。
 *
 * 不用 usePathname：它在動態路由要包 <Suspense>，實測組織頁的那一塊要等使用者點了東西才 hydrate，
 * 只看一頁就走的人會漏記。改成掛載時記第一頁，之後聽 history（Next 站內換頁用 pushState／replaceState）。
 * 只有路徑變了才送：同頁換分頁（?tab=）不算新的一頁。
 * 外站來源（document.referrer）只在第一頁送：站內換頁時它不會變，每頁都送會把整趟都算成「從 Google 來」。
 */
export function PageViewTracker() {
  useEffect(() => {
    let last = location.pathname;
    send(last, document.referrer);

    const check = () => {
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
    };
  }, []);

  return null;
}
