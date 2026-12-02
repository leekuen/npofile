// 網址安全判斷（LK-154）：登入後跳轉只回站內頁；連結只給 http(s)、站內路徑與 mailto/tel。

// 只拿來解析相對路徑用的假網域；比對的是「解析完還在不在同一個網域」，跟本站真正網域無關
const BASE = "https://site.invalid";
const CONTROL_OR_BACKSLASH = /[\u0000-\u001f\u007f\\]/;

/** 登入／註冊完要跳去哪：只收站內路徑，保留 path＋search＋hash；其他一律回首頁 */
export function safeNext(next: string | null | undefined): string {
  if (!next || !next.startsWith("/") || CONTROL_OR_BACKSLASH.test(next)) return "/";
  let url: URL;
  let decoded: string;
  try {
    url = new URL(next, BASE);
    decoded = decodeURIComponent(url.pathname);
  } catch {
    return "/";
  }
  if (url.origin !== BASE) return "/";
  // %09、%5C 這類編碼過的控制字元／反斜線，或解碼後變成 // 開頭的，都不收
  if (CONTROL_OR_BACKSLASH.test(decoded) || decoded.startsWith("//")) return "/";
  return url.pathname + url.search + url.hash;
}

/** 這個 href 能不能做成連結：http(s)、mailto、tel、站內路徑（/、#、? 開頭） */
export function isSafeHref(href: string): boolean {
  if (CONTROL_OR_BACKSLASH.test(href)) return false;
  if (/^(https?:\/\/|mailto:|tel:)/i.test(href)) return true;
  if (href.startsWith("#") || href.startsWith("?")) return true;
  return href.startsWith("/") && !href.startsWith("//");
}

export function isExternalHref(href: string): boolean {
  return /^https?:\/\//i.test(href);
}
