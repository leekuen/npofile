import { connection } from "next/server";

import { absoluteUrl } from "@/lib/site";
import { CHUNKED, type ChunkedKind, chunkCount, chunkOf, newest, renderIndex, type SitemapEntry, sitemapPath, xmlResponse } from "@/lib/sitemaps";

// LK-304：/sitemap.xml 改成網站地圖索引，列出 /sitemaps/ 底下的分類子檔（說明見 lib/sitemaps.ts）。
// 建置時後端還沒起來，所以每次請求才去讀（connection）。
export async function GET() {
  await connection();
  const kinds = Object.keys(CHUNKED) as ChunkedKind[];
  const lists = await Promise.all(kinds.map((k) => CHUNKED[k]()));
  const entries: SitemapEntry[] = [{ url: absoluteUrl(sitemapPath("pages")) }];
  kinds.forEach((kind, i) => {
    const items = lists[i];
    for (let part = 1; part <= chunkCount(items.length); part++) {
      const last = newest(chunkOf(items, part));
      entries.push({ url: absoluteUrl(sitemapPath(kind, part)), ...(last ? { lastModified: last } : {}) });
    }
  });
  return xmlResponse(renderIndex(entries));
}
