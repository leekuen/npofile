import { connection } from "next/server";

import { handleMcpPost, mcpMethodNotAllowed, mcpOptions, v1Headers, type McpDeps } from "@/lib/mcp-server";
import { orgMarkdown } from "@/lib/org-markdown";
import { getOrg } from "@/lib/server-api";
import { absoluteUrl } from "@/lib/site";

// LK-178：給 AI 助理的 MCP 伺服器（Streamable HTTP、無狀態、唯讀、不用登入）。
// 查詢一律打公開 API v1，並帶上這個 MCP 請求的真實訪客 IP（CF-Connecting-IP）、不帶站內密鑰：
// 每次工具呼叫算進 v1 限次剛好一次，不會被當成站內產生頁面而免限次。
const API_BASE = process.env.API_BASE ?? "http://127.0.0.1:8000";

function deps(req: Request): McpDeps {
  const headers = v1Headers(req.headers);
  return {
    async v1(path) {
      const res = await fetch(`${API_BASE}/api/v1${path}`, { headers, cache: "no-store" });
      let body: unknown = null;
      try {
        body = await res.json();
      } catch {
        body = null;
      }
      return { status: res.status, body };
    },
    // 內容同 /orgs/<統編>/summary.md（LK-148 同一支函式、同一個後端來源）；這一步走站內，不再算一次限次
    async orgMarkdown(ubn) {
      const org = await getOrg(ubn);
      return org ? orgMarkdown(org, absoluteUrl(`/orgs/${ubn}`)) : null;
    },
    siteUrl: absoluteUrl,
  };
}

export async function POST(req: Request) {
  await connection();
  return handleMcpPost(req, deps(req));
}

export async function GET() {
  await connection();
  return mcpMethodNotAllowed();
}

export async function DELETE() {
  await connection();
  return mcpMethodNotAllowed();
}

export async function OPTIONS() {
  await connection();
  return mcpOptions();
}
