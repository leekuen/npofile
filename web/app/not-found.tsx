import type { Metadata } from "next";

import { EmptyState, TextLink } from "@/components/ui";

// LK-138：網址打錯或連結失效時，在網站頁首頁尾裡顯示中文說明（Next 對 404 自動加 noindex）
export const metadata: Metadata = { title: "找不到這個頁面" };

export default function SiteNotFound() {
  return (
    <EmptyState title="找不到這個頁面">
      網址可能打錯，或這個頁面已經搬走。<TextLink href="/">回到首頁</TextLink>，或看<TextLink href="/donors">捐款企業</TextLink>。
    </EmptyState>
  );
}
