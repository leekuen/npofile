import { connection } from "next/server";

import { pressRss } from "@/lib/press";
import { getPressIndex } from "@/lib/server-api";
import { SITE_NAME, SITE_URL } from "@/lib/site";

// LK-189：新聞室 RSS 2.0（最近 20 篇已發布的新聞稿）；後端讀不到回 503，不送空頻道騙訂閱者
export async function GET() {
  await connection();
  let rows;
  try {
    rows = (await getPressIndex()).releases;
  } catch {
    return new Response("新聞室暫時讀不到，請稍後再試。", { status: 503, headers: { "Content-Type": "text/plain; charset=utf-8" } });
  }
  return new Response(pressRss(SITE_URL, SITE_NAME, rows), {
    headers: { "Content-Type": "application/rss+xml; charset=utf-8", "Cache-Control": "public, max-age=600" },
  });
}
