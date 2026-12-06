import type { Metadata } from "next";
import Link from "next/link";

import { DocPage, DocSection } from "@/components/doc-page";
import { TextLink } from "@/components/ui";
import { APPLY_FORM_HREF, NOT_INCLUDED, PREPARE } from "@/lib/org-apply";

// LK-220：申請收錄須知。要給搜尋引擎收錄（承辦人會用 Google 找「NPOFile 新增組織」），所以有自己的描述與 canonical。
// 收錄範圍與後台審核、爬蟲退回（server/crawling/out_of_scope.py，LK-64）是同一把尺；要改先改那邊。
export const metadata: Metadata = {
  title: "申請收錄：站上找不到你的組織",
  description:
    "在臺灣立案、有 8 碼統一編號的非營利組織，站上查不到時可以申請收錄。說明誰可以申請、哪些不收、要準備什麼資料與佐證網址，以及管理員怎麼審核。",
  alternates: { canonical: "/orgs/apply" },
};

const TOC = [
  ["who", "誰可以申請"],
  ["excluded", "不收錄"],
  ["no-ubn", "沒有統編怎麼辦"],
  ["prepare", "要準備什麼"],
  ["review", "會怎麼審"],
  ["stance", "本站立場"],
  ["start", "開始申請"],
] as const;

export default function OrgApplyPage() {
  return (
    <DocPage
      eyebrow="給組織"
      title="申請收錄"
      lead="搜尋不到你的組織？依法立案、有統一編號的非營利組織可以申請收錄。送出前先看完這頁：誰能申請、要準備什麼、會怎麼審。"
      updated="2026 年 12 月 6 日"
      toc={TOC}
    >
      <DocSection id="who" title="誰可以申請">
        <p>在臺灣依法立案、有 8 碼統一編號的非營利組織：</p>
        <ul className="list-disc space-y-2 pl-5">
          <li>財團法人，包含宗教、醫療、私立學校財團法人</li>
          <li>社團法人</li>
          <li>立案的人民團體，例如協會、學會、促進會、工會、公會</li>
        </ul>
      </DocSection>

      <DocSection id="excluded" title="不收錄">
        <p>下面這些就算有統一編號也不收，站上爬到的資料也是同一個標準：</p>
        <dl className="surface divide-y divide-ink-100">
          {NOT_INCLUDED.map((x) => (
            <div key={x.label} className="px-4 py-3 sm:px-5">
              <dt className="font-semibold text-ink-900">{x.label}</dt>
              <dd className="mt-0.5 text-ink-700">{x.why}</dd>
            </div>
          ))}
        </dl>
      </DocSection>

      <DocSection id="no-ubn" title="沒有統編怎麼辦">
        <p>
          已經立案的團體，可以向所在地的國稅局申請「扣繳單位統一編號」，拿到之後再來申請。本站不收沒有統編的團體，也沒辦法代為申請。
        </p>
        <p>
          <TextLink href="https://www.etax.nat.gov.tw/" className="max-md:inline-flex max-md:min-h-11 max-md:items-center">
            財政部稅務入口網
          </TextLink>
        </p>
      </DocSection>

      <DocSection id="prepare" title="要準備什麼">
        <p>申請表就是下面這些欄位，先備齊再開始填比較快。沒標「選填」的都要填。</p>
        <div className="surface divide-y divide-ink-100">
          {PREPARE.map((g) => (
            <section key={g.title} aria-labelledby={`prepare-${g.key}`} className="px-4 py-4 sm:px-5">
              <h3 id={`prepare-${g.key}`} className="font-semibold text-ink-900">
                {g.title}
              </h3>
              {g.note && <p className="mt-0.5 text-sm text-ink-600">{g.note}</p>}
              <ul className="mt-2 list-disc space-y-1 pl-5 text-ink-800">
                {g.items.map((it) => (
                  <li key={it.label}>
                    {it.label}
                    {it.optional && <span className="ml-1 text-sm text-ink-600">（選填）</span>}
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      </DocSection>

      <DocSection id="review" title="會怎麼審">
        <ul className="list-disc space-y-2 pl-5">
          <li>管理員對照財政部稅籍登記、主管機關的團體名冊，以及你附的佐證網址核對，約 5 個工作天。</li>
          <li>核准後組織頁上架，申請人同時成為這個組織頁的管理者，可以上傳標誌與活動照片。</li>
          <li>退回會寫明原因，照原因修改後可以再送。</li>
        </ul>
      </DocSection>

      <DocSection id="stance" title="本站立場">
        <p>
          收錄不代表本站背書。組織頁只列公開來源查得到的事實，不評分、不推薦，詳見
          <TextLink href="/terms" className="ml-1">
            服務條款
          </TextLink>
          。
        </p>
      </DocSection>

      <DocSection id="start" title="開始申請">
        {APPLY_FORM_HREF ? (
          <Link
            href={APPLY_FORM_HREF}
            className="inline-flex min-h-11 items-center rounded-lg bg-brand-400 px-5 font-medium text-brand-900 hover:bg-brand-300"
          >
            開始申請
          </Link>
        ) : (
          <p>線上申請表即將開放。</p>
        )}
      </DocSection>
    </DocPage>
  );
}
