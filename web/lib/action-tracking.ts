/**
 * 關鍵動作統計（LK-207）：換分頁、去官網捐款、其他外連、分享推薦小卡、搜尋結果點擊，送給 /api/ev。
 *
 * 不改各頁元件：整頁一個點擊監聽（捕獲階段，click＋中鍵 auxclick），靠既有連結網址與少數 data 屬性判斷：
 * - `data-track="donate_click"`：「去官網捐款」按鈕（org-give.tsx；跟 GA4 的 LK-208 共用同一個標記）
 * - `data-track-share="open|download|share|copy"`：推薦小卡的按鈕（recommend-card-modal.tsx）
 * - `data-track-page-share="line|facebook|messenger|threads|x|copy"`：分享視窗的按鈕（share-button.tsx，LK-263）；組織、捐款企業、領域頁都算，不再算成外連
 * - 搜尋結果：組織列表那一區（`section[aria-labelledby="org-list-title"]`，org-search.tsx）裡指到 /orgs/<統編> 的連結
 * - 「你可能在找」：零結果救援區裡 `data-rescue-suggest` 清單的組織連結（search-rescue.tsx，LK-252）
 * - `data-track-unlock`：同議題資助者的解鎖按鈕「認領這個組織頁」（peer-funders.tsx，LK-255）
 * 換分頁靠網址：同一個 /orgs/<統編> 的 ?tab= 變了才算（由 page-view-tracker 的換頁監聽呼叫）。
 * 外連只送網域，不送完整網址。同一頁同一動作只送一次；後端另有 30 分鐘去重與每日上限。
 */

export type ActionEvent =
  | { kind: "tab"; ubn: string; tab: string }
  | { kind: "donate" | "outbound"; ubn: string; host: string }
  | { kind: "share"; ubn: string; method: string }
  | { kind: "page_share"; ubn: string; channel: string; page: string }
  | { kind: "unlock_click"; ubn: string }
  | SearchClick;

/** rescue_click：零結果救援區「你可能在找」的第幾個（LK-252） */
export type SearchClick = { kind: "search_click" | "rescue_click"; ubn: string; q: string; rank: number };

const ORG_PATH = /^\/orgs\/(\d{8})\/?$/;
const SEARCH_PAGES = new Set(["/", "/diamond"]);
const SHARE_METHODS = new Set(["open", "download", "share", "copy"]);
const PAGE_SHARE_CHANNELS = new Set(["line", "facebook", "messenger", "threads", "x", "copy"]);
/** 有分享按鈕的頁（LK-262）：組織、捐款企業、領域 */
const SHARE_PAGE = /^\/(?:orgs\/\d{8}|donors\/\d+|categories\/[A-Za-z0-9._-]+)$/;
/** org-search.tsx 每頁筆數：第 2 頁第 1 筆＝21 */
export const SEARCH_PAGE_SIZE = 20;
export const SEARCH_LIST_SELECTOR = 'section[aria-labelledby="org-list-title"]';

/** 組織頁的統編；不是組織頁回空字串 */
export function orgUbn(pathname: string): string {
  return ORG_PATH.exec(pathname)?.[1] ?? "";
}

/** 組織頁目前的分頁代號：沒帶 ?tab= 就是總覽 */
export function orgTab(search: string): string {
  return new URLSearchParams(search).get("tab") || "overview";
}

/** 網址換了之後：同一個組織頁、分頁不同 → 換分頁事件；其他回 null */
export function tabChange(prev: { pathname: string; search: string }, next: { pathname: string; search: string }): ActionEvent | null {
  const ubn = orgUbn(next.pathname);
  if (!ubn || ubn !== orgUbn(prev.pathname)) return null;
  const tab = orgTab(next.search);
  return tab === orgTab(prev.search) ? null : { kind: "tab", ubn, tab };
}

/** 點到的連結（已解析成絕對網址）→ 外連事件；本站、mailto、tel 這類回 null */
export function outboundEvent(href: URL, here: URL, donate: boolean): ActionEvent | null {
  if (href.origin === here.origin || !/^https?:$/.test(href.protocol) || !href.hostname) return null;
  const ubn = orgUbn(here.pathname);
  if (donate && ubn) return { kind: "donate", ubn, host: href.hostname };
  return { kind: "outbound", ubn, host: href.hostname };
}

/** 搜尋結果點擊：在有關鍵字的搜尋頁、點的是組織頁連結。index 從 0 起算（這一頁的第幾個） */
export function searchClickEvent(href: URL, here: URL, index: number): SearchClick | null {
  const ubn = orgUbn(href.pathname);
  const q = here.searchParams.get("q")?.trim() ?? "";
  if (href.origin !== here.origin || !ubn || !q || !SEARCH_PAGES.has(here.pathname) || index < 0) return null;
  const page = Math.max(1, Number(here.searchParams.get("page")) || 1);
  return { kind: "search_click", ubn, q: q.slice(0, 100), rank: (page - 1) * SEARCH_PAGE_SIZE + index + 1 };
}

/** 零結果時點「你可能在找」（LK-252）：同搜尋結果點擊，但不分頁、另一種動作，後台用來看搜不到的字有沒有被建議救回 */
export function rescueClickEvent(href: URL, here: URL, index: number): SearchClick | null {
  const e = searchClickEvent(href, here, index);
  return e && { ...e, kind: "rescue_click", rank: index + 1 };
}

/** 同議題資助者解鎖按鈕（LK-255）：只在組織頁上算 */
export function unlockEvent(here: URL): ActionEvent | null {
  const ubn = orgUbn(here.pathname);
  return ubn ? { kind: "unlock_click", ubn } : null;
}

export function shareEvent(method: string | undefined, here: URL): ActionEvent | null {
  const ubn = orgUbn(here.pathname);
  return ubn && method && SHARE_METHODS.has(method) ? { kind: "share", ubn, method } : null;
}

/** 分享視窗的按鈕（LK-263）：頁面只收有分享按鈕的那三種，路徑去掉結尾斜線 */
export function pageShareEvent(channel: string | undefined, here: URL): ActionEvent | null {
  const page = here.pathname.replace(/\/+$/, "");
  if (!channel || !PAGE_SHARE_CHANNELS.has(channel) || !SHARE_PAGE.test(page)) return null;
  return { kind: "page_share", ubn: orgUbn(page), channel, page };
}

/** 同一頁同一動作只送一次的鍵 */
export function eventKey(e: ActionEvent): string {
  return JSON.stringify(e);
}

function send(event: ActionEvent) {
  const body = JSON.stringify(event);
  try {
    if (navigator.sendBeacon?.("/api/ev", new Blob([body], { type: "text/plain" }))) return;
    void fetch("/api/ev", { method: "POST", body, keepalive: true, headers: { "Content-Type": "text/plain" } }).catch(() => {});
  } catch {
    // 統計失敗不能影響使用者
  }
}

/** 點擊 → 事件（只讀 DOM，不攔、不改預設行為） */
function eventFromClick(target: EventTarget | null): ActionEvent | null {
  if (!(target instanceof Element)) return null;
  const here = new URL(location.href);
  const pageShareEl = target.closest<HTMLElement>("[data-track-page-share]");
  if (pageShareEl) return pageShareEvent(pageShareEl.dataset.trackPageShare, here);
  const shareEl = target.closest<HTMLElement>("[data-track-share]");
  if (shareEl) return shareEvent(shareEl.dataset.trackShare, here);
  if (target.closest("[data-track-unlock]")) return unlockEvent(here);
  const a = target.closest<HTMLAnchorElement>("a[href]");
  if (!a) return null;
  let href: URL;
  try {
    href = new URL(a.href, here);
  } catch {
    return null;
  }
  const out = outboundEvent(href, here, a.dataset.track === "donate_click");
  if (out) return out;
  const list = a.closest(SEARCH_LIST_SELECTOR);
  if (!list) return null;
  const li = a.closest("li");
  const index = li?.parentElement ? Array.prototype.indexOf.call(li.parentElement.children, li) : -1;
  // 零結果救援區（LK-204）的「你可能在找」也在這一區裡，但不是搜尋結果，另記一種動作（LK-252）；救援區裡其他連結（領域、申請收錄）不記
  if (a.closest("[data-search-rescue]")) return a.closest("[data-rescue-suggest]") ? rescueClickEvent(href, here, index) : null;
  return searchClickEvent(href, here, index);
}

/**
 * 開始聽關鍵動作；回傳 [網址換了時要呼叫的函式, 解除監聽]。
 * 呼叫端（PageViewTracker）已排除 ?notrack=1 的自己人。
 */
export function installActionTracking(): [() => void, () => void] {
  let last = { pathname: location.pathname, search: location.search };
  let sent = new Set<string>();

  const emit = (e: ActionEvent | null) => {
    if (!e) return;
    // 分享按鈕每按一次都算（LK-263）；其他動作同一頁只送一次
    if (e.kind !== "page_share") {
      const key = eventKey(e);
      if (sent.has(key)) return;
      sent.add(key);
    }
    send(e);
  };

  const onUrlChange = () => {
    const next = { pathname: location.pathname, search: location.search };
    if (next.pathname !== last.pathname) sent = new Set();
    else emit(tabChange(last, next));
    last = next;
  };

  const onClick = (ev: MouseEvent) => {
    if (ev.type === "auxclick" && ev.button !== 1) return; // 只算中鍵（開新分頁）
    try {
      emit(eventFromClick(ev.target));
    } catch {
      // 統計失敗不能影響點擊
    }
  };

  document.addEventListener("click", onClick, true);
  document.addEventListener("auxclick", onClick, true);
  return [
    onUrlChange,
    () => {
      document.removeEventListener("click", onClick, true);
      document.removeEventListener("auxclick", onClick, true);
    },
  ];
}
