import type { MetadataRoute } from "next";
import { connection } from "next/server";

import { getPressIndex, getSitemapDonors, getSitemapOrgs, getSitemapPoliticians, getTaxonomy, getTopics } from "@/lib/server-api";
import { GUIDES, guidePath } from "@/lib/guides";
import { absoluteUrl } from "@/lib/site";
import { topicPath } from "@/lib/topics";

// LK-79：固定頁面＋有資料的組織頁；LK-148 再加領域頁（有組織的大類、小類、服務對象）與捐款企業頁。
// LK-165 再加主題落地頁（內容夠厚的領域×縣市約 50 頁、年度募款排行 5 頁）。
// 全部加起來約 8 千個，一個檔就放得下（上限 5 萬）。
// 建置時後端還沒起來，所以每次請求才去讀（connection）；後端哪一段讀不到就略過那一段，不回 500。
const STATIC_PAGES = ["/", "/about", "/data", "/penalty-levels", "/diamond", "/donors", "/politicians", "/for-orgs", "/support", "/orgs/apply", "/privacy", "/terms", "/developers"];

async function safe<T>(load: () => Promise<T>, fallback: T): Promise<T> {
  try {
    return await load();
  } catch {
    return fallback;
  }
}

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  await connection();
  const [orgs, donors, taxonomy, topics, press, politicians] = await Promise.all([
    safe(getSitemapOrgs, []),
    safe(getSitemapDonors, []),
    safe(getTaxonomy, null),
    safe(getTopics, null),
    safe(getPressIndex, null),
    safe(getSitemapPoliticians, []), // LK-227
  ]);
  const topicPaths = (topics?.topics ?? []).map((t) => topicPath(t.field, t.city)).filter((p): p is string => p !== null);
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
    { url: absoluteUrl("/cite") }, // LK-180
    // LK-251：捐款指南（內容在程式碼裡，lastModified 用最後檢查日期）
    { url: absoluteUrl("/guides") },
    ...GUIDES.map((g) => ({ url: absoluteUrl(guidePath(g.slug)), lastModified: g.checked })),
    // LK-189：新聞室與已發布的新聞稿（草稿後端就不給）
    { url: absoluteUrl("/press"), ...(press?.releases[0] ? { lastModified: press.releases[0].published_at } : {}) },
    ...(press?.releases ?? []).map((r) => ({ url: absoluteUrl(`/press/${r.slug}`), lastModified: r.updated_at })),
    ...categoryCodes.map((code) => ({ url: absoluteUrl(`/categories/${code}`) })),
    ...topicPaths.map((path) => ({ url: absoluteUrl(path) })),
    ...(topics?.ranking_years ?? []).map((y) => ({ url: absoluteUrl(`/rankings/${y.year}`) })),
    ...(topics?.ranking_years ?? []).map((y) => ({ url: absoluteUrl(`/reports/${y.year}`) })), // LK-303
    ...orgs.map((o) => ({ url: absoluteUrl(`/orgs/${o.ubn}`), lastModified: o.updated_at })),
    ...donors.map((d) => ({
      url: absoluteUrl(`/donors/${d.id}`),
      ...(d.last_donated_on ? { lastModified: d.last_donated_on } : {}),
    })),
    ...politicians.map((p) => ({ url: absoluteUrl(`/politicians/${p.id}`) })),
  ];
}
