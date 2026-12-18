import { connection } from "next/server";

import { CHUNKED, chunkOf, pageEntries, parseSitemapFile, renderUrlset, xmlResponse } from "@/lib/sitemaps";

// LK-304：網站地圖子檔 /sitemaps/pages.xml、/sitemaps/orgs-N.xml、/sitemaps/donors-N.xml（說明見 lib/sitemaps.ts）。
// 不認得的檔名、或超出現有分塊數的編號回 404。
export async function GET(_req: Request, ctx: { params: Promise<{ file: string }> }) {
  await connection();
  const parsed = parseSitemapFile((await ctx.params).file);
  if (!parsed) return new Response("Not Found", { status: 404 });
  if (parsed.kind === "pages") return xmlResponse(renderUrlset(await pageEntries()));
  const items = chunkOf(await CHUNKED[parsed.kind](), parsed.part);
  if (parsed.part > 1 && items.length === 0) return new Response("Not Found", { status: 404 });
  return xmlResponse(renderUrlset(items));
}
