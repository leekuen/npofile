// LK-210：App 內建瀏覽器偵測與「用瀏覽器開啟」的網址。
// Google 禁止在 App 內嵌的瀏覽器（WebView）登入（disallowed_useragent），按了只會看到錯誤頁，
// 所以在這些 App 裡不顯示 Google 按鈕，改引導用外部瀏覽器開同一頁。

export type InAppKind = "line" | "android" | "ios" | "other";

// Instagram、Facebook（FBAN/FBAV/FB_IAB/FBIOS）、Messenger（MessengerForiOS／Orca）、LINE、Threads（Barcelona）、
// X／Twitter、TikTok（musical_ly／BytedanceWebview／TikTok）、微信、KakaoTalk、Snapchat、Pinterest、LinkedIn App，
// 以及 Android 一般 WebView（UA 的 "; wv)"）
const IN_APP_UA =
  /Instagram|FBAN|FBAV|FB_IAB|FBIOS|FB4A|Messenger|Orca-Android|\bLine\/|Threads|Barcelona|Twitter|TwitterAndroid|musical_ly|BytedanceWebview|TikTok|MicroMessenger|KAKAOTALK|Snapchat|Pinterest|LinkedInApp|; wv\)/i;

/** 這個 UA 是不是 App 內建瀏覽器；是的話回傳該用哪一種「開外部瀏覽器」的方式，不是回 null */
export function detectInApp(ua: string): InAppKind | null {
  if (!ua || !IN_APP_UA.test(ua)) return null;
  if (/\bLine\//i.test(ua)) return "line";
  if (/Android/i.test(ua)) return "android";
  if (/iPhone|iPad|iPod/i.test(ua)) return "ios";
  return "other";
}

/** 手機或平板（一般瀏覽器）：GIS 用 redirect 模式。iPadOS 的 Safari 會自稱 Mac，用觸控點數補判 */
export function isMobileBrowser(ua: string, maxTouchPoints = 0): boolean {
  if (/Android|iPhone|iPad|iPod|Mobile/i.test(ua)) return true;
  return /Macintosh/i.test(ua) && maxTouchPoints > 1;
}

/** LINE：網址加 openExternalBrowser=1，LINE 就會改用手機預設瀏覽器開 */
export function lineExternalUrl(href: string): string {
  const url = new URL(href);
  url.searchParams.set("openExternalBrowser", "1");
  return url.toString();
}

/** Android：intent:// 叫 Chrome 開同一頁；沒裝 Chrome 時改開 browser_fallback_url（同一頁、交給系統預設瀏覽器）。
 *  intent 網址的 # 後面是 Intent 參數，原頁的 #錨點不能放進去（fallback 網址裡有完整原址） */
export function androidChromeIntent(href: string): string {
  const url = new URL(href);
  const scheme = url.protocol.replace(":", "");
  return (
    `intent://${url.host}${url.pathname}${url.search}` +
    `#Intent;scheme=${scheme};package=com.android.chrome;S.browser_fallback_url=${encodeURIComponent(href)};end`
  );
}

/** 從外部瀏覽器開回來後，網址上的 openExternalBrowser 參數不用留著（分享出去也比較乾淨） */
export function withoutExternalParam(href: string): string | null {
  const url = new URL(href);
  if (!url.searchParams.has("openExternalBrowser")) return null;
  url.searchParams.delete("openExternalBrowser");
  return url.pathname + url.search + url.hash;
}
