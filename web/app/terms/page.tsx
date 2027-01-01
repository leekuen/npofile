import type { Metadata } from "next";

import { DocPage, DocSection } from "@/components/doc-page";
import { FunderListRefund } from "@/components/funder-list-promo";
import { TextLink } from "@/components/ui";
import { PENALTY_SCOPE } from "@/lib/disclaimers";
import { FUNDER_LIST_EDITION, FUNDER_LIST_EDITION_NOTE, FUNDER_LIST_NO_WITHDRAWAL } from "@/lib/funder-list";
import { SITE_EMAIL } from "@/lib/site";

// LK-157：網址固定 /terms——已填在 Google Cloud OAuth 品牌頁，不要改名
export const metadata: Metadata = {
  title: "服務條款與免責聲明",
  description: "非營利檔案 NPOFile 的角色、資料以原始機關公告為準、揭露層級不是評價、留言規範、更正與下架管道，以及引用方式。",
  alternates: { canonical: "/terms" },
};

const TOC = [
  ["role", "本站是什麼"],
  ["accuracy", "資料以原始來源為準"],
  ["levels", "揭露層級與裁罰紀錄"],
  ["ai", "AI 整理的內容"],
  ["comments", "留言規範"],
  ["corrections", "更正與下架"],
  ["citing", "引用方式"],
  ["funder-list", "購買企業捐款名單"],
  ["liability", "免責聲明"],
  ["law", "條款更新與準據法"],
] as const;

export default function TermsPage() {
  return (
    <DocPage
      eyebrow="使用本站之前"
      title="服務條款與免責聲明"
      lead="使用本站，即表示同意以下條款。這裡說明本站整理的資料能怎麼用、不能怎麼解讀，以及留言、更正與下架的規則。"
      updated="2027 年 1 月 1 日"
      toc={TOC}
    >
      <DocSection id="role" title="本站是什麼">
        <p>
          非營利檔案 NPOFile（以下稱本站）是個人經營的公開資料整理專案。本站把政府機關公開的資料，以及組織自己公開的報告，整理成方便查詢的頁面。
        </p>
        <ul className="list-disc space-y-2 pl-5">
          <li>本站不是政府機關，也不代表任何機關或組織發言。</li>
          <li>本站只呈現公開資料，不評論組織的好壞，也不推薦或勸阻捐款給任何組織。</li>
          <li>本站不經手任何捐款。要不要捐、捐給誰，請自行判斷，必要時直接向組織或主管機關確認。</li>
        </ul>
      </DocSection>

      <DocSection id="accuracy" title="資料以原始來源為準">
        <p>
          站上每一筆資料都附原始來源。本站每天自動更新一次，但原始機關的公告可能已經更新、更正或撤銷，程式整理時也可能出錯，因此本站資料可能有延遲、遺漏或錯誤。
          <strong className="font-semibold">本站資料與原始來源不一致時，以原始機關或組織的公告為準。</strong>
        </p>
        <p>
          資料從哪裡來、數字怎麼算，請看
          <TextLink href="/about" className="ml-1">
            資料說明
          </TextLink>
          。
        </p>
      </DocSection>

      <DocSection id="levels" title="揭露層級與裁罰紀錄">
        <ul className="list-disc space-y-2 pl-5">
          <li>
            <strong className="font-semibold">揭露層級（銅、銀、金、鑽石）只代表組織在公開來源上留下多少看得到的資料</strong>，不是好壞評等，不代表組織的財務健全或服務成效，也不代表本站背書。沒到銅級的「資料不足」多半只是本站還沒找到公開資料，不代表有問題。
          </li>
          <li>
            裁罰紀錄照主管機關公告的內容呈現，{PENALTY_SCOPE}；重大、一般、輕微的分級是本站為了方便閱讀所做的歸類（
            <TextLink href="/penalty-levels">裁罰怎麼分級</TextLink>
            ）。處分可能正在訴願或訴訟中，或之後被撤銷；處分的現況以原處分機關為準。
          </li>
          <li>公開募款金額只是組織向大眾募款並申報的部分，不是全部捐款收入。</li>
        </ul>
      </DocSection>

      <DocSection id="ai" title="AI 整理的內容">
        <p>
          組織介紹、財報數字等部分內容由程式或 AI（Anthropic 的 Claude）從原始文件整理而來，畫面上會標示。這些內容可能讀錯或改寫失真，<strong className="font-semibold">一律以原文為準</strong>；原文就在旁邊或附連結。
        </p>
      </DocSection>

      <DocSection id="comments" title="留言規範">
        <p>留言要登入，經管理員審核後才公開。下面這些內容不會通過，已公開的也會被移除：</p>
        <ul className="list-disc space-y-1.5 pl-5">
          <li>人身攻擊、歧視、騷擾或恐嚇</li>
          <li>沒有根據的指控，或可能損害他人名譽的不實內容</li>
          <li>自己或他人的個人資料（電話、地址、身分證字號等）</li>
          <li>廣告、募款連結、與組織無關或重複的內容</li>
          <li>其他違反法律的內容</li>
        </ul>
        <p>
          留言內容由留言者自行負責。留言即表示同意本站在網站上顯示該留言與你的顯示名稱。看到違規的留言，請用
          <TextLink href="/about#report" className="mx-1">
            資料有誤回報
          </TextLink>
          表單檢舉，寫出是哪一則；管理員確認後移除。多次違規的帳號會被停用。
        </p>
      </DocSection>

      <DocSection id="corrections" title="更正與下架">
        <p>
          發現資料錯誤、缺漏，或希望某筆內容下架（例如個人資料、組織標誌），請用
          <TextLink href="/about#report" className="mx-1">
            資料有誤回報
          </TextLink>
          表單告訴我們，不用登入；也可以寫信到
          <TextLink href={`mailto:${SITE_EMAIL}`} className="mx-1">
            {SITE_EMAIL}
          </TextLink>
          。本站會在 30 天內處理；用表單需要回覆的，請留下聯絡 Email。
        </p>
        <p>
          組織想補充年報、財報，或提供捐款資料，請看
          <TextLink href="/for-orgs" className="ml-1">
            給非營利組織
          </TextLink>
          。原始資料本身有誤時，請同時向原公告機關申請更正，本站下次更新會一起修正。個人資料的處理方式見
          <TextLink href="/privacy" className="ml-1">
            隱私權政策
          </TextLink>
          。
        </p>
      </DocSection>

      <DocSection id="citing" title="引用方式">
        <p>歡迎引用本站整理的內容做報導、研究或分享，請註明出處與連結，例如：</p>
        <p className="surface px-4 py-3 text-sm text-ink-700 sm:px-5">
          資料來源：非營利檔案 NPOFile（https://npofile.com），整理自衛生福利部公益勸募管理系統。
        </p>
        <ul className="list-disc space-y-2 pl-5">
          <li>
            政府開放資料依《政府資料開放授權條款－第 1 版》利用，引用時請一併標示原提供機關；各資料集與機關列在
            <TextLink href="/about#sources" className="ml-1">
              資料說明
            </TextLink>
            。
          </li>
          <li>公開資訊觀測站、保險業公開資訊觀測站、群眾集資平台等非政府開放資料，著作權屬原網站，引用請依原網站的規定。</li>
          <li>請不要把本站的揭露層級寫成「評分」「評鑑」或「本站推薦」。</li>
        </ul>
      </DocSection>

      <DocSection id="funder-list" title="購買企業捐款名單">
        <p>
          這一段只適用於付費的
          <TextLink href="/funder-list" className="mx-1">
            企業捐款名單
          </TextLink>
          檔案，跟網站上免費查的資料分開。其他條款照樣適用。
        </p>
        <ul className="list-disc space-y-2 pl-5">
          <li>
            <strong className="font-semibold">資料來源：</strong>名單整理自政府機關與各組織公開的捐款徵信、捐贈清冊等資料。本站不保證名單完整、正確或即時，跟原始來源不一致時，以原始來源為準。
          </li>
          <li>
            <strong className="font-semibold">內容：</strong>名單有企業與法人的名稱、類型、查得到的統一編號與捐款紀錄摘要，分成優先開發 30 家與捐款金額前 200 大（捐給自家、同產業、大學或智庫的不計入），不是該領域的全部企業；優先 30 家附推薦原因、對方公開的公司或部門聯絡方式，有公開申請辦法的也會寫明（都可能異動），不含個人姓名與私人信箱。有些企業是因為公開收提案，或查得到支持這類團體而列入，在本站的捐款紀錄裡還沒有捐給該領域的資料，檔案裡會寫明；不同領域的名單會有重複的企業。另外附一份該領域的企業提案模板（Word 檔）。捐過不代表會再捐，本站不保證募款成效。
          </li>
          <li>
            <strong className="font-semibold">年版：</strong>名單標示年版，目前販售的是 {FUNDER_LIST_EDITION}，檔案裡寫明捐款紀錄整理到哪一天、聯絡窗口哪一天查證。{FUNDER_LIST_EDITION_NOTE}
          </li>
          <li>
            <strong className="font-semibold">使用範圍：</strong>名單檔案只能用在購買者自己組織的募款研究與開發，不得轉售、轉交他人或公開散布。提案模板可以自己改，用在購買者自己組織的提案。這項限制只針對購買的檔案，不影響上面的〈引用方式〉與本站的開放資料。
          </li>
          <li>
            <strong className="font-semibold">聯繫企業：</strong>請遵守個人資料保護法等相關法規。因使用名單產生的糾紛，由購買者自行負責。
          </li>
          <li>
            <strong className="font-semibold">不適用 7 日解除權：</strong>
            {FUNDER_LIST_NO_WITHDRAWAL}結帳時會請你填「同意」，沒有你的同意，本站不會寄出名單。
          </li>
          <li>
            <strong className="font-semibold">取消與退款：</strong>
            <FunderListRefund />
            這不影響你依其他法律可以主張的權利（例如檔案有瑕疵）。付款即表示同意這份退款規則與條款，並以付款當時的版本為準。
          </li>
          <li>
            <strong className="font-semibold">發票：</strong>這是購買名單，不是捐款，不開捐款收據。電子發票由 Portaly 開立。
          </li>
          <li>買不買名單，都不影響組織的揭露層級、裁罰紀錄與排序。</li>
        </ul>
      </DocSection>

      <DocSection id="liability" title="免責聲明">
        <ul className="list-disc space-y-2 pl-5">
          <li>本站依現況提供，不保證資料完整、正確、即時，也不保證網站不中斷或沒有錯誤。</li>
          <li>任何人依本站資料做出的捐款、合作、報導或其他決定，由決定者自行判斷並負責；在法律允許的範圍內，本站不負賠償責任。</li>
          <li>本站連到的外部網站（政府機關、組織官網等）由各網站自行負責，內容與本站無關。</li>
          <li>不得用程式大量抓取造成網站負擔，或用本站資料從事違法行為。</li>
        </ul>
      </DocSection>

      <DocSection id="law" title="條款更新與準據法">
        <p>
          本站可能修改這份條款，修改後會更新頁首的「最後更新」日期；修改後繼續使用本站，即表示同意修改後的條款。
        </p>
        <p>本條款依中華民國法律解釋。因本站引起的爭議，雙方同意以臺灣臺北地方法院為第一審管轄法院。</p>
      </DocSection>
    </DocPage>
  );
}
