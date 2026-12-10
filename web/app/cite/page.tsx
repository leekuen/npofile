import type { Metadata } from "next";

import { CiteTemplates } from "@/components/cite-templates";
import { PageHeader, SectionHeading, TextLink } from "@/components/ui";
import { CITE_DATA_LINKS, LEVEL_NOTE, PENALTY_NOTE, PUBLIC_RAISED_HREF, PUBLIC_RAISED_NOTE } from "@/lib/cite";
import { jsonLdString } from "@/lib/org-seo";
import { absoluteUrl, SITE_EMAIL, SITE_URL } from "@/lib/site";
import { citePageJsonLd } from "@/lib/structured-data";

// LK-180：給記者、研究者的引用指引
const TITLE = "引用與媒體";
const DESCRIPTION = "記者、研究者引用本站資料前：組織頁、捐款企業頁與整個資料庫的引用格式、引用要注意的資料限制、資料有錯怎麼更正。";

export const metadata: Metadata = {
  title: TITLE,
  description: DESCRIPTION,
  alternates: { canonical: "/cite" },
};

export default function CitePage() {
  const dataLinks = CITE_DATA_LINKS.filter((l) => l.live);
  return (
    <div className="space-y-10">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: jsonLdString(citePageJsonLd(absoluteUrl("/cite"), { name: TITLE, description: DESCRIPTION })) }}
      />
      <PageHeader
        crumbs={[{ href: "/", label: "首頁" }, { label: TITLE }]}
        title={TITLE}
        description="寫報導或報告前，這裡有引用格式、資料限制，和資料有錯時的更正管道。"
      />

      <section aria-labelledby="how" className="space-y-3">
        <SectionHeading id="how">怎麼引用</SectionHeading>
        <p className="text-ink-700">每個範本都寫了資料日期與擷取日期，&lt;&gt; 的部分換成實際內容。</p>
        <CiteTemplates siteUrl={SITE_URL} />
      </section>

      <section aria-labelledby="limits" className="space-y-3">
        <SectionHeading id="limits">引用前請知道</SectionHeading>
        <ul className="list-disc space-y-2 pl-5 text-ink-700">
          <li>
            <strong className="font-semibold text-ink-900">公開募款不是組織的全部收入。</strong>
            {PUBLIC_RAISED_NOTE}
            <TextLink href={PUBLIC_RAISED_HREF} className="ml-1">
              完整說明
            </TextLink>
          </li>
          <li>
            <strong className="font-semibold text-ink-900">裁罰以原機關公告為準。</strong>
            {PENALTY_NOTE}
          </li>
          <li>
            <strong className="font-semibold text-ink-900">揭露層級不是評價。</strong>
            {LEVEL_NOTE}
          </li>
          <li>
            <strong className="font-semibold text-ink-900">資料每天凌晨更新一次。</strong>
            來源與數字怎麼算見
            <TextLink href="/about" className="ml-1">
              資料說明
            </TextLink>
            。
          </li>
        </ul>
      </section>

      <section aria-labelledby="data" className="space-y-3">
        <SectionHeading id="data">拿資料</SectionHeading>
        <p className="text-ink-700">
          每個組織頁都有 Markdown 版，網址是組織頁網址後面加 <code className="rounded bg-ink-100 px-1 py-0.5 text-sm">/summary.md</code>，內容同組織頁。
        </p>
        {dataLinks.length > 0 && (
          <ul className="surface divide-y divide-ink-100">
            {dataLinks.map((l) => (
              <li key={l.key} className="flex flex-col gap-0.5 px-4 py-3 text-sm sm:flex-row sm:gap-4 sm:px-5">
                <TextLink href={l.href} className="font-medium sm:w-48 sm:shrink-0">
                  {l.label}
                </TextLink>
                <span className="text-ink-700">{l.what}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="fix" className="space-y-3">
        <SectionHeading id="fix">資料有錯</SectionHeading>
        <p className="text-ink-700">
          政府來源的資料本站不能直接改，請到原始來源更正，下次抓取後這裡會自動更新。
        </p>
        <p className="text-ink-700">
          如果是本站整理時出的錯——AI 讀錯的財報數字、對錯組織的補助或新聞、標誌不對——或希望下架某些內容，請用
          <TextLink href="/about#report" className="mx-1">
            資料說明的回報表單
          </TextLink>
          ，不用登入，會送到管理員手上。
        </p>
      </section>

      <section aria-labelledby="orgs" className="space-y-3">
        <SectionHeading id="orgs">給組織</SectionHeading>
        <p className="text-ink-700">
          組織承辦人可以在組織頁點「你是這個組織？」，到組織工具包複製揭露徽章的程式碼，貼到官網。徽章點下去會回到該組織在本站的頁面。細節見
          <TextLink href="/for-orgs" className="ml-1">
            給非營利組織
          </TextLink>
          。
        </p>
      </section>

      <section aria-labelledby="contact" className="space-y-3">
        <SectionHeading id="contact">聯絡</SectionHeading>
        <p className="text-ink-700">
          本站發布的新聞稿、Logo 與標準簡介在
          <TextLink href="/press" className="mx-1">
            新聞室
          </TextLink>
          。
        </p>
        <p className="text-ink-700">
          採訪或其他問題，請用
          <TextLink href="/about#report" className="mx-1">
            資料說明的回報表單
          </TextLink>
          留言（不用登入），或寫信到
          <TextLink href={`mailto:${SITE_EMAIL}`} className="mx-1">
            {SITE_EMAIL}
          </TextLink>
          。
        </p>
      </section>
    </div>
  );
}
