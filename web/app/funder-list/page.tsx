import type { Metadata } from "next";
import { Suspense } from "react";

import { PageHero } from "@/components/page-hero";
import { SectionHeading, TextLink } from "@/components/ui";
import {
  FUNDER_LIST_BUY_URL,
  FUNDER_LIST_DELIVERY_DAYS,
  FUNDER_LIST_NAME,
  FUNDER_LIST_NO_WITHDRAWAL,
  FUNDER_LIST_OPEN,
  FUNDER_LIST_PRICE,
  FUNDER_LIST_REFUND_RULE,
} from "@/lib/funder-list";
import { formatMoney, formatNumber } from "@/lib/format";
import { getFunderLists } from "@/lib/server-api";
import { SITE_EMAIL } from "@/lib/site";

// LK-354：販售「捐過某個領域的企業名單」，一個領域一份。付款走 Portaly 商品頁，名單由管理員在後台下載後手動寄出。
export const metadata: Metadata = {
  title: FUNDER_LIST_NAME,
  description:
    "找企業贊助前，先看哪些企業與法人捐過你們這個領域的組織。依兒童少年、身心障礙、長者等 8 個領域整理成 CSV 名單寄給你，來源都是公開紀錄，不列個人捐款人。",
  alternates: { canonical: "/funder-list" },
};

const COLUMNS = [
  ["名稱與類型", "企業、國營事業、基金會與其他法人。有查到統一編號的一併附上，多數還查不到。"],
  ["捐過幾個這個領域的組織", "名單照這個數字由多到少排。"],
  ["近 3 年有沒有捐", "有沒有捐給這個領域的組織。"],
  ["常見一筆金額", "給這個領域的每筆金額取中位數；沒公開金額的留空白。"],
  ["本站紀錄頁面", "點進去看捐給誰、哪一年、多少、出處。網頁列出所有領域與來源的紀錄，會比名單上的數字多。"],
] as const;

const BODY = "max-w-2xl text-sm leading-relaxed text-ink-700";

/** 上架的領域、家數與範例：後端用匯出檔同一套口徑算的，不寫死；讀不到就請對方看商品頁 */
async function Lists() {
  const data = await getFunderLists().catch(() => null);
  if (!data) return <p className={BODY}>暫時讀不到各領域的家數，請稍後再試。</p>;
  const { lists, sample } = data;
  return (
    <>
      <section aria-labelledby="fields" className="space-y-3">
        <SectionHeading id="fields">有哪些領域</SectionHeading>
        <div className="surface max-w-2xl p-0">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-ink-100 text-xs text-ink-600">
                <th scope="col" className="px-4 py-2.5 text-left font-medium">領域</th>
                <th scope="col" className="px-2 py-2.5 text-right font-medium">企業與法人</th>
                <th scope="col" className="px-4 py-2.5 text-right font-medium">近 3 年有捐</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-ink-100">
              {lists.map((x) => (
                <tr key={x.key}>
                  <th scope="row" className="px-4 py-2.5 text-left font-medium text-ink-900">{x.label}</th>
                  <td className="px-2 py-2.5 text-right text-ink-700 tabular-nums">{formatNumber(x.total)} 家</td>
                  <td className="px-4 py-2.5 text-right text-ink-700 tabular-nums">{formatNumber(x.recent)} 家</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      {sample && (
        <section aria-labelledby="sample" className="space-y-3">
          <SectionHeading id="sample">範例</SectionHeading>
          <p className={BODY}>「{sample.label}」名單最前面幾家：</p>
          <ul className="surface max-w-2xl divide-y divide-ink-100 p-0">
            {sample.funders.map((f) => (
              <li key={f.donor_id} className="px-4 py-3 text-sm">
                <p className="font-medium break-words text-ink-900">
                  <TextLink href={`/donors/${f.donor_id}`}>{f.name}</TextLink>
                  <span className="ml-2 inline-block rounded bg-ink-100 px-1.5 text-xs font-normal text-ink-700">
                    {f.type_label}
                  </span>
                </p>
                <p className="mt-0.5 text-xs text-ink-600">
                  捐過 {formatNumber(f.org_count)} 個這個領域的組織
                  <span aria-hidden className="mx-1.5 text-ink-300">·</span>
                  {f.recent ? "近 3 年有捐" : "近 3 年沒有捐"}
                  <span aria-hidden className="mx-1.5 text-ink-300">·</span>
                  常見一筆 {f.median_amount === null ? "未公開" : formatMoney(f.median_amount)}
                </p>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

function Buy() {
  return (
    <section aria-labelledby="buy" className="surface max-w-2xl space-y-4 p-4 sm:p-5">
      <SectionHeading id="buy">怎麼買</SectionHeading>
      {FUNDER_LIST_OPEN && (
        <p className="text-ink-900">
          <span className="font-display text-4xl font-extrabold tabular-nums">{formatNumber(FUNDER_LIST_PRICE)}</span>
          <span className="ml-1 text-base font-semibold">元</span>
          <span className="ml-2 text-sm text-ink-600">一個領域一份名單</span>
        </p>
      )}
      <p className="text-sm leading-relaxed text-ink-700">
        名單不含電話、Email 和聯絡窗口，也沒有挑選過，這個領域的全部列出，很多是幾千元的小額捐款。
      </p>
      <ol className="list-decimal space-y-1.5 pl-5 text-sm leading-relaxed text-ink-700">
        <li>到 Portaly 付款，結帳時選要哪一個領域。</li>
        <li>付款後 {FUNDER_LIST_DELIVERY_DAYS} 個工作天內，名單（CSV 檔，Excel 可以開）寄到你結帳時填的 Email。</li>
      </ol>
      <div className="space-y-2 rounded-xl border border-ink-300 p-4 text-sm leading-relaxed text-ink-700">
        <h3 className="text-base font-bold text-ink-900">付款前請確認：名單不適用 7 日解除權</h3>
        <p>{FUNDER_LIST_NO_WITHDRAWAL}</p>
        <p>結帳時會請你填「同意」。沒有你的同意，我們不會寄出名單。</p>
      </div>
      <p className="text-sm leading-relaxed text-ink-700">
        <strong className="font-semibold text-ink-900">我們另外提供的退款：</strong>
        {FUNDER_LIST_REFUND_RULE}這是本站自己提供的，不是上面說的 7 日解除權。付款就代表你同意這個退款規則與
        <TextLink href="/terms#funder-list" className="ml-1">購買條款</TextLink>。
      </p>
      {FUNDER_LIST_OPEN ? (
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
        lead="找企業贊助前，先看哪些企業與法人捐過你們這個領域的組織。我們把公開紀錄整理成一份名單寄給你。"
      />

      <Suspense fallback={null}>
        <Lists />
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
        <p className={BODY}>名單不列個人捐款人（企業或法人的名稱本身可能含人名）。事務所、診所、商行、員工社團與一般社團不列。</p>
      </section>

      <section aria-labelledby="how" className="space-y-3">
        <SectionHeading id="how">怎麼分領域</SectionHeading>
        <p className={BODY}>
          看受贈組織實際在做什麼：組織名稱，或近 5 年至少 2 個勸募活動名稱有寫到，才算這個領域。再列出近 5 年捐給這些組織的企業與法人。一個組織可能算進好幾個領域，所以不同名單會有相同的企業。
        </p>
      </section>

      <section aria-labelledby="sources" className="space-y-3">
        <SectionHeading id="sources">資料從哪裡來、多久更新</SectionHeading>
        <p className={BODY}>
          全部來自公開紀錄：衛生福利部勸募的捐贈人清冊、財團法人的捐贈名單清冊、組織自己公開的徵信與年報，以及捐款方或受贈方提供、附公開佐證的資料。本站每天自動更新，寄給你的是寄出當天的版本。
        </p>
        <p className={BODY}>
          公開資訊觀測站與保險業公開資訊觀測站的著作權屬原網站，這兩處的捐贈紀錄不放進名單，可以在本站的組織頁與企業頁免費查。
        </p>
      </section>

      <Buy />

      <section aria-labelledby="free" className="space-y-3">
        <SectionHeading id="free">也可以免費在網站上看</SectionHeading>
        <p className={BODY}>
          認領你們的組織頁後，可以在網站上免費看同類組織的完整資助者名單。付費的是整理好的檔案，不必認領。
          <TextLink href="/for-orgs#claim" className="ml-1">怎麼認領</TextLink>
        </p>
      </section>

      <section aria-labelledby="notes" className="space-y-3">
        <SectionHeading id="notes">購買前請先知道</SectionHeading>
        <ul className="max-w-2xl list-disc space-y-2 pl-5 text-sm leading-relaxed text-ink-700">
          <li>名單由程式整理公開資料，沒有逐筆人工核對，不保證完整、正確或即時，請以原始來源為準。名單上沒有，不代表沒捐過。</li>
          <li>捐過不代表會再捐，也不代表現在有意願贊助。買了名單不保證募到款。</li>
          <li>名單只能用在你們自己組織的募款研究與開發，不得轉售、轉交他人或公開散布。</li>
          <li>聯繫企業時請遵守個人資料保護法等法規。因使用名單產生的糾紛，由購買者自行負責。</li>
          <li>買不買，都不影響組織的揭露層級、裁罰紀錄與排序。</li>
        </ul>
        <p className={BODY}>
          完整內容見<TextLink href="/terms#funder-list" className="ml-1">服務條款〈購買企業捐款名單〉</TextLink>。
        </p>
      </section>

      <section aria-labelledby="invoice" className="space-y-3">
        <SectionHeading id="invoice">發票與聯絡</SectionHeading>
        <p className={BODY}>
          電子發票由 Portaly 開立，寄到你結帳時填的 Email。組織要報帳，結帳時選三聯式發票並填統一編號。這是購買名單，不是捐款，不開捐款收據。
        </p>
        <p className={BODY}>
          要退款、有問題，或你是企業、法人而不想列在名單上，請寫信到{" "}
          <TextLink href={`mailto:${SITE_EMAIL}`}>{SITE_EMAIL}</TextLink>。退款請附上購買時的 Email。
        </p>
      </section>
    </div>
  );
}
