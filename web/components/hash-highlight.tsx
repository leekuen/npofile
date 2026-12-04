"use client";

import { useEffect } from "react";

/**
 * 網址 #錨點解碼後的 id；不是合法的百分比編碼（例：`#%`）就回空字串＝當作沒有錨點（LK-211）。
 * decodeURIComponent 遇到壞編碼會丟 URIError，沒接住會讓整頁在瀏覽器端報錯。
 */
function hashId(): string {
  try {
    return decodeURIComponent(window.location.hash.slice(1));
  } catch {
    return "";
  }
}

/**
 * 從首頁卡片連到 `?tab=projects#p-<編號>` 時，把那一筆捲到眼前並框起來。
 * 站內換頁不會觸發瀏覽器的 :target，所以自己找、自己標（data-highlight）。
 */
export function HashHighlight() {
  useEffect(() => {
    function apply() {
      document.querySelectorAll("[data-highlight]").forEach((el) => el.removeAttribute("data-highlight"));
      const id = hashId();
      const el = id ? document.getElementById(id) : null;
      if (!el) return;
      el.setAttribute("data-highlight", "");
      el.scrollIntoView({ block: "start" });
    }
    apply();
    window.addEventListener("hashchange", apply);
    return () => window.removeEventListener("hashchange", apply);
  }, []);
  return null;
}

/**
 * 串流載入的內容（Suspense 裡）出現後，再捲到網址的 #錨點一次（LK-167）。
 * 例：組織頁「為什麼」連到 /about#public-raised，瀏覽器先找錨點時內容還沒到，會停在頁首。
 * 放在 Suspense 裡面，跟內容一起渲染；只捲動、不加框。
 */
export function ScrollToHash() {
  useEffect(() => {
    const id = hashId();
    const el = id ? document.getElementById(id) : null;
    // 標題的 scroll-margin 會扣掉固定頂列的高度
    if (el) el.scrollIntoView({ block: "start" });
  }, []);
  return null;
}
