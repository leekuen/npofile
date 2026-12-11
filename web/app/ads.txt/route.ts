import { ADSENSE_CLIENT, adsTxt } from "@/lib/ads";

// LK-289：AdSense 要求網站根目錄有 ads.txt 宣告授權的廣告賣方。發布商 ID 是 build 時寫進來的公開值，
// 沒設就回 404（跟沒有這個檔一樣）。
export function GET() {
  const body = adsTxt(ADSENSE_CLIENT);
  if (!body) return new Response("Not Found", { status: 404 });
  return new Response(body, { headers: { "Content-Type": "text/plain; charset=utf-8" } });
}
