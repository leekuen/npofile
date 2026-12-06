import type { Metadata } from "next";
import { notFound } from "next/navigation";

// LK-227：proxy.ts 查無此編號的政治人物時改送這頁（網址列仍是原本的 /politicians/<編號>），做法同 /missing/org。
export const metadata: Metadata = { title: "找不到這位政治人物", robots: { index: false } };

export default function MissingPolitician() {
  notFound();
}
