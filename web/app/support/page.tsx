import type { Metadata } from "next";

import { PageHero } from "@/components/page-hero";
import { SponsorManageForm } from "@/components/sponsor-manage-form";
import { SponsorPlans } from "@/components/sponsor-plans";
import { SponsorTestNotice } from "@/components/sponsor-test-notice";
import { SectionHeading } from "@/components/ui";
import { SITE_EMAIL } from "@/lib/site";

// LK-295：贊助 NPOFile 營運（Portaly 金流）。頁尾「支持 NPOFile」連到這裡。
export const metadata: Metadata = {
  title: "贊助 NPOFile 營運",
  description: "NPOFile 免費開放查詢。單次 100、200、1,200 元或每月 100 元，贊助主機、網域、資料更新與人工維運；這是贊助，不是捐款，無法開立捐款收據。",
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
        <SponsorTestNotice />
        <SponsorPlans />
        <p className="text-sm leading-relaxed text-ink-700">
          這是對網站營運的贊助，不是捐款：無法開立捐款收據，也不能列舉扣除。支持金額不會影響任何組織的揭露等級或排名。付款以信用卡在 Portaly 的結帳頁完成，本站拿不到你的卡號；電子發票由 Portaly 寄到你填的信箱。
        </p>
      </section>
      <section aria-labelledby="refund" className="space-y-3">
        <SectionHeading id="refund">退款與聯絡</SectionHeading>
        <p className="max-w-2xl text-sm leading-relaxed text-ink-700">
          贊助是支持網站營運，不是購買商品，付款完成後不退款；每月贊助已扣款的月份也不退款，可以隨時取消下個月。若重複付款或金額填錯，請來信{" "}
          <a href={`mailto:${SITE_EMAIL}`} className="font-semibold text-brand-800 underline">
            {SITE_EMAIL}
          </a>{" "}
          處理。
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
