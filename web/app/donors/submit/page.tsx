import type { Metadata } from "next";
import { Suspense } from "react";

import { DonationSubmitForm } from "@/components/donation-submit-form";
import { PageHero } from "@/components/page-hero";
import { SectionHeading, Skeleton, TextLink } from "@/components/ui";

export const metadata: Metadata = {
  title: "提供捐贈資料",
  description: "捐款的企業或收到捐款的組織，可以附上公開佐證，把捐贈紀錄提供給 NPOFile，核對後上架。",
};

/** 提供規則（LK-149）：收什麼、不收什麼、怎麼審。改這裡要同步改票與後端驗證。 */
const RULES = [
  {
    title: "只收企業與團體的捐贈",
    body: "捐款方要是公司、基金會、協會這類法人或團體。個人捐款人的姓名不收，保護個人隱私。",
  },
  {
    title: "一定要附公開可查的佐證",
    body: "例如公司永續報告書、年報、官網新聞稿或公告，或受贈組織的徵信、年報頁面。收據影本、內部文件這類沒公開的資料不收——站上每一筆都要讓讀者點得到出處。",
  },
  {
    title: "由捐款方或受贈方本身提供",
    body: (
      <>
        請以單位人員的身分送出，並留下可以聯絡的 Email。不是當事方、只是發現資料有錯，請用
        <TextLink href="/about#report">資料有誤回報</TextLink>。
      </>
    ),
  },
  {
    title: "近 5 年、一次一筆",
    body: "一筆＝同一個捐款方、同一個受贈組織、同一個年度。同一年捐了好幾次可以加總成一筆；筆數很多時，在說明裡附上清單網址。",
  },
  {
    title: "金額可以不公開",
    body: "沒有公開金額就留空，站上會寫「金額未公開」，不算進排行的總額。",
  },
  {
    title: "不影響排名規則",
    body: "提供資料不會讓排名、揭露層級用不同的算法，也不保證一定上架。要更正或下架已上架的資料，請再送一次並在說明寫清楚，或用資料有誤回報。",
  },
];

const STEPS = [
  { title: "填表送出", body: "附上佐證網址，不用註冊。" },
  { title: "管理員核對", body: "對照佐證確認雙方名稱、年度與金額，有疑問會寫信聯絡你。" },
  { title: "上架", body: "出現在捐款企業頁與組織頁，出處標「當事方提供」並連到你給的佐證。" },
];

export default function DonationSubmitPage() {
  return (
    <div className="space-y-8">
      <PageHero
        eyebrow="捐款企業與團體"
        title="提供捐贈資料"
        lead="公開的捐款紀錄很少，本站只收得到依法必須公開的那幾種。你是捐款的企業，或收到捐款的組織？附上公開佐證，幫我們補上。"
      />

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)] lg:items-start">
        <div className="space-y-6">
          <section aria-labelledby="rules" className="surface p-4 sm:p-5">
            <SectionHeading id="rules">提供規則</SectionHeading>
            <ol className="mt-3 space-y-3">
              {RULES.map((r, i) => (
                <li key={r.title} className="flex gap-3">
                  <span
                    aria-hidden
                    className="mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full bg-brand-100 text-xs font-bold text-brand-900"
                  >
                    {i + 1}
                  </span>
                  <div className="text-sm">
                    <p className="font-semibold text-ink-900">{r.title}</p>
                    <p className="mt-0.5 leading-relaxed text-ink-700">{r.body}</p>
                  </div>
                </li>
              ))}
            </ol>
          </section>

          <section aria-labelledby="steps" className="surface p-4 sm:p-5">
            <SectionHeading id="steps">送出之後</SectionHeading>
            <ol className="mt-3 grid gap-3 sm:grid-cols-3 lg:grid-cols-1">
              {STEPS.map((s, i) => (
                <li key={s.title} className="rounded-xl bg-ink-50 p-3 text-sm">
                  <p className="font-semibold text-ink-900">
                    {i + 1}. {s.title}
                  </p>
                  <p className="mt-1 leading-relaxed text-ink-700">{s.body}</p>
                </li>
              ))}
            </ol>
          </section>
        </div>

        <section aria-labelledby="form" className="surface p-4 sm:p-5">
          <SectionHeading id="form">填寫一筆捐贈</SectionHeading>
          <div className="mt-4">
            {/* 年度選單用今天的日期算，要包在 Suspense 裡（Cache Components） */}
            <Suspense fallback={<Skeleton className="h-96" />}>
              <DonationSubmitForm />
            </Suspense>
          </div>
        </section>
      </div>
    </div>
  );
}
