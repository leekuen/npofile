import type { Metadata } from "next";
import { Suspense } from "react";

import { PageHero } from "@/components/page-hero";
import { SectionHeading, TextLink } from "@/components/ui";
import {
  FUNDER_LIST_BUY_URL,
  FUNDER_LIST_DELIVERY_DAYS,
  FUNDER_LIST_NAME,
  FUNDER_LIST_PRICE,
  FUNDER_LIST_SAMPLE_UBN,
} from "@/lib/funder-list";
import { formatMoney, formatNumber } from "@/lib/format";
import { getOrg, getPublicPeerFunders } from "@/lib/server-api";
import { SITE_EMAIL } from "@/lib/site";

// LK-354：販售「捐過同類組織的企業名單」。付款走 Portaly 商品頁，名單由管理員在後台匯出後手動寄出。
export const metadata: Metadata = {
  title: FUNDER_LIST_NAME,
  description:
    "找企業贊助前，先看哪些企業與法人捐過跟你做同樣事情的組織。整理成一份 CSV 名單寄給你，來源都是公開紀錄，不列個人捐款人。",
  alternates: { canonical: "/funder-list" },
};

const COLUMNS = [
  ["名稱", "企業、國營事業、基金會與其他法人。有查到統一編號的一併附上，多數還查不到。"],
  ["捐過幾個同類組織", "名單照這個數字由多到少排。"],
  ["近 3 年有沒有捐", "有沒有捐給同類組織。"],
  ["常見一筆金額", "給同類組織的每筆金額取中位數；沒公開金額的留空白。"],
  ["有沒有捐過你們的組織", "捐過的會標出來。"],
  ["本站紀錄頁面", "點進去看每一筆哪一年、多少、出處。"],
] as const;

const BODY = "max-w-2xl text-sm leading-relaxed text-ink-700";

/** 範例：直接用公開版的前 3 名，不寫死企業名稱；沒有資料或讀不到就整段不出 */
async function Sample() {
  const [org, data] = await Promise.all([
    getOrg(FUNDER_LIST_SAMPLE_UBN),
    getPublicPeerFunders(FUNDER_LIST_SAMPLE_UBN),
  ]).catch(() => [null, null] as const);
  const rows = data?.groups.find((g) => g.key === "private")?.funders.filter((f) => f.type !== "group") ?? [];
  if (!org || !data || rows.length === 0) return null;
  return (
    <section aria-labelledby="sample" className="space-y-3">
      <SectionHeading id="sample">範例</SectionHeading>
      <p className={BODY}>
        以 <TextLink href={`/orgs/${org.ubn}`}>{org.name}</TextLink> 的同類組織（{data.field.label}）為例，名單最前面幾家：
      </p>
      <ul className="surface max-w-2xl divide-y divide-ink-100 p-0">
        {rows.map((f) => (
          <li key={f.key} className="px-4 py-3 text-sm">
            <p className="font-medium break-words text-ink-900">
              {f.donor_id ? <TextLink href={`/donors/${f.donor_id}`}>{f.name}</TextLink> : f.name}
              <span className="ml-2 inline-block rounded bg-ink-100 px-1.5 text-xs font-normal text-ink-700">
                {f.type_label}
              </span>
            </p>
            <p className="mt-0.5 text-xs text-ink-600">
              捐過 {formatNumber(f.org_count)} 個同類組織
              <span aria-hidden className="mx-1.5 text-ink-300">·</span>
              {f.recent ? "近 3 年有捐" : "近 3 年沒有捐"}
              <span aria-hidden className="mx-1.5 text-ink-300">·</span>
              常見一筆 {f.median_amount === null ? "未公開" : formatMoney(f.median_amount)}
            </p>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Buy() {
  const open = FUNDER_LIST_PRICE !== null && FUNDER_LIST_BUY_URL !== "";
  return (
    <section aria-labelledby="buy" className="surface max-w-2xl space-y-4 p-4 sm:p-5">
      <SectionHeading id="buy">怎麼買</SectionHeading>
      {open && (
        <p className="text-ink-900">
          <span className="font-display text-4xl font-extrabold tabular-nums">{formatNumber(FUNDER_LIST_PRICE!)}</span>
          <span className="ml-1 text-base font-semibold">元</span>
          <span className="ml-2 text-sm text-ink-600">一個組織一份名單</span>
        </p>
      )}
      <ol className="list-decimal space-y-1.5 pl-5 text-sm leading-relaxed text-ink-700">
        <li>
          先打開你們的組織頁，到「募款與捐款人」分頁最下面，看「誰在資助其他○○組織」這一段有沒有「企業與基金會」。沒有就做不出名單，請不要付款。付費名單只留企業與法人，家數會比網站上寫的少。
        </li>
        <li>到 Portaly 付款。</li>
        <li>
          寫信到 <TextLink href={`mailto:${SITE_EMAIL}`}>{SITE_EMAIL}</TextLink>，寫上組織名稱或統一編號，以及付款時填的 Email。
        </li>
        <li>收到信後 {FUNDER_LIST_DELIVERY_DAYS} 個工作天內，名單（CSV 檔，Excel 可以開）寄到你的信箱。</li>
      </ol>
      {open ? (
        <a
          href={FUNDER_LIST_BUY_URL}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex min-h-11 w-full items-center justify-center rounded-xl bg-brand-400 px-5 text-sm font-semibold text-brand-900 hover:bg-brand-300 sm:w-auto"
        >
          到 Portaly 付款
          <span aria-hidden className="ml-1">↗</span>
          <span className="sr-only">（在新分頁開啟）</span>
        </a>
      ) : (
        <p className="rounded-lg bg-ink-50 px-4 py-3 text-sm font-medium text-ink-700 ring-1 ring-ink-200 ring-inset">
          尚未開放購買。
        </p>
      )}
    </section>
  );
}

export default function FunderListPage() {
  return (
    <div className="space-y-8 md:space-y-10">
      <PageHero
        eyebrow="給非營利組織"
        title={FUNDER_LIST_NAME}
        lead="找企業贊助前，先看哪些企業與法人捐過跟你做同樣事情的組織。我們把公開紀錄整理成一份名單寄給你。"
      />

      <Suspense fallback={null}>
        <Sample />
      </Suspense>

      <section aria-labelledby="columns" className="space-y-3">
        <SectionHeading id="columns">名單裡有什麼</SectionHeading>
        <dl className="surface max-w-2xl divide-y divide-ink-100 p-0">
          {COLUMNS.map(([term, text]) => (
            <div key={term} className="px-4 py-3 text-sm">
              <dt className="font-medium text-ink-900">{term}</dt>
              <dd className="mt-0.5 text-ink-700">{text}</dd>
            </div>
          ))}
        </dl>
        <p className={BODY}>名單不列個人捐款人（企業或法人的名稱本身可能含人名），也不含聯絡方式。事務所、診所、商行、員工社團與一般社團不列。</p>
      </section>

      <section aria-labelledby="peers" className="space-y-3">
        <SectionHeading id="peers">怎麼找出同類組織</SectionHeading>
        <p className={BODY}>
          看你們主要在做什麼（登記的勸募用途、組織名稱與近 5 年的勸募活動名稱），找出做同一類事情的其他組織，再列出近 5 年捐給它們的企業與法人。同一小類的組織太少時，改用上一層的大類比。
        </p>
      </section>

      <section aria-labelledby="sources" className="space-y-3">
        <SectionHeading id="sources">資料從哪裡來、多久更新</SectionHeading>
        <p className={BODY}>
          全部來自公開紀錄：衛生福利部勸募的捐贈人清冊、財團法人的捐贈名單清冊、公開資訊觀測站的重大訊息、保險業公開的捐贈情形，以及捐款方或受贈方提供、附公開佐證的資料。本站每天自動更新，寄給你的是寄出當天的版本。
        </p>
        <p className={BODY}>
          清冊不是全部的捐款，名單上沒有不代表沒捐過；名單上有也不代表對方現在有意願贊助。資料由程式整理、沒有逐筆人工核對，請以原始來源為準。
        </p>
      </section>

      <Buy />

      <section aria-labelledby="free" className="space-y-3">
        <SectionHeading id="free">也可以免費在網站上看</SectionHeading>
        <p className={BODY}>
          認領你們的組織頁後，可以在網站上免費看同類組織的完整資助者名單。付費的這一份是整理好的檔案：只留企業與法人，不必認領。
          <TextLink href="/for-orgs#claim" className="ml-1">怎麼認領</TextLink>
        </p>
      </section>

      <section aria-labelledby="refund" className="space-y-3">
        <SectionHeading id="refund">退款與聯絡</SectionHeading>
        <p className={BODY}>
          如果你們的組織做不出名單，全額退款。名單寄出後不退款。有問題請寫信到{" "}
          <TextLink href={`mailto:${SITE_EMAIL}`}>{SITE_EMAIL}</TextLink>。
        </p>
      </section>
    </div>
  );
}
