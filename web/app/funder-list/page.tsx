import type { Metadata } from "next";
import { type ReactNode, Suspense } from "react";

import { FieldIcon } from "@/components/field-icon";
import { FunderListPriceTag, FunderListRefund, ListToProposalArt } from "@/components/funder-list-promo";
import { heroBand, HeroEyebrow, heroTitle } from "@/components/page-hero";
import { TextLink } from "@/components/ui";
import {
  FUNDER_LIST_BUY_URL,
  FREE_VS_PAID,
  FUNDER_LIST_CHECKED_ON,
  FUNDER_LIST_CONTACT_NOTE,
  FUNDER_LIST_DATA_TO,
  FUNDER_LIST_DELIVERY_DAYS,
  FUNDER_LIST_EDITION,
  FUNDER_LIST_EDITION_NOTE,
  FUNDER_LIST_EXAMPLE,
  FUNDER_LIST_NAME,
  FUNDER_LIST_NO_RECORD,
  FUNDER_LIST_NO_REFUND_AFTER,
  FUNDER_LIST_NO_WITHDRAWAL,
  FUNDER_LIST_OPEN,
  PITCH_ANGLES,
} from "@/lib/funder-list";
import { formatMoney, formatNumber } from "@/lib/format";
import { getFunderLists } from "@/lib/server-api";
import { SITE_EMAIL } from "@/lib/site";

// LK-354：販售「捐過某個領域的企業名單」，一個領域一份。付款走 Portaly 商品頁，名單由管理員在後台下載後手動寄出。
// LK-383：先講名單能幫忙做到什麼，配平面圖解；每份附該領域的企業提案模板（Word，隨名單寄出，不放在程式庫）。
export const metadata: Metadata = {
  title: `${FUNDER_LIST_NAME} ${FUNDER_LIST_EDITION}`,
  description:
    "找企業贊助，從會支持公益團體的企業開始。兒童少年、身心障礙、長者等 8 個領域，每份挑好 30 家優先開發對象，寫明推薦原因，聯絡窗口逐家查證、附出處與查證日期，再加捐款金額前 200 大。",
  alternates: { canonical: "/funder-list" },
};

const H2 = "font-display text-[1.6rem] leading-tight font-extrabold text-ink-900 md:text-4xl";
const H3 = "font-display text-xl font-extrabold text-ink-900";
const BODY = "text-[0.9375rem] leading-relaxed text-ink-700";

function Hero() {
  return (
    <section aria-labelledby="page-title" className={`${heroBand} pt-9 pb-10 md:pt-14 md:pb-14`}>
      <div className="grid items-center gap-8 md:grid-cols-[minmax(0,1.15fr)_minmax(0,0.85fr)] md:gap-12">
        <div className="animate-rise">
          <HeroEyebrow>{FUNDER_LIST_NAME} {FUNDER_LIST_EDITION}</HeroEyebrow>
          <h1 id="page-title" className={`${heroTitle} mt-3`}>
            找企業贊助，
            <br />
            <span className="inline-block">先找會支持</span><span className="inline-block">公益團體的企業</span>
          </h1>
          <p className="mt-4 max-w-xl text-base leading-[1.8] text-white/85 md:text-[1.0625rem]">
            每個領域挑好 30 家優先開發的對象，寫明推薦原因。聯絡窗口逐家查證，附出處與查證日期。
          </p>
          <Suspense fallback={null}>
            <FunderListPriceTag dark className="mt-5 text-base" />
          </Suspense>
          <div className="mt-5 flex flex-wrap items-center gap-x-5 gap-y-2">
            <a
              href="#buy"
              className="inline-flex min-h-12 items-center rounded-full bg-brand-400 px-7 text-base font-bold text-brand-900 hover:bg-brand-300"
            >
              買一份名單
            </a>
            <a href="#fields" className="inline-flex min-h-11 items-center text-sm font-bold text-white underline underline-offset-4">
              看有哪些領域
            </a>
          </div>
        </div>
        <ListToProposalArt className="mx-auto w-full max-w-sm md:max-w-none" />
      </div>
    </section>
  );
}

/** 三件事的小圖：都是示意，數字不是真實資料 */
function Benefit({ n, title, text, children }: { n: number; title: string; text: string; children: ReactNode }) {
  return (
    <li className="surface flex flex-col p-5 md:p-6">
      <div aria-hidden className="relative flex h-44 items-center justify-center rounded-xl bg-brand-50 p-4">
        <span className="absolute top-2 right-2.5 text-xs font-bold text-ink-600">示意</span>
        {children}
      </div>
      <h3 className={`mt-4 ${H3}`}>
        <span aria-hidden className="mr-2 font-num text-brand-600">{n}</span>
        {title}
      </h3>
      <p className={`mt-1.5 ${BODY}`}>{text}</p>
    </li>
  );
}

const DOTS = [3, 8, 12, 17, 21, 26];

function Benefits() {
  return (
    <section aria-labelledby="benefits">
      <h2 id="benefits" className={H2}>名單幫你做到三件事</h2>
      <ol className="mt-6 grid gap-4 md:grid-cols-3">
        <Benefit n={1} title="先找這 30 家" text="從捐款紀錄與公開收提案的企業裡，挑出 30 家優先開發，每一家都寫明為什麼推薦。">
          <svg viewBox="0 0 220 76" className="h-full w-full">
            {Array.from({ length: 30 }, (_, i) => {
              const hit = DOTS.includes(i);
              return (
                <rect
                  key={i}
                  x={10 + (i % 10) * 20.5}
                  y={10 + Math.floor(i / 10) * 21}
                  width="14"
                  height="14"
                  rx="3"
                  fill={hit ? "var(--color-brand-500)" : "var(--color-ink-200)"}
                />
              );
            })}
          </svg>
        </Benefit>
        <Benefit n={2} title="知道寄給誰" text="優先放公開收提案的，寫明怎麼申請、收件時間與資格限制；其他列公益、永續（ESG）或基金會窗口。每家都附出處與查證日期。">
          <ul className="w-full space-y-2 pt-4 text-xs text-ink-700">
            {[["甲基金會", "申請辦法", "收件時間"], ["乙企業", "永續發展室", "Email"], ["丙基金會", "公益窗口", "電話"]].map(([name, dept, way]) => (
              <li key={name} className="flex items-center justify-between gap-2 rounded-lg bg-white px-3 py-2">
                <b className="text-ink-900">{name}</b>
                <span>{dept}</span>
                <span className="rounded bg-brand-100 px-1.5 font-bold text-brand-800">{way}</span>
              </li>
            ))}
          </ul>
        </Benefit>
        <Benefit n={3} title="開口有依據" text="列出金額前 200 大：捐給誰、哪幾年、合計多少、常見一筆與最高一筆。捐給自家、同產業、大學或智庫的不計入。">
          <div className="flex h-full w-full items-end justify-center gap-4 pt-5 text-center text-xs text-ink-700">
            {[["5 千", "h-8 bg-brand-200"], ["5 萬", "h-16 bg-brand-400"], ["50 萬", "h-24 bg-brand-700"]].map(([t, c]) => (
              <span key={t} className="w-14">
                <b className="text-ink-900">{t}</b>
                <span className={`mt-1 block rounded-t-lg ${c}`} />
              </span>
            ))}
          </div>
        </Benefit>
      </ol>
    </section>
  );
}

const STEPS = [
  ["挑領域", "選跟你們服務對象最接近的那一份。"],
  ["挑對象", "從優先 30 家看推薦原因，選 5 到 10 家。"],
  ["看紀錄", "點進本站頁面，看對方捐過誰、捐多少。"],
  ["寄提案", "把計畫與預算填進附的模板，寄到名單上的窗口。"],
] as const;

function Steps() {
  return (
    <section aria-labelledby="steps" className="bleed py-12 [--bleed:var(--color-brand-50)] md:py-16">
      <h2 id="steps" className={H2}>從名單到寄出提案</h2>
      <ol className="mt-6 grid gap-x-6 gap-y-5 md:grid-cols-4">
        {STEPS.map(([t, d], i) => (
          <li key={t} className="relative flex gap-4 md:block">
            {i < STEPS.length - 1 && (
              <span aria-hidden className="absolute top-12 bottom-[-1.25rem] left-[1.45rem] w-0.5 bg-brand-300 md:top-[1.45rem] md:right-[-1.5rem] md:bottom-auto md:left-12 md:h-0.5 md:w-auto" />
            )}
            <span aria-hidden className="relative grid size-12 shrink-0 place-items-center rounded-full bg-brand-900 font-num text-lg font-extrabold text-white">
              {i + 1}
            </span>
            <span className="block md:mt-3">
              <b className="block text-lg text-ink-900">{t}</b>
              <span className={BODY}>{d}</span>
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}

/** 上架的領域、家數與範例：後端用匯出檔同一套口徑算的，不寫死；讀不到就請對方稍後再試 */
async function Lists() {
  const data = await getFunderLists().catch(() => null);
  if (!data) return <p id="fields" className={BODY}>暫時讀不到各領域的家數，請稍後再試。</p>;
  const { lists, sample } = data;
  return (
    <>
      <section aria-labelledby="fields" className="scroll-mt-24">
        <h2 id="fields" className={H2}>8 個領域，各挑好 30 家</h2>
        <p className={`mt-2 ${BODY}`}>下面是各領域近 5 年捐過的企業與法人家數。30 家先從裡面挑，再補上公開收提案，或查得到支持這類團體的企業。</p>
        <ul className="mt-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
          {lists.map((x) => (
            <li key={x.key} className="surface flex flex-col p-4 md:p-5">
              <span className="flex items-center gap-3 max-sm:flex-col max-sm:items-start max-sm:gap-2">
                <FieldIcon code={x.key} />
                <h3 className={H3}>{x.label}</h3>
              </span>
              <p className="mt-4 text-ink-900">
                <span className="font-num text-3xl font-extrabold tabular-nums">{formatNumber(x.total)}</span>
                <span className="ml-1 text-sm max-sm:ml-0 max-sm:block">家企業與法人</span>
              </p>
              <p className="text-sm text-ink-600">{formatNumber(x.recent)} 家近 3 年有捐</p>
              {PITCH_ANGLES[x.key] && (
                <p className="mt-4 border-t border-ink-100 pt-3 text-sm leading-relaxed text-ink-700">
                  <b className="block text-xs text-brand-700">提案切入點</b>
                  {PITCH_ANGLES[x.key]}
                </p>
              )}
            </li>
          ))}
        </ul>
      </section>
      <HowPicked />
      <section aria-labelledby="sample">
        <h2 id="sample" className={H2}>名單長這樣</h2>
        <Example />
        {sample && (
          <>
            <p className={`mt-8 ${BODY}`}>「{sample.label}」捐過最多組織的 3 家</p>
            <ul className="surface mt-5 divide-y divide-ink-100 p-0">
              {sample.funders.map((f) => (
                <li key={f.donor_id} className="grid gap-x-6 gap-y-3 px-5 py-4 md:grid-cols-[minmax(0,1.6fr)_repeat(3,minmax(0,0.6fr))] md:items-center">
                  <p className="font-bold break-words text-ink-900">
                    <TextLink href={`/donors/${f.donor_id}`}>{f.name}</TextLink>
                    <span className="ml-2 inline-block rounded bg-ink-100 px-1.5 text-xs font-normal text-ink-700">{f.type_label}</span>
                  </p>
                  <dl className="grid grid-cols-3 gap-3 text-sm md:col-span-3">
                    <div>
                      <dt className="text-xs text-ink-600">捐過</dt>
                      <dd className="font-bold text-ink-900">{formatNumber(f.org_count)} 個組織</dd>
                    </div>
                    <div>
                      <dt className="text-xs text-ink-600">近 3 年</dt>
                      <dd className="font-bold text-ink-900">{f.recent ? "有捐" : "沒有捐"}</dd>
                    </div>
                    <div>
                      <dt className="text-xs text-ink-600">常見一筆</dt>
                      <dd className="font-bold text-ink-900">{f.median_amount === null ? "未公開" : formatMoney(f.median_amount)}</dd>
                    </div>
                  </dl>
                </li>
              ))}
            </ul>
            <p className="mt-3 text-sm text-ink-600">檔案裡還有捐過的組織、年份、合計與最高一筆、查得到的統一編號，以及本站的捐款紀錄頁面。</p>
          </>
        )}
      </section>
    </>
  );
}

/** 優先 30 家的其中一家，內容跟檔案裡同一列 */
function Example() {
  const x = FUNDER_LIST_EXAMPLE;
  return (
    <>
      <p className={`mt-2 ${BODY}`}>「{x.field}」優先開發 30 家的其中一家</p>
      <div className="surface mt-5 p-5 md:p-6">
        <h3 className={H3}>
          <TextLink href={`/donors/${x.donorId}`}>{x.name}</TextLink>
          <span className="ml-2 inline-block rounded bg-ink-100 px-1.5 align-middle font-sans text-xs font-normal text-ink-700">{x.type}</span>
        </h3>
        <dl className="mt-4 grid gap-x-8 gap-y-4 text-[0.9375rem] leading-relaxed md:grid-cols-2">
          <ExampleRow label="推薦原因" className="md:col-span-2">{x.reason}</ExampleRow>
          <ExampleRow label="建議開口金額">{x.ask}</ExampleRow>
          <ExampleRow label="聯絡窗口">{x.contact}</ExampleRow>
          <ExampleRow label="怎麼申請" className="md:col-span-2">
            {x.apply}。<TextLink href={x.applyUrl} target="_blank" rel="noopener noreferrer">
              對方的申請頁<span aria-hidden="true"> ↗</span><span className="sr-only">（另開新視窗）</span>
            </TextLink>
          </ExampleRow>
          <ExampleRow label="收件時間">{x.deadline}</ExampleRow>
          <ExampleRow label="資格限制">{x.eligibility}</ExampleRow>
          <ExampleRow label="檔案裡還有">Email、聯絡方式出處、查證日期、捐款年份、合計與最高一筆</ExampleRow>
        </dl>
        <p className="mt-4 text-sm text-ink-600">窗口 {x.checkedOn} 查證，寄出前請再確認。</p>
      </div>
    </>
  );
}

function ExampleRow({ label, className = "", children }: { label: string; className?: string; children: ReactNode }) {
  return (
    <div className={className}>
      <dt className="text-xs font-bold text-brand-700">{label}</dt>
      <dd className="mt-0.5 text-ink-900">{children}</dd>
    </div>
  );
}

/** 免費查得到的跟買名單差在哪：放在付款區塊正上方，買之前就看得到 */
function Compare() {
  return (
    <section aria-labelledby="compare" className="mx-auto max-w-3xl">
      <h2 id="compare" className={H2}>免費查，跟買名單差在哪</h2>
      <p className={`mt-2 ${BODY}`}>只想查幾家企業，免費的就夠。要開始寫提案，名單省下一家一家查的時間。</p>
      <div className="surface mt-5 overflow-hidden p-0">
        <table className="w-full table-fixed border-collapse text-left text-sm md:text-[0.9375rem]">
          <thead>
            <tr className="align-bottom">
              <th scope="col" className="w-[28%] p-3 md:p-4"><span className="sr-only">項目</span></th>
              <th scope="col" className="p-3 font-bold text-ink-700 md:p-4">網站免費查</th>
              <th scope="col" className="bg-brand-50 p-3 font-bold text-brand-800 md:p-4">買名單</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-ink-100 border-t border-ink-200">
            {FREE_VS_PAID.map(([label, free, paid]) => (
              <tr key={label} className="align-top leading-relaxed">
                <th scope="row" className="p-3 font-bold text-ink-900 md:p-4">{label}</th>
                <td className={`p-3 md:p-4 ${free ? "text-ink-700" : "text-ink-600"}`}>{free ?? "沒有"}</td>
                <td className="bg-brand-50 p-3 text-ink-900 md:p-4">{paid}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-4 flex flex-wrap gap-x-5 gap-y-2 text-sm">
        <TextLink href="/donors">免費查捐款企業</TextLink>
        <TextLink href="/for-orgs#claim">認領組織頁</TextLink>
      </p>
    </section>
  );
}

const PICKED_BY = [
  ["捐給沒有關係的團體", "捐自家基金會、同產業、大學或智庫的不算。"],
  ["近年還在支持", "2024 年以後還在捐、正在公開收提案，或查得到和這類團體合作。"],
  ["找得到窗口", "有公益、永續或基金會的公開窗口，或公開的申請辦法。"],
  ["有機會談成合作", "看捐過幾個團體、捐了幾年、一筆大約多少。"],
  ["同一集團原則上只留一家", "各自有獨立窗口或申請辦法的，才分開列。"],
] as const;

/** 30 家怎麼挑、檔案裡有多少家：要寫在正文，不能只放常見問題（LK-383） */
function HowPicked() {
  return (
    <section aria-labelledby="how" className="scroll-mt-24">
      <h2 id="how" className={H2}>這 30 家怎麼挑出來的</h2>
      <p className={`mt-2 ${BODY}`}>先看公開捐款紀錄，再回對方官網與永續報告書逐家查證。</p>
      <ol className="mt-5 grid gap-3 md:grid-cols-6">
        {PICKED_BY.map(([t, d], i) => (
          <li key={t} className={`flex gap-3 rounded-xl bg-brand-50 p-4 ${i < 3 ? "md:col-span-2" : "md:col-span-3"}`}>
            <span aria-hidden className="w-3 shrink-0 font-num text-lg leading-snug font-bold text-brand-600">{i + 1}</span>
            <div>
              <h3 className="font-bold text-ink-900">{t}</h3>
              <p className="mt-1 text-[0.9375rem] leading-relaxed text-ink-700">{d}</p>
            </div>
          </li>
        ))}
      </ol>
      <p className={`mt-4 ${BODY}`}>只收個人急難救助或獎助學金、又沒有洽談窗口的，以及只有客服專線的，不放進來。</p>
      <p className="mt-3 border-l-4 border-brand-400 pl-4 text-[0.9375rem] leading-relaxed font-bold text-ink-900">
        你拿到的是優先開發 30 家，加上捐款金額前 200 大，不是上面的全部家數。兩份名單會有重複的企業。
      </p>
      <Limits />
    </section>
  );
}

/** 買之前要看得到的限制：寫在正文，不能只放常見問題（LK-388） */
function Limits() {
  return (
    <div className="mt-8">
      <h3 className={H3}>買之前先知道</h3>
      <ul className={`mt-3 list-disc space-y-3 pl-5 ${BODY}`}>
        <li>
          有些企業列進來，是因為它公開收提案，或官網、報導查得到它支持這類團體，但在 NPOFile 的捐款紀錄裡還沒有捐給這個領域的資料。檔案裡每一家都有寫明。30 家裡的家數：
          <ul className="mt-2 grid grid-cols-2 gap-x-6 gap-y-1 sm:max-w-xl sm:grid-cols-4">
            {FUNDER_LIST_NO_RECORD.map(([label, n]) => (
              <li key={label} className="flex justify-between gap-2 border-b border-ink-200 py-1">
                {label}
                <b className="text-ink-900 tabular-nums">{n} 家</b>
              </li>
            ))}
          </ul>
        </li>
        <li>各份名單會有重複的企業。兒童少年、身心障礙、長者、弱勢家庭、教育、醫療健康這 6 份，任兩份約有 17 到 23 家相同。買兩份以上之前，請先想好是不是都需要。</li>
        <li>環境保護、動物保護的企業捐款比較少，前 200 大後段的金額也比較小。</li>
        <li>前 200 大不計入捐給自家、同產業、大學或智庫的。捐給醫院的會列，看得出可能是醫院廠商的已經拿掉。</li>
      </ul>
    </div>
  );
}

const KIT = [
  ["開場信", "一封短信，說明為什麼找上對方、想約多久"],
  ["提案書", "問題、做法、三級合作方案、預算與成果回報"],
  ["追蹤信與會議提問", "一週後怎麼追、見面要問清楚什麼"],
  ["領域專屬內容", "這個領域的合作方式、成果指標與寫法提醒"],
  ["行情參考", "這個領域企業常見的捐款金額，對照級距用"],
] as const;

function Kit() {
  return (
    <section aria-labelledby="kit" className="grid items-center gap-7 md:grid-cols-[minmax(0,0.85fr)_minmax(0,1.15fr)] md:gap-12">
      <div aria-hidden className="rounded-[1.25rem] bg-brand-900 p-6 md:p-8">
        <div className="mx-auto max-w-[17rem] rotate-[-2deg] rounded-lg bg-white p-5 text-ink-900 shadow-[10px_10px_0_0_var(--color-brand-400)]">
          <p className="inline-block rounded bg-amber-300 px-2 py-0.5 text-xs font-bold text-amber-950">企業合作提案</p>
          <p className="mt-3 font-display text-lg leading-snug font-extrabold">【計畫名稱】<br />邀請【企業名稱】一起</p>
          {["為什麼找貴公司", "我們要解決的問題", "合作方案"].map((t, i) => (
            <div key={t} className="mt-3">
              <p className="text-xs font-bold text-brand-700">{t}</p>
              <span className="mt-1 block h-1.5 rounded bg-ink-200" />
              <span className={`mt-1 block h-1.5 rounded bg-ink-200 ${i === 1 ? "w-4/5" : "w-3/5"}`} />
            </div>
          ))}
          <div className="mt-3 grid grid-cols-3 gap-1.5 text-center text-xs font-bold">
            <span className="rounded bg-brand-100 py-2">支持</span>
            <span className="rounded bg-brand-300 py-2">共創</span>
            <span className="rounded bg-brand-700 py-2 text-white">長期</span>
          </div>
        </div>
      </div>
      <div>
        <h2 id="kit" className={H2}>另附一份企業提案模板</h2>
        <p className={`mt-3 ${BODY}`}>Word 檔，直接改。依你買的領域寫好架構與切入點，括號處填上你們的資料。</p>
        <dl className="mt-5 divide-y divide-ink-200 border-y border-ink-200">
          {KIT.map(([t, d]) => (
            <div key={t} className="py-3 sm:grid sm:grid-cols-[10rem_minmax(0,1fr)] sm:gap-4">
              <dt className="font-bold text-ink-900">{t}</dt>
              <dd className={BODY}>{d}</dd>
            </div>
          ))}
        </dl>
      </div>
    </section>
  );
}

function Buy() {
  return (
    <section aria-labelledby="buy" className="surface mx-auto max-w-3xl scroll-mt-24 space-y-5 p-5 md:p-8">
      <h2 id="buy" className={H2}>買一份 {FUNDER_LIST_EDITION}名單</h2>
      {FUNDER_LIST_OPEN && (
        <Suspense fallback={null}>
          <FunderListPriceTag className="text-lg" />
        </Suspense>
      )}
      <ul className={`space-y-1.5 ${BODY}`}>
        {[
          "優先開發 30 家：推薦原因，以及逐家查證的聯絡窗口（附出處與查證日期）；有公開申請辦法的，寫明怎麼申請",
          "捐款金額前 200 大：捐給誰、哪幾年、多少錢。捐給自家、同產業、大學或智庫的不計入",
          "另附該領域的企業提案模板（Word 檔）",
          `Excel 與 Word 檔，付款後 ${FUNDER_LIST_DELIVERY_DAYS} 個工作天內寄到你的 Email`,
        ].map((t) => (
          <li key={t} className="flex gap-2">
            <span aria-hidden className="font-bold text-brand-700">✓</span>
            {t}
          </li>
        ))}
      </ul>
      <p className="text-sm leading-relaxed text-ink-700">
        <b className="text-ink-900">{FUNDER_LIST_EDITION}：</b>捐款紀錄整理到 {FUNDER_LIST_DATA_TO}，聯絡窗口 {FUNDER_LIST_CHECKED_ON}查證。{FUNDER_LIST_EDITION_NOTE}
      </p>
      <p className="text-sm leading-relaxed text-ink-700">
        檔案是精選 30 家加前 200 大，不是該領域的全部企業。聯絡方式都是對方公開的部門或公司窗口，不含個人姓名與私人信箱；{FUNDER_LIST_CONTACT_NOTE}捐過不代表會再捐。
      </p>
      {/* 不適用 7 日解除權要在付款前單獨告知（消保法第 18、19 條），不能收進常見問題，同一處要寫明寄出後不退款；詳細退款規則放常見問題與條款（LK-383） */}
      <div className="rounded-xl border border-ink-300 p-4 text-sm leading-relaxed text-ink-700">
        <h3 className="font-bold text-ink-900">付款前請確認：名單不適用 7 日解除權</h3>
        <p className="mt-1">{FUNDER_LIST_NO_WITHDRAWAL}</p>
        <p className="mt-2 font-bold text-ink-900">{FUNDER_LIST_NO_REFUND_AFTER}</p>
      </div>
      <p className="text-sm text-ink-700">
        付款就代表你同意<TextLink href="/terms#funder-list">購買條款</TextLink>。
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

const QA: readonly (readonly [string, ReactNode])[] = [
  ["資料從哪裡來？", "衛生福利部勸募的捐贈人清冊、財團法人的捐贈名單清冊、組織自己公開的徵信與年報，以及附公開佐證的當事方資料。檔案裡會寫資料截至哪一天。捐款紀錄由程式整理，沒有逐筆人工核對，有出入時以原始來源為準。公開資訊觀測站與保險業公開資訊觀測站的紀錄不放進名單，可以在本站免費查。"],
  ["怎麼分領域？", "看組織名稱，或近 5 年至少 2 個勸募活動名稱有寫到，才算這個領域，再整理近 5 年捐給這些組織的企業與法人。優先開發 30 家另外補上公開收提案，或查得到支持這類團體的企業。同一家企業可能出現在好幾份名單。"],
  ["聯絡方式從哪裡來？", `企業官網、永續報告、政府開放資料與公開名錄，逐家查證，檔案裡寫明出處與查證日期。公開收提案的列申請辦法，其他列公益、永續或基金會窗口。${FUNDER_LIST_CONTACT_NOTE}可能異動，寄出前請再確認。`],
  ["有哪些不列？", "不列個人捐款人（企業或法人的名稱本身可能含人名），也不列事務所、診所、商行、員工社團與一般社團。"],
  ["可以免費看嗎？", <>每家企業捐給誰、捐多少，可以在網站上一家一家免費查。同類組織的企業資助者，組織頁上看得到前 3 家，認領你們的組織頁後看得到前 10 家。付費買的是挑好、整理好的檔案。<TextLink href="/for-orgs#claim" className="ml-1">怎麼認領</TextLink></>],
  ["「2026 年版」是什麼意思？", <>捐款紀錄整理到 {FUNDER_LIST_DATA_TO}，聯絡窗口在 {FUNDER_LIST_CHECKED_ON}查證。{FUNDER_LIST_EDITION_NOTE}</>],
  ["買了可以怎麼用？", <>用在你們自己組織的募款研究與提案，不得轉售、轉交他人或公開散布；聯繫企業請遵守個人資料保護法。名單與模板不保證募到款，買不買也不影響組織在本站的揭露層級與排序。完整內容見<TextLink href="/terms#funder-list" className="ml-1">購買條款</TextLink>。</>],
  ["發票怎麼開？", "電子發票由 Portaly 開立，寄到你結帳時填的 Email。組織要報帳，結帳時選三聯式發票並填統一編號。這是購買名單，不是捐款，不開捐款收據。"],
  ["可以退款嗎？", <FunderListRefund key="refund" />],
  ["企業不想列在名單上？", <>寫信到 <TextLink href={`mailto:${SITE_EMAIL}`}>{SITE_EMAIL}</TextLink>，告訴我們是哪一家。</>],
];

function Faq() {
  return (
    <section aria-labelledby="faq" className="mx-auto max-w-3xl">
      <h2 id="faq" className={H2}>常見問題</h2>
      <div className="mt-5 divide-y divide-ink-200 border-y border-ink-200">
        {QA.map(([q, a]) => (
          <details key={q} className="group">
            <summary className="flex min-h-12 cursor-pointer list-none items-center justify-between gap-4 py-3 font-bold text-ink-900 [&::-webkit-details-marker]:hidden">
              {q}
              <span aria-hidden className="text-xl text-brand-700 transition-transform group-open:rotate-45">+</span>
            </summary>
            <div className={`pb-4 ${BODY}`}>{a}</div>
          </details>
        ))}
      </div>
    </section>
  );
}

export default function FunderListPage() {
  return (
    <div className="space-y-12 md:space-y-20">
      <Hero />
      <Benefits />
      <Steps />
      <Suspense fallback={null}>
        <Lists />
      </Suspense>
      <Kit />
      <Compare />
      <Buy />
      <Faq />
    </div>
  );
}
