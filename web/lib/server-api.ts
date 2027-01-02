import "server-only";

import { permanentRedirect } from "next/navigation";
import { cache } from "react";

import type {
  CategoryOverview,
  DonorDetail,
  DonorCredited,
  DonorMoved,
  Discover,
  DonorSummaryRow,
  FieldPicks,
  Filters,
  Guide,
  GuidePool,
  ListCards,
  OpenData,
  OrgDetail,
  FunderLists,
  OrgShareCard,
  OrgSuggestion,
  PoliticianDetail,
  PoliticianListRow,
  PoliticianOrg,
  OrgSummary,
  Page,
  SimilarOrgs,
  Stats,
  Taxonomy,
  Topics,
  YearRanking,
} from "./types";
import type { YearReport } from "./report";
import type { PressDetail, PressIndex } from "./press";

const API_BASE = process.env.API_BASE ?? "http://127.0.0.1:8000";
// LK-151：伺服器端產生頁面打的 API 帶站內密鑰，後端不算進公開 API 限次（全站流量都從這裡出去，算進去會被自己擋掉）
const INTERNAL_API_TOKEN = process.env.INTERNAL_API_TOKEN ?? "";
const HEADERS: Record<string, string> = INTERNAL_API_TOKEN
  ? { Accept: "application/json", "X-Internal-Token": INTERNAL_API_TOKEN }
  : { Accept: "application/json" };

export class ApiUnavailableError extends Error {}

async function get<T>(path: string): Promise<T | null> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, { headers: HEADERS });
  } catch (e) {
    throw new ApiUnavailableError(`無法連線到後端：${(e as Error).message}`);
  }
  if (res.status === 404) return null;
  if (!res.ok) throw new ApiUnavailableError(`後端回應 ${res.status}`);
  return (await res.json()) as T;
}

export async function getStats() {
  return (await get<Stats>("/api/stats"))!;
}

/** 付費名單介紹頁（LK-354）：上架的領域、各有幾家，加上一個領域前 3 家的範例；口徑同匯出檔 */
export async function getFunderLists() {
  return get<FunderLists>("/api/funder-list");
}

/** 開放資料目前這一版（LK-175）；還沒產生過回 null */
export async function getOpenData() {
  const d = await get<OpenData>("/api/open-data");
  return d && d.available ? d : null;
}

export async function getFilters() {
  return (await get<Filters>("/api/filters"))!;
}

export interface OrgQuery {
  q?: string;
  city?: string;
  status?: string;
  ordering?: string;
  field?: string;
  sub?: string;
  target?: string;
  /** 揭露層級 0～4（鑽石級專頁用 4） */
  level?: string;
  /** 揭露層級下限（「金以上」＝3，LK-93） */
  level_min?: string;
  /** 裁罰篩選（LK-145）：major｜any｜none；ptype 是裁罰類型，只跟 major／any 一起用 */
  penalty?: string;
  ptype?: string;
  page?: string;
}

export async function listOrgs(query: OrgQuery) {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) if (v) params.set(k, v);
  const page = await get<Page<OrgSummary>>(`/api/orgs?${params}`);
  // 頁碼超出範圍時 DRF 回 404，當成空結果
  return page ?? { count: 0, next: null, previous: null, results: [] };
}

/** 搜尋零結果時的「你可能在找」（LK-204）：放寬比對最多 5 筆；讀不到就當沒有，不擋整頁 */
export async function getOrgSuggestions(q: string): Promise<OrgSuggestion[]> {
  try {
    const d = await get<{ results: OrgSuggestion[] }>(`/api/orgs-suggest?${new URLSearchParams({ q })}`);
    return d?.results ?? [];
  } catch {
    return [];
  }
}

// 同一次請求裡 generateMetadata 與頁面都要讀（LK-79）：用 React cache 只打一次後端
export const getOrg = cache(async (ubn: string) => {
  if (!/^\d{8}$/.test(ubn)) return null;
  return get<OrgDetail>(`/api/orgs/${ubn}`);
});

/** 組織頁「同樣做 XX 的組織」（LK-205）：沒有回 null */
export async function getSimilarOrgs(ubn: string) {
  if (!/^\d{8}$/.test(ubn)) return null;
  return (await get<{ similar: SimilarOrgs | null }>(`/api/orgs/${ubn}/similar`))?.similar ?? null;
}

/** 分享預覽圖（LK-95）與推薦小卡（AGY-01）：只拿圖上要用的幾個欄位 */
export async function getOrgShareCard(ubn: string) {
  if (!/^\d{8}$/.test(ubn)) return null;
  return get<OrgShareCard>(`/api/orgs/${ubn}/share`);
}

/** 組織標誌 PNG（AGY-01 產圖用）：向後端要 ?format=png 轉好的 PNG，轉成 data URI；拿不到回 null 讓小卡退回字母章 */
export async function getOrgLogoPngDataUri(logoUrl: string | null | undefined): Promise<string | null> {
  if (!logoUrl || !logoUrl.startsWith("/api/orgs/")) return null;
  const sep = logoUrl.includes("?") ? "&" : "?";
  try {
    const res = await fetch(`${API_BASE}${logoUrl}${sep}format=png`, {
      headers: INTERNAL_API_TOKEN ? { "X-Internal-Token": INTERNAL_API_TOKEN } : undefined,
    });
    if (!res.ok) return null;
    const ct = res.headers.get("content-type") ?? "";
    if (!ct.includes("image/png")) return null;
    const buf = Buffer.from(await res.arrayBuffer());
    return `data:image/png;base64,${buf.toString("base64")}`;
  } catch {
    return null;
  }
}

/** sitemap.xml 用（LK-79）：有資料的組織統編與更新時間 */
export async function getSitemapOrgs() {
  const data = await get<{ results: { ubn: string; updated_at: string }[] }>("/api/sitemap/orgs");
  return data?.results ?? [];
}

/** sitemap.xml 用（LK-148）：公開的捐款企業頁編號與最近一筆捐款日 */
export async function getSitemapDonors() {
  const data = await get<{ results: { id: number; last_donated_on: string | null }[] }>("/api/sitemap/donors");
  return data?.results ?? [];
}

export interface DonorQuery {
  q?: string;
  kind?: string;
  /** "1"：排行算進政策性捐助（信用保證基金等，LK-144）；預設不算 */
  policy?: string;
  page?: string;
}

export async function listDonors(query: DonorQuery) {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) if (v) params.set(k, v);
  // credited：關鍵字對到、捐款記在子公司名下的母公司（LK-357），不在 results 與 count 裡
  const page = await get<Page<DonorSummaryRow> & { credited?: DonorCredited[] }>(`/api/donors?${params}`);
  return page ?? { count: 0, next: null, previous: null, results: [] };
}

// generateMetadata 與頁面都要讀（LK-138）：同 getOrg 用 React cache，同一次請求只打一次後端
const readDonor = cache(async (id: string) => {
  if (!/^\d+$/.test(id)) return null;
  const data = await get<DonorDetail | DonorMoved | { credited_to: DonorCredited }>(`/api/donors/${id}`);
  // 管理員合併掉的捐款人（LK-144）：舊網址永久轉到保留的那筆
  if (data && "moved_to" in data) permanentRedirect(`/donors/${data.moved_to}`);
  return data;
});

/** 有捐款紀錄的企業頁資料；沒有的、或捐款都記在子公司名下的（見 getDonorCredited）回 null */
export async function getDonor(id: string): Promise<DonorDetail | null> {
  const data = await readDonor(id);
  return data && !("credited_to" in data) ? data : null;
}

/** 捐款都記在子公司名下的母公司（LK-357）：給說明頁用；不是這種回 null */
export async function getDonorCredited(id: string): Promise<DonorCredited | null> {
  const data = await readDonor(id);
  return data && "credited_to" in data ? data.credited_to : null;
}

/** 政治人物頁（LK-227）：沒有公開捐款紀錄或被隱藏的後端回 404 → null */
export const getPolitician = cache(async (id: string) => {
  if (!/^\d+$/.test(id)) return null;
  return get<PoliticianDetail>(`/api/politicians/${id}`);
});

/** 政治人物列表（LK-229）：q＝名字包含、name＝完整姓名相符；只回有捐款紀錄的人 */
export async function listPoliticians(params: { q?: string; name?: string } = {}) {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v) as [string, string][]).toString();
  const data = await get<{ results: PoliticianListRow[] }>(`/api/politicians${qs ? `?${qs}` : ""}`);
  return data?.results ?? [];
}

/** 跟著政治人物一起捐（LK-235） */
export async function listPoliticianOrgs() {
  const data = await get<{ results: PoliticianOrg[] }>("/api/politicians/orgs");
  return data?.results ?? [];
}

/** sitemap.xml 用（LK-227）：有捐款紀錄的政治人物頁 */
export async function getSitemapPoliticians() {
  const data = await get<{ results: { id: number }[] }>("/api/sitemap/politicians");
  return data?.results ?? [];
}

export async function getTaxonomy() {
  return (await get<Taxonomy>("/api/taxonomy"))!;
}

export const getCategory = cache(async (code: string) => {
  if (!/^[a-z.]+$/.test(code)) return null;
  return get<CategoryOverview>(`/api/categories/${code}`);
});

/** 主題落地頁清單（LK-165）：同一次請求裡 metadata、頁面、其他縣市連結都要讀，只打一次後端 */
export const getTopics = cache(async () => (await get<Topics>("/api/topics"))!);

/** 最近一個已經過完的年度（今年的報告數字還在變）；沒有就用最新一年；讀不到年份回 null，連到報告的那一格不出現 */
export async function latestReportYear(): Promise<number | null> {
  try {
    const years = (await getTopics()).ranking_years.map((y) => y.year);
    if (!years.length) return null;
    const thisRocYear = new Date().getFullYear() - 1911;
    const done = years.filter((y) => y < thisRocYear);
    return Math.max(...(done.length ? done : years));
  } catch (e) {
    if (e instanceof ApiUnavailableError) return null;
    throw e;
  }
}

export const getYearRanking = cache(async (year: string) => {
  if (!/^\d{3}$/.test(year)) return null;
  return get<YearRanking>(`/api/rankings/${year}`);
});

/** 年度公益勸募數據報告（LK-303）：年度範圍同排行頁，不在範圍回 null（404） */
export const getYearReport = cache(async (year: string) => {
  if (!/^\d{3}$/.test(year)) return null;
  return get<YearReport>(`/api/reports/${year}`);
});

export async function getDiscover() {
  return (await get<Discover>("/api/home/discover"))!;
}

export async function getGuide(care = "") {
  const q = care ? `?${new URLSearchParams({ care })}` : "";
  return (await get<Guide>(`/api/home/guide${q}`))!;
}

/** 「再推薦三個」（LK-80）：領域 pick 第 round 輪的三個；不認得的領域回 null */
export async function getGuidePool(pick: string, care = "", round = 0) {
  const params = new URLSearchParams({ pick, round: String(round) });
  if (care) params.set("care", care);
  return (await get<{ pool: GuidePool | null }>(`/api/home/guide/pool?${params}`))?.pool ?? null;
}

/** 指定名單的推薦卡（LK-259 捐款指南）：照給的順序、查不到的跳過 */
export async function getListCards(ubns: readonly string[], field: string) {
  const params = new URLSearchParams({ ubn: ubns.join(","), field });
  return (await get<ListCards>(`/api/orgs-cards?${params}`))!;
}

export async function getFieldPicks(query: OrgQuery) {
  const params = new URLSearchParams();
  for (const k of ["field", "sub", "target", "city", "status"] as const) if (query[k]) params.set(k, query[k]!);
  return (await get<{ picks: FieldPicks | null }>(`/api/home/picks?${params}`))?.picks ?? null;
}

/** 新聞室（LK-189）：已發布的新聞稿＋媒體素材文字 */
export async function getPressIndex() {
  return (await get<PressIndex>("/api/press"))!;
}

/** 單篇新聞稿；草稿或不存在回 null（頁面回 404） */
export async function getPressRelease(slug: string) {
  if (!/^[a-z0-9-]{1,80}$/.test(slug)) return null;
  return get<PressDetail>(`/api/press/${slug}`);
}
