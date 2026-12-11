import type { Metadata } from "next";

import { PageHero } from "@/components/page-hero";
import { SponsorManageForm } from "@/components/sponsor-manage-form";
import { SponsorPlans } from "@/components/sponsor-plans";
import { SectionHeading } from "@/components/ui";

// LK-295：贊助 NPOFile 營運（Portaly 金流）。頁尾「支持 NPOFile」連到這裡。
export const metadata: Metadata = {
  title: "贊助 NPOFile 營運",
  description: "NPOFile 免費開放查詢。單次或每月贊助伺服器與人工維運的費用；這是贊助，不是捐款，無法開立捐款收據。",
  alternates: { canonical: "/support" },
};

export default function SupportPage() {
  return (
    <div className="space-y-8 md:space-y-12">
      <PageHero
        eyebrow="支持 NPOFile"
        title="贊助 NPOFile 營運"
        lead="NPOFile 免費開放查詢。伺服器、資料爬取與人工核對的費用，靠認同的人一起分擔。"
      />
      <section aria-label="贊助方案" className="space-y-4">
        <SponsorPlans />
        <p className="text-sm leading-relaxed text-ink-700">
          這是對網站營運的贊助，不是捐款：無法開立捐款收據，也不能列舉扣除。付款在 Portaly 的結帳頁完成，本站拿不到你的卡號。
        </p>
      </section>
      <section aria-labelledby="manage" className="space-y-3">
        <SectionHeading id="manage">管理每月贊助</SectionHeading>
        <p className="max-w-2xl text-sm leading-relaxed text-ink-700">
          要取消或換卡，填當初贊助用的 Email，我們會寄一封 Portaly 管理連結給你。
        </p>
        <SponsorManageForm />
      </section>
    </div>
  );
}
