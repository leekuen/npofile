// Google Analytics 4（LK-208）：評估 ID 是公開值，build 時寫進前台（compose 由 .env 的 GA_MEASUREMENT_ID 帶入）。
// 沒設、或不像 G- 開頭的評估 ID ＝ 不載入 GA4，網站跟沒接一樣。

const RAW_ID = (process.env.NEXT_PUBLIC_GA_MEASUREMENT_ID ?? "").trim();

/** 合格的評估 ID，例 G-ABC123XYZ；不合格回空字串 */
export function normalizeMeasurementId(raw: string): string {
  const id = raw.trim().toUpperCase();
  return /^G-[A-Z0-9]{4,20}$/.test(id) ? id : "";
}

export const GA_MEASUREMENT_ID = normalizeMeasurementId(RAW_ID);

type Gtag = (...args: unknown[]) => void;

/** 送一個 GA4 事件；GA4 沒載入（沒設 ID、?notrack=1、被擋）就什麼都不做 */
export function gaEvent(name: string, params: Record<string, string> = {}) {
  const gtag = (globalThis as { gtag?: Gtag }).gtag;
  if (typeof gtag !== "function") return;
  try {
    gtag("event", name, params);
  } catch {
    // 統計失敗不能影響使用者操作
  }
}

/** 事件名與參數名：GA4 只收英數與底線、字母開頭、最長 40 字 */
const NAME_RE = /^[a-z][a-z0-9_]{0,39}$/;

/**
 * 從被點的元素往上找 data-track 標記（LK-208）：
 *   <a data-track="donate_click" data-track-org_id="00968923" data-track-location="hero">
 * → ["donate_click", { org_id: "00968923", location: "hero" }]。
 * 標記是共用的：LK-207（自建統計的關鍵動作）之後也讀同一組，按鈕不用再改。
 */
export function readTrackMark(target: EventTarget | null): [string, Record<string, string>] | null {
  // 不用 instanceof Element：文字節點、SVG 也可能是點擊目標，有 closest 就能往上找
  const el = target && typeof (target as Element).closest === "function" ? (target as Element).closest("[data-track]") : null;
  if (!el) return null;
  const name = el.getAttribute("data-track") ?? "";
  if (!NAME_RE.test(name)) return null;
  const params: Record<string, string> = {};
  for (const attr of Array.from(el.attributes)) {
    if (!attr.name.startsWith("data-track-")) continue;
    const key = attr.name.slice("data-track-".length);
    if (NAME_RE.test(key)) params[key] = attr.value.slice(0, 100);
  }
  return [name, params];
}
