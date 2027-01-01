import type { Metadata } from "next";
import type { ReactNode } from "react";

import { PenaltyLevelTag } from "@/components/penalty-level";
import { PageHeader, SectionHeading, TextLink } from "@/components/ui";
import { PENALTY_DISCLAIMER, PENALTY_REPORT_TEXT } from "@/lib/disclaimers";
import { PENALTY_LEVELS, type PenaltyLevel } from "@/lib/penalty-levels";

// LK-148：每頁自己的描述與 canonical（帶 ?page=、?q= 的都指回這一頁）
export const metadata: Metadata = {
  title: "裁罰怎麼分級",
  description: "本站把非營利組織的受裁罰紀錄分成重大、一般、輕微三級：哪些情況算重大（例如勸募許可被廢止）、勞動與環保裁罰怎麼分、為什麼滯納金算輕微。",
  alternates: { canonical: "/penalty-levels" },
};

const ORDER: PenaltyLevel[] = ["major", "general", "minor"];

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="space-y-3">
      <SectionHeading id={id}>{title}</SectionHeading>
      <div className="space-y-3 text-sm leading-relaxed text-ink-800 sm:text-base">{children}</div>
    </section>
  );
}

/** 裁罰分級說明頁（LK-57）：三個等級的差別、例子、5 年規則。等級的說法讀 lib/penalty-levels.ts，跟小問號同一份 */
export default function PenaltyLevelsPage() {
  return (
    <article className="mx-auto max-w-3xl space-y-10">
      <PageHeader
        crumbs={[{ href: "/about", label: "資料說明" }, { label: "裁罰怎麼分級" }]}
        title="裁罰怎麼分級"
        description="組織頁上的受裁罰紀錄分成重大、一般、輕微三級，讓真正值得注意的紀錄不會被小額罰款淹沒。"
      />

      <Section id="why" title="為什麼要分級">
        <p>
          晚繳勞工退休金被加收一千多元滯納金，和勸募許可被廢止，都是政府公告的裁罰，但對捐款人來說完全不是同一回事。
          很多組織只有前一種小額紀錄，如果都一樣醒目，對它們不公平，真正該注意的也看不出來。
        </p>
        <p>分級只改變呈現方式，不刪除、也不隱藏任何紀錄；每一筆都看得到原本的處分內容與來源。</p>
      </Section>

      <Section id="levels" title="三個等級">
        <ul className="space-y-4">
          {ORDER.map((level) => {
            const info = PENALTY_LEVELS[level];
            return (
              <li key={level} id={level} className="surface space-y-2 px-4 py-4 sm:px-5">
                <p>
                  <PenaltyLevelTag level={level} help={false} />
                </p>
                <p>{info.tip}</p>
                <div>
                  <p className="text-sm text-ink-600">常見例子：</p>
                  <ul className="mt-1 list-disc space-y-1 pl-5">
                    {info.examples.map((e) => (
                      <li key={e}>{e}</li>
                    ))}
                  </ul>
                </div>
              </li>
            );
          })}
        </ul>
        <p>重大的紀錄會多寫一行狀況，例如「勸募許可被廢止」「被制止後仍持續募款」；看不出是哪種狀況時只標「重大」。</p>
      </Section>

      <Section id="five-years" title="為什麼超過 5 年的只留重大">
        <p>
          組織會改善，多年前的一般違規不一定反映現在的狀況，所以處分日期超過 5 年的一般紀錄，和輕微紀錄一起收進「其他紀錄」。
          重大的紀錄關係到善款去向和服務對象安全，不論多久以前都直接列出。
        </p>
        <p>這裡的「近 5 年」看處分日期，從今天往前算 5 年；沒有處分日期的一般紀錄也收進「其他紀錄」。</p>
      </Section>

      <Section id="where" title="輕微的紀錄去哪裡看">
        <p>
          在組織頁的「受裁罰紀錄」分頁最下面，點開「其他紀錄」就看得到每一筆明細與等級。
          列表、首頁、推薦卡、企業頁上的裁罰筆數只算重大與近 5 年的一般，輕微的不算進去。
        </p>
      </Section>

      <Section id="how" title="怎麼判斷、分錯了怎麼辦">
        <p>
          等級依各機關公告的內容自動判斷：看違反的是哪一類規定、罰款多少、處分理由裡有沒有廢止許可、持續違規這類情形。
          自動判斷難免有分錯的，管理員會人工修正，修正過的不會再被自動判斷改回去。
        </p>
        <p>
          資料來源是衛生福利部（公益勸募）、勞動部（勞動法令）、環境部（環境保護）、行政院公共工程委員會（政府採購停權）、衛生福利部社福人員勞動申訴及溝通平臺（社福補助停止）、衛生福利部社會及家庭署兒少法裁罰專區（兒少權益）、衛生福利部長照機構裁處名冊（長期照顧）、教育部全國教保資訊網（教保服務）的公開資料，
          詳見<TextLink href="/about#sources">資料說明</TextLink>。
        </p>
      </Section>

      {/* LK-158：撤銷或更正後本站多久跟著改。內容更正靠夜間抓取（隔天）；整筆撤下抓取分不出是撤銷還是讀不到，不自動刪，要靠回報 */}
      <Section id="revoked" title="處分被撤銷或更正了怎麼辦">
        <p>本站的裁罰紀錄{PENALTY_DISCLAIMER}。</p>
        <p>原機關更正公告內容（例如處分日期、罰款、理由）時，本站每天晚上重新抓取，隔天就會跟著更新。</p>
        <p>
          處分被撤銷、或公告從原機關網站撤下時，本站不會自動刪除這筆紀錄：抓取時分不出是撤銷了，還是那天剛好讀不到。
          請到該組織頁「受裁罰紀錄」分頁的「{PENALTY_REPORT_TEXT}」，附上撤銷的公文或公告連結，管理員確認後會修正或下架。
        </p>
      </Section>
    </article>
  );
}
