import type { Metadata } from "next";

import { LevelBadge, PageHeader, SectionHeading, TextLink } from "@/components/ui";
import { CHECK_GUIDE, LEVEL_CHECKS, LEVEL_SUMMARY } from "@/lib/level-guide";
import { jsonLdString } from "@/lib/org-seo";
import { absoluteUrl } from "@/lib/site";
import { faqPageJsonLd } from "@/lib/structured-data";

// LK-148：每頁自己的描述與 canonical（帶 ?page=、?q= 的都指回這一頁）
export const metadata: Metadata = {
  title: "給非營利組織",
  description:
    "看資料不必註冊、不必付費；認領組織頁後，可以看同議題組織的完整資助者名單。也說明揭露層級怎麼算、怎麼提升，拿揭露徽章放官網，發現資料有誤時怎麼回報更正。",
  alternates: { canonical: "/for-orgs" },
};

const LEVELS = [1, 2, 3, 4];

const FAQ = [
  {
    q: "要註冊或付費嗎？",
    a: "看資料不用。本站只整理政府與公開來源的資料，組織不必註冊、不必填表。認領組織頁也免費：用 Google 帳號登入、填單位信箱確認是承辦人，之後可以看同議題組織的完整資助者名單，也可以自己上傳標誌與活動照片。",
  },
  {
    q: "可以自己改本站上的資料嗎？",
    // 結構化資料（FAQPage）用的純文字版，內容同下面畫面上那段
    text: "政府來源的資料本站也不能直接改，請到原始來源更正（例：衛福部公益勸募管理系統、國稅局），下次抓取後會自動更新。如果是本站整理時出的錯（AI 讀錯的數字、對錯組織、標誌不對）或希望下架，請到組織頁最下面的「資料有誤？」或資料說明頁的回報表單告訴我們，不用登入。",
    a: (
      <>
        政府來源的資料本站也不能直接改，請到原始來源更正（例：衛福部公益勸募管理系統、國稅局），下次抓取後會自動更新。這樣捐款人才能相信：站上看到的，都查得到出處。
        如果是本站整理時出的錯（AI 讀錯的數字、對錯組織、標誌不對）或希望下架，請到組織頁最下面的「資料有誤？」或
        <TextLink href="/about#report">資料說明的回報表單</TextLink>告訴我們，不用登入。
      </>
    ),
  },
  {
    q: "官網明明有放報告，為什麼顯示沒找到？",
    a: "本站定期讀各組織的官網找報告，但有些官網會擋自動讀取（例如要先通過機器人驗證），本站就讀不到。請到組織頁點「你是這個組織？」，在組織工具包貼上報告網址，管理員確認後就更新。",
  },
  {
    q: "徽章會變嗎？",
    a: "會。每天依公開資料重算，公開的資料變多就升級；例如財務報告超過兩年沒更新，就會降回去。貼一次程式碼，之後不用再換。",
  },
  {
    q: "被裁罰會降級嗎？",
    a: "不會。層級只回答「公開了多少」，不評好壞；裁罰紀錄在組織頁另外標示，所有年度都保留。",
  },
  {
    q: "徽章代表本站認證嗎？",
    a: "不代表。徽章只說明這個組織在公開來源上留下了多少看得到的資料，不是背書或評價。點徽章會回到本站的組織頁，捐款人可以自己查證每一條。",
  },
];

// LK-148：畫面上的常見問答也給搜尋引擎與 AI 一份（FAQPage）
const FAQ_LD = faqPageJsonLd(
  absoluteUrl("/for-orgs"),
  FAQ.map((f) => ({ q: f.q, a: typeof f.a === "string" ? f.a : (f.text ?? "") })),
);

export default function ForOrgsPage() {
  return (
    <div className="space-y-10">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: jsonLdString(FAQ_LD) }} />
      <PageHeader
        title="給非營利組織"
        description="捐款人在這裡查你們的募款、補助、財報與裁罰紀錄。資料全部來自政府與你們自己公開的來源，不用註冊，也不用填資料。"
      />

      <section aria-labelledby="get" className="surface space-y-3 p-4 sm:p-5">
        <SectionHeading id="get">拿到你們的揭露徽章</SectionHeading>
        <p className="text-ink-700">
          找到你們的組織頁，點「你是這個組織？」就有可以貼到官網的徽章程式碼，也會列出下一級還差哪些事。
        </p>
        <form action="/" method="get" role="search" className="flex max-w-xl gap-2">
          <label htmlFor="for-orgs-q" className="sr-only">
            組織名稱或統一編號
          </label>
          <input
            id="for-orgs-q"
            name="q"
            required
            placeholder="組織名稱或統一編號"
            className="min-h-11 min-w-0 flex-1 rounded-lg bg-white px-3 ring-1 ring-ink-300 focus:ring-2 focus:ring-brand-600 focus:outline-none"
          />
          <button type="submit" className="min-h-11 shrink-0 rounded-lg bg-brand-400 px-5 font-medium text-brand-900 hover:bg-brand-300">
            搜尋
          </button>
        </form>
        <p className="text-sm text-ink-600">
          工具包網址是 <code className="font-mono text-xs">/orgs/統一編號/kit</code>。
        </p>
      </section>

      {/* LK-255：認領的好處講在這裡；入口在組織工具包 */}
      <section aria-labelledby="claim" className="surface space-y-3 p-4 sm:p-5">
        <SectionHeading id="claim">認領可以做什麼</SectionHeading>
        <ul className="list-disc space-y-1 pl-5 text-ink-700">
          <li>看同議題組織的完整資助者名單：哪些企業、基金會與政府機關資助了跟你們做同樣事情的組織，每一筆哪一年、多少、出處。沒認領的人每類只看得到前 3 名。</li>
          <li>自己上傳組織標誌與活動照片。</li>
        </ul>
        <p className="text-sm text-ink-600">
          在上面找到你們的組織頁，點「你是這個組織？」，在組織工具包按「前往組織管理」。認領免費，用 Google 帳號登入、填單位信箱確認是承辦人。
        </p>
        <p className="text-sm text-ink-600">
          想要一份整理好、附統一編號的企業名單檔案，看
          <TextLink href="/funder-list" className="ml-1 max-md:inline-flex max-md:min-h-11 max-md:items-center">
            同類組織企業捐款名單
          </TextLink>
          。
        </p>
      </section>

      {/* LK-220：站上查不到的組織從這裡申請收錄 */}
      <section aria-labelledby="apply" className="surface space-y-3 p-4 sm:p-5">
        <SectionHeading id="apply">站上找不到你的組織？</SectionHeading>
        <p className="text-ink-700">
          依法立案、有統一編號的非營利組織可以申請收錄，審核通過後組織頁上架。
          <TextLink href="/orgs/apply" className="ml-1 max-md:inline-flex max-md:min-h-11 max-md:items-center">
            看申請須知
          </TextLink>
        </p>
      </section>

      <section aria-labelledby="levels" className="space-y-4">
        <SectionHeading id="levels">每一級要做到什麼</SectionHeading>
        <p className="text-ink-700">
          四級要依序達到：前一級達到了，下一級才算。每一條都看政府或公開來源上的資料，所以要升級，就是把該公開的資料公開在下面這些地方。算法細節見{" "}
          <TextLink href="/about#score">資料說明</TextLink>。
        </p>
        <ol className="space-y-4">
          {LEVELS.map((n) => (
            <li key={n} className="surface p-4 sm:p-5">
              <div className="flex flex-wrap items-center gap-3">
                <LevelBadge level={n} size="lg" />
                <p className="text-sm text-ink-700">{LEVEL_SUMMARY[n]}</p>
              </div>
              <ul className="mt-3 divide-y divide-ink-100">
                {LEVEL_CHECKS[n].map((c) => {
                  const g = CHECK_GUIDE[c.key];
                  return (
                    <li key={c.key} className="py-2.5 text-sm">
                      <p className="font-medium text-ink-900">{c.label}</p>
                      <p className="mt-0.5 text-ink-700">{g.how}</p>
                      {g.links && (
                        <p className="mt-1 flex flex-wrap gap-x-4">
                          {g.links.map((l) => (
                            <TextLink key={l.href} href={l.href}>
                              {l.label}
                            </TextLink>
                          ))}
                        </p>
                      )}
                    </li>
                  );
                })}
              </ul>
            </li>
          ))}
        </ol>
      </section>

      <section aria-labelledby="faq" className="space-y-3">
        <SectionHeading id="faq">常見問題</SectionHeading>
        <dl className="surface divide-y divide-ink-100">
          {FAQ.map((f) => (
            <div key={f.q} className="px-4 py-3.5 sm:px-5">
              <dt className="font-medium text-ink-900">{f.q}</dt>
              <dd className="mt-1 text-sm text-ink-700">{f.a}</dd>
            </div>
          ))}
        </dl>
      </section>
    </div>
  );
}
