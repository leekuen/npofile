import type { MetadataRoute } from "next";
import { connection } from "next/server";

import { getSitemapOrgs } from "@/lib/server-api";
import { absoluteUrl } from "@/lib/site";

// LK-79：固定頁面＋有資料的組織頁（約 6 千個，一個檔就放得下；上限 5 萬由後端控）。
// 建置時後端還沒起來，所以每次請求才去讀（connection）；後端掛掉時至少回固定頁面，不回 500。
const STATIC_PAGES = ["/", "/about", "/penalty-levels", "/diamond", "/donors", "/for-orgs"];

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  await connection();
  const pages: MetadataRoute.Sitemap = STATIC_PAGES.map((path) => ({ url: absoluteUrl(path) }));
  let orgs: { ubn: string; updated_at: string }[] = [];
  try {
    orgs = await getSitemapOrgs();
  } catch {
    orgs = [];
  }
  return [
    ...pages,
    ...orgs.map((o) => ({ url: absoluteUrl(`/orgs/${o.ubn}`), lastModified: o.updated_at })),
  ];
}
