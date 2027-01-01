import { GUIDES, guidePath } from "@/lib/guides";
import { getPressIndex, getSitemapDonors, getSitemapOrgs, getSitemapPoliticians, getTaxonomy, getTopics } from "@/lib/server-api";
import { absoluteUrl } from "@/lib/site";
import { topicPath } from "@/lib/topics";

// LK-304：網站地圖拆成「索引＋分類子檔」。
// /sitemap.xml 是索引（搜尋控制台與 robots.txt 都已指向它，網址不變），底下：
//   /sitemaps/pages.xml        固定頁、指南、新聞室、領域頁、主題頁、排行、年度報告、政治人物頁
//   /sitemaps/orgs-1.xml …     有資料的組織頁
//   /sitemaps/donors-1.xml …   捐款企業頁
// 拆開的理由：(1) 單檔上限 5 萬個網址，捐款企業頁 12/18 已 4.2 萬、整份 4.9 萬，快超過；
// (2) 搜尋控制台可以按子檔看收錄率，組織頁不再淹在捐款企業頁裡。
// 每檔最多 CHUNK 個，超過就自動多一個檔（orgs-2.xml…），不用改程式。
// 後端哪一段讀不到就略過那一段（索引照列、子檔回空清單），不回 500——沿用 LK-79 的做法。

export const SITEMAP_CHUNK = 40_000;

export interface SitemapEntry {
  url: string;
  lastModified?: string;
}

async function safe<T>(load: () => Promise<T>, fallback: T): Promise<T> {
  try {
    return await load();
  } catch {
    return fallback;
  }
}

const STATIC_PAGES = ["/", "/about", "/data", "/penalty-levels", "/diamond", "/donors", "/politicians", "/for-orgs", "/support", "/funder-list", "/orgs/apply", "/privacy", "/terms", "/developers"];

/** 固定頁與各種列表頁（數量少，一個檔） */
export async function pageEntries(): Promise<SitemapEntry[]> {
  const [taxonomy, topics, press, politicians] = await Promise.all([
    safe(getTaxonomy, null),
    safe(getTopics, null),
    safe(getPressIndex, null),
    safe(getSitemapPoliticians, []), // LK-227
  ]);
  const topicPaths = (topics?.topics ?? []).map((t) => topicPath(t.field, t.city)).filter((p): p is string => p !== null);
  const categoryCodes = taxonomy
    ? [...taxonomy.fields.flatMap((f) => [f, ...f.subs]), ...taxonomy.targets].filter((c) => c.count > 0).map((c) => c.code)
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
    ...politicians.map((p) => ({ url: absoluteUrl(`/politicians/${p.id}`) })),
  ];
}

/** 有資料的組織頁（LK-79） */
export async function orgEntries(): Promise<SitemapEntry[]> {
  const orgs = await safe(getSitemapOrgs, []);
  return orgs.map((o) => ({ url: absoluteUrl(`/orgs/${o.ubn}`), lastModified: o.updated_at }));
}

/** 捐款企業頁（LK-148） */
export async function donorEntries(): Promise<SitemapEntry[]> {
  const donors = await safe(getSitemapDonors, []);
  return donors.map((d) => ({
    url: absoluteUrl(`/donors/${d.id}`),
    ...(d.last_donated_on ? { lastModified: d.last_donated_on } : {}),
  }));
}

export const CHUNKED = { orgs: orgEntries, donors: donorEntries } as const;
export type ChunkedKind = keyof typeof CHUNKED;

/** 子檔檔名；分塊的從 1 起算 */
export function sitemapPath(kind: "pages" | ChunkedKind, part?: number): string {
  return kind === "pages" ? "/sitemaps/pages.xml" : `/sitemaps/${kind}-${part}.xml`;
}

/** 「orgs-2.xml」→ { kind: "orgs", part: 2 }；「pages.xml」→ { kind: "pages" }；其他 → null */
export function parseSitemapFile(file: string): { kind: "pages" } | { kind: ChunkedKind; part: number } | null {
  if (file === "pages.xml") return { kind: "pages" };
  const m = /^(orgs|donors)-([1-9]\d{0,3})\.xml$/.exec(file);
  if (!m) return null;
  return { kind: m[1] as ChunkedKind, part: Number(m[2]) };
}

export function chunkCount(total: number): number {
  return Math.max(1, Math.ceil(total / SITEMAP_CHUNK));
}

export function chunkOf<T>(items: T[], part: number): T[] {
  return items.slice((part - 1) * SITEMAP_CHUNK, part * SITEMAP_CHUNK);
}

function escapeXml(s: string): string {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&apos;");
}

function lastmod(value: string | undefined): string {
  return value ? `\n<lastmod>${escapeXml(value)}</lastmod>` : "";
}

export function renderUrlset(entries: SitemapEntry[]): string {
  const body = entries.map((e) => `<url>\n<loc>${escapeXml(e.url)}</loc>${lastmod(e.lastModified)}\n</url>`).join("\n");
  return `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${body}\n</urlset>\n`;
}

export function renderIndex(entries: SitemapEntry[]): string {
  const body = entries.map((e) => `<sitemap>\n<loc>${escapeXml(e.url)}</loc>${lastmod(e.lastModified)}\n</sitemap>`).join("\n");
  return `<?xml version="1.0" encoding="UTF-8"?>\n<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${body}\n</sitemapindex>\n`;
}

/** 這一批裡最新的 lastModified（拿來當子檔在索引裡的 lastmod）；都沒有就不給 */
export function newest(entries: SitemapEntry[]): string | undefined {
  let best: string | undefined;
  for (const e of entries) if (e.lastModified && (!best || e.lastModified > best)) best = e.lastModified;
  return best;
}

export function xmlResponse(xml: string, status = 200): Response {
  return new Response(xml, { status, headers: { "Content-Type": "application/xml; charset=utf-8" } });
}
