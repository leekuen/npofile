import type { Metadata } from "next";
import { notFound } from "next/navigation";

// LK-188：proxy.ts 查無此統編時改送這頁（網址列仍是原本的 /orgs/<統編>）。
// 一進來就 notFound()，預先產生時就定成 404，畫面是旁邊的 not-found.tsx（同組織頁原本的「找不到這個組織」）。
export const metadata: Metadata = { title: "找不到這個組織", robots: { index: false } };

export default function MissingOrg() {
  notFound();
}
