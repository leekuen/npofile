import { connection } from "next/server";

import { orgMarkdown } from "@/lib/org-markdown";
import { ApiUnavailableError, getOrg } from "@/lib/server-api";
import { absoluteUrl } from "@/lib/site";

// LK-148：組織頁的 Markdown 版（給 AI 助理、研究者直接讀）。HTTP 標頭的 canonical 指回 HTML 組織頁，
// 搜尋引擎不會把兩個網址當成重複內容。
export async function GET(_req: Request, { params }: RouteContext<"/orgs/[ubn]/summary.md">) {
  await connection();
  const { ubn } = await params;
  const pageUrl = absoluteUrl(`/orgs/${ubn}`);
  let org;
  try {
    org = await getOrg(ubn);
  } catch (e) {
    if (e instanceof ApiUnavailableError) {
      return new Response("資料服務暫時沒有回應，請稍後再試。\n", { status: 503, headers: { "Retry-After": "300" } });
    }
    throw e;
  }
  if (!org) return new Response("找不到這個組織。\n", { status: 404, headers: { "Content-Type": "text/plain; charset=utf-8" } });
  return new Response(orgMarkdown(org, pageUrl), {
    headers: {
      "Content-Type": "text/markdown; charset=utf-8",
      Link: `<${pageUrl}>; rel="canonical"`,
      "Cache-Control": "public, max-age=3600",
    },
  });
}
