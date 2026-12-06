import { NextResponse, type NextRequest } from "next/server";

import { ExistsCache, existsPath, isMissing, missingPath, pageTarget } from "@/lib/missing-page";

// LK-188：查無此統編的組織頁、查無此編號的捐款企業頁回 HTTP 404（原本是畫面寫「找不到」但狀態碼 200 的軟 404）。
// 為什麼要在 proxy 做、怎麼判斷，見 lib/missing-page.ts。

const API_BASE = process.env.API_BASE ?? "http://127.0.0.1:8000";
const INTERNAL_API_TOKEN = process.env.INTERNAL_API_TOKEN ?? "";
const TIMEOUT_MS = 1500;
const cache = new ExistsCache();

async function backendStatus(path: string): Promise<number | null> {
  try {
    const res = await fetch(`${API_BASE}${path}`, {
      headers: INTERNAL_API_TOKEN ? { "X-Internal-Token": INTERNAL_API_TOKEN } : undefined,
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    return res.status;
  } catch {
    return null;
  }
}

export async function proxy(request: NextRequest) {
  // 站內點連結換頁（RSC 請求）不在這裡處理：狀態碼只對直接打開網址的人與爬蟲有意義，換頁照舊由頁面顯示「找不到」
  if (request.headers.has("rsc") || request.headers.has("next-router-prefetch")) return NextResponse.next();
  const target = pageTarget(request.nextUrl.pathname);
  if (!target) return NextResponse.next();

  const key = `${target.kind}:${target.id}`;
  let missing = target.malformed || cache.get(key);
  if (missing === undefined) {
    const status = await backendStatus(existsPath(target));
    missing = isMissing(status);
    if (status !== null && status < 500) cache.set(key, missing);
  }
  if (!missing) return NextResponse.next();
  return NextResponse.rewrite(new URL(missingPath(target.kind), request.url));
}

export const config = {
  matcher: ["/orgs/:ubn", "/donors/:id", "/politicians/:id"],
};
