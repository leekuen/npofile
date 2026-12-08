// 給 AI 助理的 MCP 伺服器（LK-178）：make test-web
// 走真的 MCP 入口（JSON-RPC 打 handleMcpPost，跟 app/mcp/route.ts 同一支），只把後端換成假的。
import assert from "node:assert/strict";
import { test } from "node:test";

import { DISCLAIMER, handleMcpPost, mcpMethodNotAllowed, v1Headers, type McpDeps, type V1Response } from "./mcp-server.ts";
import { orgMarkdown } from "./org-markdown.ts";

const SITE = "https://npofile.example";

const org = {
  ubn: "72818419",
  name: "財團法人均一平台教育基金會",
  city: "臺北市",
  org_type: "財團法人",
  status: "active" as const,
  status_label: "營運中",
  registered_address: "臺北市某路 1 號",
  website: "https://www.junyiacademy.org",
  mission: { summary: "", intro: [] } as never,
  public_raised: { total: 3000, permit: 3000, crowdfunding: 0, crowdfunding_counted: 0 },
  grants: [] as never,
  penalty_count_5y: 0,
  penalty_major_count: 0,
  penalties: [] as never,
  updated_at: "2026-12-01T03:00:00+08:00",
  levels: { level: 2, medal: "銀", layers: [] } as never,
  annual_records: [] as never,
  financials: [] as never,
  corporate_donors: { donors: [], total: 0, count: 0 } as never,
  categories: { fields: [], targets: [] } as never,
  since_roc_year: 110,
  has_data: true,
};
const SUMMARY_MD = orgMarkdown(org, `${SITE}/orgs/72818419`);

function orgRow(i: number) {
  return {
    ubn: String(10000000 + i),
    name: `測試基金會${i}`,
    county: "臺北市",
    primary_field: { code: "edu", label: "教育" },
    disclosure_level: 4,
    public_raised_5y: 1000 * i,
    url: `${SITE}/orgs/${10000000 + i}`,
  };
}

const meta = { data_date: "2026-12-01", source_url: `${SITE}/` };

function fakeDeps(routes: Record<string, V1Response>, calls: string[] = []): McpDeps {
  return {
    async v1(path) {
      calls.push(path);
      const key = Object.keys(routes).find((k) => path === k || path.startsWith(k + "?"));
      return key ? routes[key] : { status: 404, body: { error: { code: "not_found", message: "找不到這筆資料。" } } };
    },
    async orgMarkdown(ubn) {
      return ubn === "72818419" ? SUMMARY_MD : null;
    },
    siteUrl: (p) => `${SITE}${p}`,
  };
}

let nextId = 1;
async function rpc(deps: McpDeps, method: string, params: object = {}) {
  const req = new Request("http://localhost/mcp", {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json, text/event-stream", "Mcp-Protocol-Version": "2025-06-18" },
    body: JSON.stringify({ jsonrpc: "2.0", id: nextId++, method, params }),
  });
  const res = await handleMcpPost(req, deps);
  assert.equal(res.status, 200);
  assert.equal(res.headers.get("access-control-allow-origin"), "*");
  // eslint-disable-next-line @typescript-eslint/no-explicit-any -- JSON-RPC 回應的形狀依方法而定，測試裡直接斷言
  return (await res.json()) as { result?: any; error?: unknown };
}

async function call(deps: McpDeps, name: string, args: object = {}) {
  const body = await rpc(deps, "tools/call", { name, arguments: args });
  assert.ok(body.result, JSON.stringify(body));
  return { text: body.result.content[0].text as string, isError: Boolean(body.result.isError) };
}

test("initialize：伺服器名稱與說明（列事實、不背書）", async () => {
  const body = await rpc(fakeDeps({}), "initialize", {
    protocolVersion: "2025-06-18",
    capabilities: {},
    clientInfo: { name: "test", version: "1" },
  });
  assert.equal(body.result.serverInfo.name, "NPOFile 非營利檔案");
  assert.match(body.result.instructions, /只列事實、不替組織打分數或背書/);
  assert.ok(body.result.capabilities.tools);
});

test("tools/list：5 個工具，全部標唯讀", async () => {
  const body = await rpc(fakeDeps({}), "tools/list");
  const tools = body.result.tools as { name: string; annotations: { readOnlyHint: boolean; destructiveHint: boolean } }[];
  assert.deepEqual(
    tools.map((t) => t.name).sort(),
    ["get_donor", "get_organization", "list_categories", "search_donors", "search_organizations"],
  );
  for (const t of tools) {
    assert.equal(t.annotations.readOnlyHint, true, t.name);
    assert.equal(t.annotations.destructiveHint, false, t.name);
  }
});

test("get_organization：內容就是 summary.md，最後附資料日期、來源、提醒", async () => {
  const calls: string[] = [];
  const deps = fakeDeps(
    { "/orgs/72818419": { status: 200, body: { meta: { data_date: "2026-12-01", source_url: `${SITE}/orgs/72818419` }, data: {} } } },
    calls,
  );
  const { text, isError } = await call(deps, "get_organization", { ubn: "72818419" });
  assert.equal(isError, false);
  assert.ok(text.startsWith(SUMMARY_MD.trimEnd()), "開頭要是 summary.md 全文");
  assert.ok(text.includes(`${SITE}/orgs/72818419`), "附組織頁網址");
  assert.match(text, /資料日期：2026-12-01\n來源：https:\/\/npofile\.example\/orgs\/72818419\n/);
  assert.ok(text.trimEnd().endsWith(DISCLAIMER));
  assert.deepEqual(calls, ["/orgs/72818419"], "只打 v1 一次（限次只算一次）");
});

test("get_organization：查無統編、統編格式錯，都回中文訊息（不是例外）", async () => {
  const missing = await call(fakeDeps({}), "get_organization", { ubn: "12345678" });
  assert.equal(missing.isError, true);
  assert.match(missing.text, /^查無統一編號 12345678 的組織。/);
  const bad = await call(fakeDeps({}), "get_organization", { ubn: "均一" });
  assert.equal(bad.isError, true);
  assert.match(bad.text, /^統一編號要是 8 碼數字/);
});

test("限次：v1 回 429 時，每個工具都回「請稍後再試」", async () => {
  const limited: V1Response = { status: 429, body: { error: { code: "rate_limited", message: "請求太頻繁，請 30 秒後再試" } } };
  const deps = fakeDeps({ "/orgs": limited, "/orgs/72818419": limited, "/donors": limited, "/donors/1": limited, "/taxonomy": limited });
  for (const [name, args] of [
    ["search_organizations", { q: "均一" }],
    ["get_organization", { ubn: "72818419" }],
    ["search_donors", { q: "台積電" }],
    ["get_donor", { id: 1 }],
    ["list_categories", {}],
  ] as const) {
    const { text, isError } = await call(deps, name, args);
    assert.equal(isError, true, name);
    assert.match(text, /請稍後再試/, name);
  }
});

test("search_organizations：超過 10 筆只列 10 筆，附「還有 N 筆」與網站搜尋網址", async () => {
  const calls: string[] = [];
  const deps = fakeDeps(
    { "/orgs": { status: 200, body: { meta, count: 25, results: Array.from({ length: 20 }, (_, i) => orgRow(i + 1)) } } },
    calls,
  );
  const { text } = await call(deps, "search_organizations", { q: "兒少", county: "臺北市", level: 4 });
  assert.equal(calls[0], `/orgs?q=${encodeURIComponent("兒少")}&county=${encodeURIComponent("臺北市")}&level=4`);
  assert.match(text, /^找到 25 個組織，列出前 10 個：/);
  assert.ok(text.includes("10. 測試基金會10（統一編號 10000010）"));
  assert.ok(!text.includes("測試基金會11"), "第 11 筆以後不回");
  assert.ok(text.includes("揭露層級：鑽石級｜近 5 年公開募款：10,000 元"));
  assert.ok(
    text.includes(
      `還有 15 筆，請縮小條件或到網站看：${SITE}/?mode=db&q=${encodeURIComponent("兒少")}&city=${encodeURIComponent("臺北市")}&level=4`,
    ),
  );
  assert.ok(text.trimEnd().endsWith(DISCLAIMER));
});

test("search_organizations：10 筆以內不附「還有」", async () => {
  const deps = fakeDeps({ "/orgs": { status: 200, body: { meta, count: 2, results: [orgRow(1), orgRow(2)] } } });
  const { text } = await call(deps, "search_organizations", { q: "測試" });
  assert.match(text, /^找到 2 個組織：/);
  assert.ok(!text.includes("還有"));
});

test("search_donors 與 get_donor：企業與團體、附捐款企業頁網址", async () => {
  const donor = {
    id: 7, name: "測試股份有限公司", kind_label: "企業", ubn: "22099131", total_5y: 500000, org_count: 12, donation_count: 30,
    url: `${SITE}/donors/7`,
  };
  const orgs = Array.from({ length: 12 }, (_, i) => ({
    ubn: String(10000000 + i), name: `受贈基金會${i + 1}`, total: 10000, count: 1, years: [114], url: `${SITE}/orgs/${10000000 + i}`,
  }));
  const deps = fakeDeps({
    "/donors": { status: 200, body: { meta, count: 1, results: [donor] } },
    "/donors/7": { status: 200, body: { meta, data: { ...donor, registered_name: donor.name, since_roc_year: 110, organizations: orgs } } },
  });
  const list = await call(deps, "search_donors", { q: "測試", kind: "company" });
  assert.ok(list.text.includes("1. 測試股份有限公司（編號 7，統一編號 22099131）｜企業｜近 5 年捐款合計：500,000 元｜捐給 12 個組織"));
  const one = await call(deps, "get_donor", { id: "7" });
  assert.ok(one.text.includes("10. 受贈基金會10"));
  assert.ok(!one.text.includes("受贈基金會11"));
  assert.ok(one.text.includes(`還有 2 個組織，請到網站看：${SITE}/donors/7`));
  const missing = await call(deps, "get_donor", { id: 99 });
  assert.match(missing.text, /^查無編號 99 的捐款企業或團體/);
});

test("get_donor：v1 只回前 10 個受贈組織時（LK-256），「還有 N 個」照 total_orgs 算", async () => {
  const donor = {
    id: 8, name: "大企業股份有限公司", kind_label: "企業", ubn: "", total_5y: 900000, org_count: 63, donation_count: 80,
    url: `${SITE}/donors/8`,
  };
  const orgs = Array.from({ length: 10 }, (_, i) => ({
    ubn: String(20000000 + i), name: `受贈協會${i + 1}`, total: 10000, count: 1, years: [114], url: `${SITE}/orgs/${20000000 + i}`,
  }));
  const deps = fakeDeps({
    "/donors/8": {
      status: 200,
      body: { meta, data: { ...donor, registered_name: "", since_roc_year: 110, organizations: orgs, total_orgs: 63 } },
    },
  });
  const one = await call(deps, "get_donor", { id: 8 });
  assert.ok(one.text.includes("## 捐給哪些組織（依金額前 10 個）"));
  assert.ok(one.text.includes("10. 受贈協會10"));
  assert.ok(one.text.includes(`還有 53 個組織，請到網站看：${SITE}/donors/8`));
});

test("list_categories：列出領域、細項與服務對象代碼", async () => {
  const deps = fakeDeps({
    "/taxonomy": {
      status: 200,
      body: {
        meta,
        data: {
          fields: [{ code: "edu", label: "教育", count: 1200, subs: [{ code: "edu_child", label: "兒少教育", count: 300 }] }],
          targets: [{ code: "children", label: "兒少", count: 800 }],
        },
      },
    },
  });
  const { text } = await call(deps, "list_categories");
  assert.ok(text.includes("- edu：教育，1,200 個組織"));
  assert.ok(text.includes("  - edu_child：兒少教育，300 個組織"));
  assert.ok(text.includes("- children：兒少，800 個組織"));
});

test("後端連不上：回「請稍後再試」，不丟例外", async () => {
  const deps: McpDeps = { ...fakeDeps({}), v1: async () => Promise.reject(new Error("ECONNREFUSED")) };
  const { text, isError } = await call(deps, "search_organizations", { q: "x" });
  assert.equal(isError, true);
  assert.match(text, /請稍後再試/);
});

test("帶給 v1 的標頭：真實訪客 IP、沒有站內密鑰", () => {
  const h = v1Headers(new Headers({ "CF-Connecting-IP": "203.0.113.9", "X-Internal-Token": "smuggled" }));
  assert.equal(h["CF-Connecting-IP"], "203.0.113.9");
  assert.ok(!Object.keys(h).some((k) => k.toLowerCase() === "x-internal-token"));
  // 沒有 CF-Connecting-IP（站內直連）也要帶一個，否則 v1 會當成站內請求而免限次
  assert.equal(v1Headers(new Headers())["CF-Connecting-IP"], "mcp-unknown");
});

test("GET 回 405（無狀態，不開伺服器端串流）", async () => {
  const res = mcpMethodNotAllowed();
  assert.equal(res.status, 405);
  assert.equal(res.headers.get("allow"), "POST, OPTIONS");
});
