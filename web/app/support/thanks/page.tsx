import type { Metadata } from "next";

import { PageHero } from "@/components/page-hero";
import { TextLink } from "@/components/ui";

// LK-295：Portaly 付款完成後導回這裡。不從網址讀金額或狀態（付款結果以 Portaly 通知為準），也不進搜尋引擎。
export const metadata: Metadata = {
  title: "謝謝你的贊助",
  robots: { index: false, follow: false },
};

export default function SupportThanksPage() {
  return (
    <div className="space-y-8">
      <PageHero eyebrow="支持 NPOFile" title="謝謝你的贊助" lead="付款結果以 Portaly 寄給你的通知信為準。" />
      <p className="text-sm text-ink-700">
        <TextLink href="/">回首頁查組織</TextLink>
      </p>
    </div>
  );
}
