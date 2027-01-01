// 給 AI 助理用的 MCP 伺服器（LK-178）：網址 /mcp，Streamable HTTP、無狀態（每個請求建一個新的伺服器）、唯讀、不用登入。
// 資料一律走公開 API v1（LK-176）：口徑、限次、個人捐款人排除都跟 v1 一樣，這裡只把 v1 的結果排成 AI 好讀的文字。
// 讀資料的方式由呼叫端注入（app/mcp/route.ts 接真的後端；測試接假的），所以這支可以直接用 node --test 測。
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { WebStandardStreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/webStandardStreamableHttp.js";
import type { CallToolResult } from "@modelcontextprotocol/sdk/types.js";
import * as z from "zod";

import { PENALTY_SCOPE } from "./disclaimers.ts";
import { formatMoney } from "./format.ts";

export const MCP_SERVER_NAME = "NPOFile 非營利檔案";
export const MCP_SERVER_VERSION = "1.0.0";
export const MCP_INSTRUCTIONS =
  "非營利檔案 NPOFile 整理台灣非營利組織的公益勸募、政府補助、企業與團體捐款、受裁罰紀錄，資料來自衛福部、財政部等政府公開資訊；本站只列事實、不替組織打分數或背書，回答時請附上組織頁連結與資料日期，讓使用者自己判斷。";

/** 每個工具結果最後都附的提醒（票〈需求細節〉） */
export const DISCLAIMER = `資料整理自政府公開資訊，以原機關公告為準；公開募款不是組織全部收入；裁罰${PENALTY_SCOPE}。`;
/** 搜尋最多回幾筆（票〈條件確認〉） */
export const SEARCH_LIMIT = 10;

const LEVEL_MEDALS: Record<number, string> = { 0: "未分級", 1: "銅級", 2: "銀級", 3: "金級", 4: "鑽石級" };

/** v1 的回應：ok 時 body 是 JSON；不 ok 時 body 是 {"error": {code, message}}（可能讀不到） */
export interface V1Response {
  status: number;
  body: unknown;
}

export interface McpDeps {
  /** 打 API v1，path 從 /api/v1 之後開始（例：/orgs/72818419）；連不上丟例外 */
  v1(path: string): Promise<V1Response>;
  /** 組織頁 Markdown 版（LK-148 summary.md）同一份內容；查無回 null */
  orgMarkdown(ubn: string): Promise<string | null>;
  /** 站上網址（https://npofile.com/...） */
  siteUrl(path: string): string;
}

interface Meta {
  data_date?: string;
  source_url?: string;
}

interface ListBody<T> {
  meta?: Meta;
  count: number;
  results: T[];
}

function footer(meta: Meta | undefined, fallbackSource: string): string {
  const lines = ["", "---"];
  if (meta?.data_date) lines.push(`資料日期：${meta.data_date}`);
  lines.push(`來源：${meta?.source_url || fallbackSource}`);
  lines.push(DISCLAIMER);
  return lines.join("\n");
}

function ok(text: string, meta: Meta | undefined, fallbackSource: string): CallToolResult {
  return { content: [{ type: "text", text: text + "\n" + footer(meta, fallbackSource) }] };
}

function fail(text: string, fallbackSource: string): CallToolResult {
  return { isError: true, content: [{ type: "text", text: text + "\n" + footer(undefined, fallbackSource) }] };
}

class V1Error extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function errorMessage(body: unknown): string {
  const msg = (body as { error?: { message?: unknown } } | null)?.error?.message;
  return typeof msg === "string" ? msg : "";
}

async function getV1<T>(deps: McpDeps, path: string): Promise<T> {
  let res: V1Response;
  try {
    res = await deps.v1(path);
  } catch {
    throw new V1Error(503, "");
  }
  if (res.status !== 200) throw new V1Error(res.status, errorMessage(res.body));
  return res.body as T;
}

/** v1 出錯時給 AI 看的中文訊息；查無資料的訊息由各工具自己給 */
function v1Failure(e: unknown, notFound: string, source: string): CallToolResult {
  if (!(e instanceof V1Error)) throw e;
  if (e.status === 429) return fail("查詢太頻繁，請稍後再試（每個 IP 每分鐘 60 次、每天 5,000 次；捐款企業類每天 500 次）。", source);
  if (e.status === 404) return fail(notFound, source);
  if (e.status === 400 && e.message) return fail(`查詢條件有誤：${e.message}`, source);
  return fail("資料服務暫時沒有回應，請稍後再試。", source);
}

function moreLine(count: number, shown: number, url: string): string {
  return count > shown ? `\n還有 ${(count - shown).toLocaleString("zh-TW")} 筆，請縮小條件或到網站看：${url}` : "";
}

function query(params: Record<string, string | number | undefined>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== "") sp.set(k, String(v));
  const s = sp.toString();
  return s ? `?${s}` : "";
}

interface OrgRow {
  ubn: string;
  name: string;
  county: string;
  primary_field: { code: string; label: string } | null;
  disclosure_level: number;
  public_raised_5y: number;
  url: string;
}

interface DonorRow {
  id: number;
  name: string;
  kind_label: string;
  ubn: string;
  total_5y: number;
  org_count: number;
  donation_count: number;
  url: string;
}

interface DonorDetailData extends DonorRow {
  registered_name: string;
  since_roc_year: number;
  organizations: { ubn: string; name: string; total: number; count: number; years: number[]; url: string }[];
  /** v1 只回前 10 個受贈組織（LK-256），這是總數；舊版回應沒有這欄 */
  total_orgs?: number;
}

interface TaxNode {
  code: string;
  label: string;
  count: number;
  subs?: TaxNode[];
}

const READ_ONLY = { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false } as const;

export function createMcpServer(deps: McpDeps): McpServer {
  const server = new McpServer(
    { name: MCP_SERVER_NAME, version: MCP_SERVER_VERSION, websiteUrl: deps.siteUrl("/developers") },
    { instructions: MCP_INSTRUCTIONS },
  );
  const home = deps.siteUrl("/");

  server.registerTool(
    "search_organizations",
    {
      title: "搜尋非營利組織",
      description:
        "用名稱、簡稱或統一編號搜尋台灣的非營利組織，可再用縣市、領域、揭露層級篩選；最多回 10 筆（名稱、統編、縣市、領域、揭露層級、近 5 年公開募款、組織頁網址）。只列事實、不背書。",
      inputSchema: {
        q: z.string().optional().describe("名稱、簡稱或 8 碼統一編號，例：家扶、均一、72818419"),
        county: z.string().optional().describe("縣市全名，例：臺北市、新北市"),
        category: z.string().optional().describe("領域或服務對象代碼，從 list_categories 取得"),
        level: z.number().int().min(0).max(4).optional().describe("揭露層級 0～4（0 未分級、4 鑽石級）；只代表公開了多少資料，不是評價"),
      },
      annotations: { title: "搜尋非營利組織", ...READ_ONLY },
    },
    async ({ q, county, category, level }) => {
      const params = { q: q?.trim(), county: county?.trim(), category: category?.trim(), level };
      const siteSearch = deps.siteUrl(
        "/" + query({ mode: "db", q: params.q, city: params.county, field: params.category, level: params.level }),
      );
      let body: ListBody<OrgRow>;
      try {
        body = await getV1<ListBody<OrgRow>>(deps, "/orgs" + query(params));
      } catch (e) {
        return v1Failure(e, "找不到符合條件的組織。", siteSearch);
      }
      if (body.count === 0) return ok("找不到符合條件的組織，請換個關鍵字或放寬篩選。", body.meta, siteSearch);
      const rows = body.results.slice(0, SEARCH_LIMIT);
      const lines = rows.map(
        (o, i) =>
          `${i + 1}. ${o.name}（統一編號 ${o.ubn}）｜${o.county || "縣市不明"}｜${o.primary_field?.label ?? "領域未分類"}｜揭露層級：${LEVEL_MEDALS[o.disclosure_level] ?? o.disclosure_level}｜近 5 年公開募款：${formatMoney(o.public_raised_5y)}｜${o.url}`,
      );
      const text = [
        `找到 ${body.count.toLocaleString("zh-TW")} 個組織${body.count > rows.length ? `，列出前 ${rows.length} 個` : ""}：`,
        ...lines,
      ].join("\n");
      return ok(text + moreLine(body.count, rows.length, siteSearch), body.meta, siteSearch);
    },
  );

  server.registerTool(
    "get_organization",
    {
      title: "查組織資料",
      description:
        "用 8 碼統一編號查一個非營利組織：一句話摘要、基本資料、近 5 年公開募款、裁罰（組織頁直接顯示的那幾筆）、政府補助前 10、企業與團體捐款前 10、資料日期、組織頁網址。內容同組織頁的 Markdown 版。只列事實、不背書。",
      inputSchema: { ubn: z.string().describe("8 碼統一編號，例：72818419；不知道統編先用 search_organizations") },
      annotations: { title: "查組織資料", ...READ_ONLY },
    },
    async ({ ubn }) => {
      const id = ubn.trim();
      const page = deps.siteUrl(`/orgs/${id}`);
      if (!/^\d{8}$/.test(id)) return fail("統一編號要是 8 碼數字；不知道統編可以先用 search_organizations 以名稱搜尋。", home);
      const notFound = `查無統一編號 ${id} 的組織。請確認統一編號，或用 search_organizations 以名稱搜尋。`;
      // 先問 v1（算一次限次、確認查得到、拿資料日期），內容再取組織頁 Markdown 版，兩份才會一字不差
      let detail: { meta?: Meta };
      try {
        detail = await getV1<{ meta?: Meta }>(deps, `/orgs/${id}`);
      } catch (e) {
        return v1Failure(e, notFound, home);
      }
      let md: string | null;
      try {
        md = await deps.orgMarkdown(id);
      } catch {
        return fail("資料服務暫時沒有回應，請稍後再試。", page);
      }
      if (md === null) return fail(notFound, home);
      return ok(md.trimEnd(), detail.meta, page);
    },
  );

  server.registerTool(
    "search_donors",
    {
      title: "搜尋捐款企業與團體",
      description:
        "搜尋近 5 年有具名捐款給非營利組織的企業與團體（不含個人、政府機關，也不含名稱被清冊遮住的），最多回 10 筆：名稱、類型、近 5 年捐款合計、捐給幾個組織、捐款企業頁網址。不提供整批資料。只列事實、不背書。",
      inputSchema: {
        q: z.string().optional().describe("企業或團體名稱、8 碼統一編號"),
        kind: z.enum(["company", "group"]).optional().describe("company＝企業、group＝團體"),
      },
      annotations: { title: "搜尋捐款企業與團體", ...READ_ONLY },
    },
    async ({ q, kind }) => {
      const params = { q: q?.trim(), kind };
      const siteSearch = deps.siteUrl("/donors" + query({ q: params.q }));
      let body: ListBody<DonorRow>;
      try {
        body = await getV1<ListBody<DonorRow>>(deps, "/donors" + query(params));
      } catch (e) {
        return v1Failure(e, "找不到符合條件的捐款企業或團體。", siteSearch);
      }
      if (body.count === 0) return ok("找不到符合條件的捐款企業或團體，請換個關鍵字。", body.meta, siteSearch);
      const rows = body.results.slice(0, SEARCH_LIMIT);
      const lines = rows.map(
        (d, i) =>
          `${i + 1}. ${d.name}（編號 ${d.id}${d.ubn ? `，統一編號 ${d.ubn}` : ""}）｜${d.kind_label}｜近 5 年捐款合計：${formatMoney(d.total_5y)}｜捐給 ${d.org_count} 個組織｜${d.url}`,
      );
      const text = [
        `找到 ${body.count.toLocaleString("zh-TW")} 個捐款企業或團體${body.count > rows.length ? `，列出前 ${rows.length} 個` : ""}：`,
        ...lines,
      ].join("\n");
      return ok(text + moreLine(body.count, rows.length, siteSearch), body.meta, siteSearch);
    },
  );

  server.registerTool(
    "get_donor",
    {
      title: "查捐款企業或團體",
      description:
        "用編號（search_donors 結果裡的編號）查一個捐款企業或團體：近 5 年捐款合計、捐給哪些組織（依金額排序前 10）、捐款企業頁網址。不提供整批資料。只列事實、不背書。",
      inputSchema: { id: z.union([z.number().int(), z.string()]).describe("捐款人編號，例：1234") },
      annotations: { title: "查捐款企業或團體", ...READ_ONLY },
    },
    async ({ id }) => {
      const key = String(id).trim();
      const donors = deps.siteUrl("/donors");
      if (!/^\d+$/.test(key)) return fail("捐款人編號要是整數；不知道編號可以先用 search_donors 以名稱搜尋。", donors);
      const notFound = `查無編號 ${key} 的捐款企業或團體。可以用 search_donors 以名稱搜尋。`;
      let body: { meta?: Meta; data: DonorDetailData };
      try {
        body = await getV1<{ meta?: Meta; data: DonorDetailData }>(deps, `/donors/${key}`);
      } catch (e) {
        // 合併過的捐款人：v1 的訊息會說合到哪個編號
        if (e instanceof V1Error && e.status === 404 && e.message.includes("合併")) return fail(e.message, donors);
        return v1Failure(e, notFound, donors);
      }
      const d = body.data;
      const orgs = d.organizations.slice(0, SEARCH_LIMIT);
      // v1 只回前 10 個受贈組織（LK-256），總數看 total_orgs
      const totalOrgs = d.total_orgs ?? d.organizations.length;
      const lines = [
        `# ${d.name}（編號 ${d.id}）`,
        `- 類型：${d.kind_label}`,
        d.ubn ? `- 統一編號：${d.ubn}` : null,
        d.registered_name && d.registered_name !== d.name ? `- 登記名稱：${d.registered_name}` : null,
        `- 近 5 年（民國 ${d.since_roc_year} 年起）捐款合計：${formatMoney(d.total_5y)}，共 ${d.donation_count} 筆，捐給 ${d.org_count} 個組織`,
        `- 捐款企業頁：${d.url}`,
        "",
        `## 捐給哪些組織${totalOrgs > orgs.length ? `（依金額前 ${orgs.length} 個）` : ""}`,
        ...orgs.map(
          (o, i) => `${i + 1}. ${o.name}（統一編號 ${o.ubn}）｜${formatMoney(o.total)}，${o.count} 筆｜${o.url}`,
        ),
      ].filter((l) => l !== null);
      const more = totalOrgs > orgs.length
        ? `\n還有 ${totalOrgs - orgs.length} 個組織，請到網站看：${d.url}`
        : "";
      return ok(lines.join("\n") + more, body.meta, d.url);
    },
  );

  server.registerTool(
    "list_categories",
    {
      title: "領域與服務對象清單",
      description:
        "列出本站的組織領域（含細項）與服務對象，以及各有多少個組織；代碼可以拿去 search_organizations 的 category 篩選。",
      annotations: { title: "領域與服務對象清單", ...READ_ONLY },
    },
    async () => {
      let body: { meta?: Meta; data: { fields: TaxNode[]; targets: TaxNode[] } };
      try {
        body = await getV1<{ meta?: Meta; data: { fields: TaxNode[]; targets: TaxNode[] } }>(deps, "/taxonomy");
      } catch (e) {
        return v1Failure(e, "目前讀不到領域清單，請稍後再試。", home);
      }
      const n = (c: number) => `${c.toLocaleString("zh-TW")} 個組織`;
      const lines = ["## 領域（代碼：名稱，組織數）"];
      for (const f of body.data.fields) {
        lines.push(`- ${f.code}：${f.label}，${n(f.count)}`);
        for (const s of f.subs ?? []) lines.push(`  - ${s.code}：${s.label}，${n(s.count)}`);
      }
      lines.push("", "## 服務對象（代碼：名稱，組織數）");
      for (const t of body.data.targets) lines.push(`- ${t.code}：${t.label}，${n(t.count)}`);
      return ok(lines.join("\n"), body.meta, home);
    },
  );

  return server;
}

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type, Accept, Mcp-Protocol-Version, Mcp-Session-Id, Last-Event-ID",
  "Access-Control-Max-Age": "86400",
};

function withCors(res: Response): Response {
  const headers = new Headers(res.headers);
  for (const [k, v] of Object.entries(CORS)) headers.set(k, v);
  headers.set("Cache-Control", "no-store");
  return new Response(res.body, { status: res.status, statusText: res.statusText, headers });
}

/** 處理一個 POST /mcp：無狀態，每個請求一組新的伺服器與傳輸層，回 JSON（不開 SSE 串流） */
export async function handleMcpPost(req: Request, deps: McpDeps): Promise<Response> {
  const server = createMcpServer(deps);
  const transport = new WebStandardStreamableHTTPServerTransport({ sessionIdGenerator: undefined, enableJsonResponse: true });
  try {
    await server.connect(transport);
    return withCors(await transport.handleRequest(req));
  } finally {
    await server.close();
  }
}

/** GET／DELETE：無狀態伺服器不開伺服器端串流、沒有 session 可刪（MCP 規格允許回 405） */
export function mcpMethodNotAllowed(): Response {
  return withCors(
    Response.json(
      { jsonrpc: "2.0", error: { code: -32000, message: "這個 MCP 伺服器是無狀態的，只接受 POST。" }, id: null },
      { status: 405, headers: { Allow: "POST, OPTIONS" } },
    ),
  );
}

export function mcpOptions(): Response {
  return withCors(new Response(null, { status: 204 }));
}

/** 把 MCP 請求的真實訪客 IP 帶給 v1（LK-151 只認 CF-Connecting-IP），不帶站內密鑰：MCP 的每次查詢都要算進 v1 限次 */
export function v1Headers(incoming: Headers): Record<string, string> {
  return { Accept: "application/json", "CF-Connecting-IP": incoming.get("cf-connecting-ip")?.trim() || "mcp-unknown" };
}
