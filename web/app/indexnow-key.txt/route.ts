import { INDEXNOW_KEY } from "@/lib/site";

// LK-148：IndexNow 金鑰檔。後端每天 indexnow_ping 通知 Bing 等搜尋引擎時附上這個網址，對方來讀同一串字確認網站是我們的
export function GET() {
  return new Response(INDEXNOW_KEY, { headers: { "Content-Type": "text/plain; charset=utf-8" } });
}
