import type { MetadataRoute } from "next";
import { connection } from "next/server";

import { getSitemapDonors, getSitemapOrgs, getTaxonomy } from "@/lib/server-api";
import { absoluteUrl } from "@/lib/site";

// LK-79：固定頁面＋有資料的組織頁；LK-148 再加領域頁（有組織的大類、小類、服務對象）與捐款企業頁。
// 全部加起來約 8 千個，一個檔就放得下（上限 5 萬）。
// 建置時後端還沒起來，所以每次請求才去讀（connection）；後端哪一段讀不到就略過那一段，不回 500。
const STATIC_PAGES = ["/", "/about", "/penalty-levels", "/diamond", "/donors", "/for-orgs"];

async function safe<T>(load: () => Promise<T>, fallback: T): Promise<T> {
  try {
    return await load();
  } catch {
    return fallback;
  }
}

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  await connection();
  const [orgs, donors, taxonomy] = await Promise.all([
    safe(getSitemapOrgs, []),
    safe(getSitemapDonors, []),
    safe(getTaxonomy, null),
  ]);
  const categoryCodes = taxonomy
    ? [
        ...taxonomy.fields.flatMap((f) => [f, ...f.subs]),
        ...taxonomy.targets,
      ]
        .filter((c) => c.count > 0)
        .map((c) => c.code)
    : [];
  return [
    ...STATIC_PAGES.map((path) => ({ url: absoluteUrl(path) })),
    ...categoryCodes.map((code) => ({ url: absoluteUrl(`/categories/${code}`) })),
    ...orgs.map((o) => ({ url: absoluteUrl(`/orgs/${o.ubn}`), lastModified: o.updated_at })),
    ...donors.map((d) => ({
      url: absoluteUrl(`/donors/${d.id}`),
      ...(d.last_donated_on ? { lastModified: d.last_donated_on } : {}),
    })),
  ];
}
