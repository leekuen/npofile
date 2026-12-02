import type { Metadata } from "next";
import { notFound } from "next/navigation";

// LK-188：proxy.ts 查無此編號的捐款企業時改送這頁（網址列仍是原本的 /donors/<編號>），做法同 /missing/org。
export const metadata: Metadata = { title: "找不到這個捐款企業或團體", robots: { index: false } };

export default function MissingDonor() {
  notFound();
}
