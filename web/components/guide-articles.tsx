import Link from "next/link";
import type { ReactNode } from "react";

import { DocSection } from "@/components/doc-page";
import { HeroSearch } from "@/components/page-hero";
import { TextLink } from "@/components/ui";
import { PENALTY_SCOPE } from "@/lib/disclaimers";
import { POPULAR_GROUPS } from "@/lib/guide-orgs";
import { formatGuideDate, type Guide, guidePath, GUIDES, JUDGMENT_SEARCH, LAWS, type LawKey, lawUrl, MOHW_CHARITY_SYSTEM, NTBNA_E_RECEIPT } from "@/lib/guides";

import { GuideCausePicks, GuideGroup } from "./guide-cards";

// LK-251：捐款指南各篇的內文。標題、問答、出處在 lib/guides.ts；這裡只放正文。
// 法條一律用 <Law>，連到全國法規資料庫的條文頁。

/** 法條連結：「公益勸募條例第 7 條」→ 全國法規資料庫該條 */
function Law({ law, n, label }: { law: LawKey; n: number; label?: string }) {
  return <TextLink href={lawUrl(LAWS[law].pcode, n)}>{label ?? `${LAWS[law].name}第 ${n} 條`}</TextLink>;
}

function G({ slug, children }: { slug: string; children: ReactNode }) {
  return <TextLink href={guidePath(slug)}>{children}</TextLink>;
}

function Bullets({ children }: { children: ReactNode }) {
  return <ul className="list-disc space-y-2 pl-5">{children}</ul>;
}

/** 「在本站怎麼看」：每一步對應到站上的哪個地方 */
function OnSite({ children }: { children: ReactNode }) {
  return (
    <p className="rounded-xl border border-brand-200 bg-brand-50 px-4 py-3 text-sm leading-relaxed text-ink-800">
      <span className="mr-1.5 font-semibold text-brand-900">在本站</span>
      {children}
    </p>
  );
}

/** 現在就查：搜尋組織名稱或統一編號，送到首頁的搜尋結果（同頁首搜尋） */
export function GuideCheckNow({ id = "guide-q" }: { id?: string }) {
  return (
    <section aria-labelledby={`${id}-title`} className="rounded-2xl bg-brand-900 px-5 py-6 text-white sm:px-7">
      <h2 id={`${id}-title`} className="font-display text-xl font-extrabold">
        現在就查
      </h2>
      <form role="search" action="/" className="mt-3">
        <HeroSearch id={id} label="組織名稱、簡稱或統一編號" labelHidden placeholder="例：家扶、00969129" submit="查詢" />
      </form>
      <p className="mt-3 text-sm text-white/80">
        範例：
        <Link href="/orgs/00969129" className="ml-1 text-white underline underline-offset-2 hover:text-brand-200">
          財團法人創世社會福利基金會
        </Link>
      </p>
    </section>
  );
}

function CheckBeforeDonating() {
  return (
    <>
      <DocSection id="identity" title="1. 確認是哪一家">
        <p>
          名稱相近的組織很多，例如同一個名字可能有「基金會」和「協會」兩個不同單位。先用名稱找到組織，再用統一編號確認是同一家；之後的每一步都用統一編號查，才不會查錯。
        </p>
        <p>
          順便看組織的類型：財團法人、社團法人、人民團體依法要公開的資料不一樣，差別見
          <G slug="foundation-vs-association">財團法人、社團法人、人民團體差在哪</G>。
        </p>
        <OnSite>用名稱、常見簡稱或統一編號搜尋，組織頁「總覽」分頁有統一編號、類型、登記地址與官網。</OnSite>
      </DocSection>

      <DocSection id="permit" title="2. 有沒有勸募許可">
        <p>
          勸募團體為公益目的募集財物，要先向主管機關申請許可（<Law law="charity" n={7} />
          ）。勸募人員要主動出示許可文件與工作證，用媒體宣傳時可以只寫許可文號（<Law law="charity" n={15} />
          ）。看到街頭、網路或電視上的募款，可以先找這個字號。
        </p>
        <p>
          查不到許可不一定有問題：向會員或所屬人員募款、接受外界主動捐贈的，依<Law law="charity" n={6} />
          開收據、定期公開徵信、依指定用途使用，不另申請勸募許可；宗教與政治活動的募款也不適用這個條例（<Law law="charity" n={3} />）。字號怎麼查、過期代表什麼，見
          <G slug="fundraising-permit">公益勸募許可字號是什麼、怎麼查</G>。
        </p>
        <OnSite>組織頁「募款與捐款人」分頁列出近 5 年收錄到的勸募活動、許可文號與實募金額。</OnSite>
      </DocSection>

      <DocSection id="finance" title="3. 看財報與年報">
        <p>
          財團法人每年結束後五個月內，要把前一年度的工作報告與財務報表送主管機關備查，備查後一個月內公開（<Law law="foundations" n={25} />
          ）。社會團體則要在會計年度結束後三個月內，把工作報告與會計報告提會員大會通過、報主管機關備查（
          <Law law="socialGroupFinance" n={11} />）。
        </p>
        <p>
          看財報時先看收入從哪裡來、錢花到哪裡去，再對照年報看實際做了什麼。怎麼讀見<G slug="read-financial-reports">怎麼看非營利組織的財務報表</G>。
        </p>
        <OnSite>組織頁「財務與年報」分頁整理了收入、支出、淨資產，並附上組織公開的原始報告。</OnSite>
      </DocSection>

      <DocSection id="penalties" title="4. 查裁罰紀錄">
        <p>
          主管機關會公告違規事實與處罰，例如未經許可勸募、經制止仍不遵從的（<Law law="charity" n={24} />
          ）；勞動、環保等法令的裁罰也各有公告。晚繳滯納金這類小額紀錄和勸募許可被廢止，嚴重程度差很多，看的時候先看處分事由與日期。
        </p>
        <p>
          裁罰只有行政機關的處分，{PENALTY_SCOPE}。法院判決要到
          <TextLink href={JUDGMENT_SEARCH.url}>{JUDGMENT_SEARCH.label}</TextLink>
          另外查，用組織名稱當檢索字詞。還沒判決的案件查不到；性侵害案件的判決書不會寫出能認出被害人的資訊（
          <Law law="sexualAssault" n={15} />
          ），機構名稱也可能被遮掉。所以查不到，不代表沒有。
        </p>
        <OnSite>
          組織頁「受裁罰紀錄」分頁依重大、一般、輕微分級列出，分法見<TextLink href="/penalty-levels">裁罰怎麼分級</TextLink>。
        </OnSite>
      </DocSection>

      <DocSection id="donor-lists" title="5. 看捐贈名單清冊">
        <p>
          勸募活動結束後 30 日內，組織要公告捐贈人資料與收支報告（<Law law="charity" n={18} />
          ）；財團法人每年也要公開前一年度的接受捐贈名單清冊，只公開捐贈者姓名或名稱與金額，捐贈者事先書面反對的不公開（
          <Law law="foundations" n={25} />）。清冊可以看出捐款主要來自少數大戶還是很多小額捐款人，也能找到你自己的捐款有沒有入帳。
        </p>
        <OnSite>
          組織頁「募款與捐款人」分頁列出企業與團體捐款人、捐贈人清冊摘要；個人捐款只列人次與金額，不列姓名。勸募清冊合計只算公益勸募活動的清冊，個人捐款另外算進年度捐贈清冊（見<TextLink href="/about#donors">資料說明</TextLink>）。
        </OnSite>
      </DocSection>
    </>
  );
}

function FundraisingPermit() {
  return (
    <>
      <DocSection id="what" title="許可是什麼">
        <p>
          勸募團體為公益目的募集錢或物品，叫做勸募活動，要先備妥申請書與文件，向主管機關申請許可（<Law law="charity" n={7} />
          ）：
        </p>
        <Bullets>
          <li>只在一個直轄市或縣市辦的勸募：向當地直轄市、縣市政府申請。</li>
          <li>跨直轄市或縣市的勸募：向中央主管機關衛生福利部申請。</li>
        </Bullets>
        <p>
          一次勸募活動期間最長一年（<Law law="charity" n={12} />），募到的錢要照許可的使用計畫使用，不得移作他用（
          <Law law="charity" n={19} />）。
        </p>
      </DocSection>

      <DocSection id="who" title="誰可以發起勸募">
        <p>
          依<Law law="charity" n={5} />，可以發起勸募的只有公立學校、行政法人、公益性社團法人、財團法人四種。政府機關原則上不得發起勸募，重大災害或國際救援時例外。
        </p>
        <p>以下情形不必申請勸募許可：</p>
        <Bullets>
          <li>
            向會員或所屬人員募款、接受外界主動捐贈：仍要開收據、定期公開徵信、依指定用途使用，年度結束後把辦理情形與收支決算報主管機關（
            <Law law="charity" n={6} />）；公開徵信至少每六個月刊登一次捐贈人基本資料，重大災害或國際人道救援時至少每月一次（
            <Law law="charityRules" n={6} />）。
          </li>
          <li>
            宗教團體為宗教活動、政治團體或個人為政治活動募款，不適用公益勸募條例（<Law law="charity" n={3} />）。
          </li>
        </Bullets>
      </DocSection>

      <DocSection id="where" title="字號寫在哪裡">
        <Bullets>
          <li>
            街頭或上門募款：勸募人員要主動出示主管機關的許可文件與勸募團體發的工作證；用媒體宣傳時，可以只寫出許可文號（
            <Law law="charity" n={15} />）。
          </li>
          <li>
            收據：要寫勸募許可文號、捐贈人、捐贈金額或物品、捐贈日期（<Law law="charity" n={16} />）。
          </li>
        </Bullets>
      </DocSection>

      <DocSection id="lookup" title="怎麼查">
        <Bullets>
          <li>
            衛生福利部許可的勸募：到<TextLink href={MOHW_CHARITY_SYSTEM.url}>{MOHW_CHARITY_SYSTEM.label}</TextLink>
            查勸募活動，看團體名稱、活動名稱、期間是否和你看到的一致。
          </li>
          <li>縣市政府許可的勸募：部分縣市的許可不在衛生福利部系統裡，查不到時可以問該縣市的社會局處。</li>
        </Bullets>
        <OnSite>組織頁「募款與捐款人」分頁列出近 5 年收錄到的勸募活動與許可文號，可以先在這裡找。</OnSite>
      </DocSection>

      <DocSection id="after" title="募完之後要公開什麼">
        <Bullets>
          <li>
            勸募期滿隔天起 30 日內：公告捐贈人捐贈資料、勸募所得與收支報告，並報主管機關備查（<Law law="charity" n={18} />
            ）。
          </li>
          <li>
            錢用完後 30 日內（有正當理由可申請延長，最多 30 日）：使用情形經理事會或董事會通過後公告，連同成果報告、支出明細報主管機關備查，並在主管機關網站公告（
            <Law law="charity" n={20} />）。
          </li>
        </Bullets>
      </DocSection>

      <DocSection id="no-permit" title="沒有字號或過期">
        <p>
          發起人不是可以勸募的團體、沒有許可、或超過許可期間還在募款，募到的財物應返還捐贈人（<Law law="charity" n={22} />
          ）；經主管機關制止仍不遵從的，處新臺幣 4 萬元以上 20 萬元以下罰鍰，並公告名稱與違規事實（<Law law="charity" n={24} />）。
        </p>
        <p>覺得某個募款可疑時，可以向活動所在地的縣市社會局處，或跨縣市時向衛生福利部反映。</p>
      </DocSection>
    </>
  );
}

function ReadFinancialReports() {
  return (
    <>
      <DocSection id="where" title="財報去哪裡找">
        <Bullets>
          <li>
            財團法人：每年結束後五個月內送主管機關備查，備查後一個月內公開（<Law law="foundations" n={25} />
            ）。多數會放在官網的「財務報告」或「徵信」頁。
          </li>
          <li>
            社會團體：會計報告包含收支決算表、資產負債表、財產目錄、基金收支表（<Law law="socialGroupFinance" n={12} />
            ），提會員大會通過後報主管機關備查（<Law law="socialGroupFinance" n={11} />），財務收支要定期公告（
            <Law law="socialGroupFinance" n={20} />）。
          </li>
          <li>
            有勸募活動的：每次勸募的收支報告與使用情形，會在主管機關網站公告（<Law law="charity" n={20} />）。
          </li>
        </Bullets>
        <OnSite>組織頁「財務與年報」分頁最下面列出組織公開的原始報告，依年度排列。</OnSite>
      </DocSection>

      <DocSection id="income" title="收入從哪裡來">
        <p>常見的收入有捐款、政府補助、會費、服務或銷售收入、利息與投資收入。看兩件事：</p>
        <Bullets>
          <li>集中程度：大部分收入來自單一來源（例如一項政府委託案），來源一變動，服務就可能受影響。</li>
          <li>年度變化：捐款收入突然大增，可能是有大型災害勸募或一次性的大額捐贈，不一定每年都有。</li>
        </Bullets>
        <OnSite>組織頁「財務與年報」分頁的「收入從哪裡來」，把最近一年的收入依來源分開。</OnSite>
      </DocSection>

      <DocSection id="spending" title="錢花到哪裡去">
        <p>
          支出大致分成直接用在服務的業務支出，以及行政、人事、募款等管理支出。業務支出占比越高，代表越多錢直接用在服務對象身上，但要搭配下一節的限制一起看。
        </p>
        <p>
          勸募活動本身的成本另有上限：單次勸募的必要支出，可以從勸募所得支應的範圍是所得 1,000 萬元以下 15%；超過 1,000 萬元未滿 1 億元，為 150 萬元加超過部分的 8%；超過 1 億元，為 870 萬元加超過部分的 1%（
          <Law law="charity" n={17} />）。必要支出包括勸募所需的人事費、業務費等（<Law law="charityRules" n={11} />
          ）。這個上限只管該次勸募活動，公益勸募條例與財團法人法都沒有對整個組織的行政費比例訂標準。
        </p>
        <OnSite>組織頁「財務與年報」分頁的「每 100 元花在哪」，把公開的財報或勸募結案報告裡的支出分類畫成一條。</OnSite>
      </DocSection>

      <DocSection id="admin-ratio" title="行政費比例的限制">
        <Bullets>
          <li>分類方式各組織不同：同樣是社工的薪水，有的算業務支出，有的算人事行政，比例不能直接跨組織比較。</li>
          <li>太低不一定好：資訊系統、會計、人員訓練都算管理支出，長期壓得很低，服務品質不一定跟得上。</li>
          <li>規模與服務型態影響很大：直接發放物資的組織和提供長期照顧的組織，成本結構完全不同。</li>
        </Bullets>
        <p>比較可靠的看法是比同一個組織的往年，並搭配年報看服務人數、成果有沒有跟著支出變化。</p>
      </DocSection>

      <DocSection id="balance" title="結餘與淨資產">
        <p>
          年底淨資產是組織累積下來的資產扣掉負債。財團法人本來就有捐助成立的基金，淨資產高不代表錢沒用掉；長期照顧、助學這類服務也需要預留未來幾年的經費。
        </p>
        <p>
          勸募款用不完時，可以在計畫完成後三個月內，依原勸募的同類目的擬使用計畫，報主管機關同意後使用，再執行期限不超過三年（
          <Law law="charity" n={19} />）；沒有這樣處理的，要返還捐贈人，難以返還的繳交主管機關（<Law law="charity" n={22} />）。
        </p>
      </DocSection>

      <DocSection id="audit" title="會計師查核">
        <Bullets>
          <li>
            財團法人：財產總額或年度收入總額達主管機關訂的一定金額以上，財務報表要經會計師查核簽證（<Law law="foundations" n={24} />）。
          </li>
          <li>
            社會團體：決算金額 1,500 萬元以上的，得委請會計師簽證（<Law law="socialGroupFinance" n={11} />）。
          </li>
        </Bullets>
        <p>有會計師查核報告時，先看查核意見是不是「無保留意見」；有保留或其他意見，報告裡會寫原因。</p>
      </DocSection>
    </>
  );
}

function DonationTaxDeduction() {
  return (
    <>
      <p className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm leading-relaxed text-amber-950">
        這篇整理法條怎麼寫，不是個人稅務建議；實際能扣多少、要附什麼，以國稅局認定為準。
      </p>

      <DocSection id="limit" title="可以扣多少">
        <p>
          報綜合所得稅時，納稅義務人、配偶及受扶養親屬對教育、文化、公益、慈善機構或團體的捐贈，可以列舉扣除，總額以綜合所得總額的 20% 為限（
          <Law law="incomeTax" n={17} />）。
        </p>
        <p>例外：有關國防、勞軍的捐贈，以及對政府的捐獻，不受金額限制（同條）。</p>
      </DocSection>

      <DocSection id="who" title="捐給誰才能扣">
        <p>
          所得稅法說的教育、文化、公益、慈善機關或團體，限於合於民法公益社團及財團的組織，或依其他法令向主管機關登記或立案成立的（
          <Law law="incomeTax" n={11} />）。
        </p>
        <Bullets>
          <li>捐給立案的基金會、協會：可以列舉。</li>
          <li>直接轉帳給個人（例如網路上的個人求助）：對方不是立案的機關或團體，不在這個範圍。</li>
          <li>捐給政府：屬於對政府的捐獻，不受 20% 限制。</li>
        </Bullets>
        <OnSite>不確定對方是不是立案團體，可以用名稱或統一編號搜尋，組織頁「總覽」分頁有組織類型與登記資料。</OnSite>
      </DocSection>

      <DocSection id="choose" title="列舉還是標準扣除">
        <p>
          標準扣除額與列舉扣除額只能擇一（<Law law="incomeTax" n={17} />
          ）。捐款加上其他可列舉的項目（例如保險費、醫藥費），合計比標準扣除額多，選列舉才划算；沒有比較多，捐款就不會再讓稅變少。
        </p>
      </DocSection>

      <DocSection id="receipt" title="收據與捐贈資料">
        <Bullets>
          <li>
            可以列舉的是你、配偶或受扶養親屬的捐贈（<Law law="incomeTax" n={17} />
            ），所以收據上的捐贈人要是這幾位；實際認定以國稅局為準。
          </li>
          <li>
            向勸募活動捐款，收據要寫勸募許可文號、捐贈人、金額與日期（<Law law="charity" n={16} />）。
          </li>
          <li>
            受贈單位有參加捐贈扣除額單據電子化的，會把個人現金捐贈資料上傳給國稅局，報稅時可以查詢下載、自動帶入，免附收據正本（<TextLink href={NTBNA_E_RECEIPT.url}>北區國稅局說明</TextLink>
            ）。這是受贈單位自願參加的，報稅時查不到的捐款，收據請自己保存。
          </li>
        </Bullets>
      </DocSection>

      <DocSection id="political" title="政治獻金另外算">
        <p>
          捐給政黨、政治團體與擬參選人，依<Law law="politicalDonations" n={19} />
          另外計算：每一申報戶可扣除的總額不超過當年度綜合所得總額的 20%，而且不超過新臺幣 20 萬元，不適用上面的公益捐贈扣除。
          沒有受贈收據、捐給最後沒有登記為候選人的擬參選人，或捐給推薦候選人得票率都未達 1% 的政黨，不能扣除（同條第 3 項）。
        </p>
      </DocSection>

      <DocSection id="business" title="公司捐款">
        <p>
          營利事業對合於所得稅法第 11 條第 4 項的機關、團體的捐贈，以不超過所得額的 10% 為限（<Law law="incomeTax" n={36} />
          ）。公司捐了哪些組織，可以在<TextLink href="/donors">捐款企業</TextLink>查。
        </p>
      </DocSection>
    </>
  );
}

function FoundationVsAssociation() {
  return (
    <>
      <DocSection id="foundation" title="財團法人">
        <p>
          財團法人是捐助人捐出一定財產，經主管機關許可並向法院登記成立的私法人（<Law law="foundations" n={2} />
          ）。設立時要訂捐助章程，寫明目的與所捐財產（<Law law="civilCode" n={60} />
          ），組織與管理方法由捐助人以捐助章程定之（<Law law="civilCode" n={62} />
          ）。民間捐助的財團法人要設董事會，董事 5 到 25 人（<Law law="foundations" n={39} />）。
        </p>
        <p>名稱裡有「基金會」的，多半是財團法人。</p>
      </DocSection>

      <DocSection id="association" title="社團法人與人民團體">
        <p>
          社團以人為基礎：公益社團登記前要經主管機關許可（<Law law="civilCode" n={46} />），設立時要訂章程（
          <Law law="civilCode" n={47} />），最高機關是總會（<Law law="civilCode" n={50} />）。
        </p>
        <p>
          人民團體分為職業團體、社會團體、政治團體三種（<Law law="civilAssociations" n={4} />
          ）。常見的協會、學會多半是社會團體。人民團體經主管機關核准立案後，「得」向法院辦理法人登記（
          <Law law="civilAssociations" n={11} />
          ），所以有的協會是社團法人，有的只有立案、沒有法人資格。
        </p>
      </DocSection>

      <DocSection id="compare" title="一張表比較">
        <div className="overflow-hidden rounded-xl border border-ink-200">
          <div aria-hidden className="hidden border-b border-ink-200 bg-ink-50 px-4 py-2 text-xs font-semibold text-ink-600 sm:grid sm:grid-cols-[7rem_minmax(0,1fr)_minmax(0,1fr)] sm:gap-4">
            <span />
            <span>財團法人</span>
            <span>社會團體</span>
          </div>
          <dl className="divide-y divide-ink-200 text-sm">
            {[
              ["怎麼成立", "捐出一定財產，經主管機關許可、向法院登記", "會員組成，經主管機關立案；登記後才是社團法人"],
              ["誰做決定", "董事會，依捐助章程", "會員（會員代表）大會；理事會、監事會依大會決議與章程執行"],
              ["每年要交什麼", "工作計畫與預算、工作報告與財務報表送主管機關備查", "預算、決算提會員大會通過後報主管機關"],
              ["依法要主動公開", "工作報告、財務報表、前一年度接受捐贈名單清冊（捐贈者書面反對的不公開）", "財務收支要定期公告；沒有像財團法人法那樣要求公開年度捐贈名單清冊"],
              ["能不能發起勸募", "可以", "公益性社團法人可以；沒有法人資格的不行"],
            ].map(([k, f, a]) => (
              <div key={k} className="grid gap-2 px-4 py-3 sm:grid-cols-[7rem_minmax(0,1fr)_minmax(0,1fr)] sm:gap-4">
                <dt className="font-semibold text-ink-900">{k}</dt>
                <dd className="text-ink-800">
                  <span className="mr-1 text-xs text-ink-600 sm:hidden">財團法人</span>
                  {f}
                </dd>
                <dd className="text-ink-800">
                  <span className="mr-1 text-xs text-ink-600 sm:hidden">社會團體</span>
                  {a}
                </dd>
              </div>
            ))}
          </dl>
        </div>
        <p className="text-sm text-ink-600">
          依據：<Law law="foundations" n={25} />、<Law law="foundations" n={39} />、<Law law="civilAssociations" n={18} />、
          <Law law="civilAssociations" n={34} />、<Law law="socialGroupFinance" n={11} />、<Law law="socialGroupFinance" n={20} />、
          <Law law="charity" n={5} />。
        </p>
      </DocSection>

      <DocSection id="what-to-check" title="捐款前能查什麼">
        <Bullets>
          <li>
            財團法人：官網或主管機關公開的財務報表與捐贈名單清冊（<Law law="foundations" n={25} />
            ），可以看出捐款從哪裡來、金額多大；捐贈者事先書面反對的不會列出。
          </li>
          <li>
            社會團體：依法要定期公告財務收支（<Law law="socialGroupFinance" n={20} />
            ），但沒有統一的公開平台；找不到時可以看勸募活動的公開徵信，或直接向協會索取。是公益性社團法人的，接受捐贈也要依<Law law="charity" n={6} />
            公開徵信。
          </li>
          <li>
            兩種都可以查勸募許可與裁罰紀錄，步驟見<G slug="check-before-donating">捐款前怎麼查一個基金會或協會</G>。
          </li>
        </Bullets>
        <OnSite>組織頁「財務與年報」分頁附上組織公開的原始清冊；「募款與捐款人」分頁整理出清冊上的企業與團體捐款人。</OnSite>
      </DocSection>
    </>
  );
}

function PopularCharities() {
  return (
    <>
      <DocSection id="how" title="這份名單怎麼來">
        <p>
          名單彙整自網路上常見的捐款推薦文章（出處列在文末），再補上幾家常被提起的大型機構，只收本站查得到統一編號的。本站沒有收費，也不替任何一家背書；每家附上的是公開資料，比較的判斷留給你。
        </p>
        <p>每一類的卡片依揭露層級高到低排。層級只代表資料公開得齊不齊，不代表服務做得好不好。</p>
      </DocSection>
      {POPULAR_GROUPS.map((g) => (
        <GuideGroup key={g.id} group={g} />
      ))}
      <ReadCard />
    </>
  );
}

/** 資料卡每一行在看什麼（兩篇清單型共用） */
function ReadCard() {
  return (
    <DocSection id="read-card" title="資料卡怎麼看">
      <Bullets>
        <li>
          <strong>揭露層級</strong>：右上角的獎牌，依組織公開了哪些資料評分，算法見<TextLink href="/about">資料說明</TextLink>。
        </li>
        <li>
          <strong>重大行政裁罰</strong>：衛福部、環境部、勞動部、工程會公告的裁罰裡有沒有重大的，{PENALTY_SCOPE}；點了看紀錄，分級方式見
          <TextLink href="/penalty-levels">裁罰怎麼分級</TextLink>。
        </li>
        <li>
          <strong>捐款用途</strong>：正在募款的公益勸募活動，沒有的話是最近一次。
        </li>
        <li>
          <strong>經費</strong>：最近一年財報裡每 100 元花在服務、行政、募款各多少；沒有財報時寫近 5 年公開募款金額。怎麼讀見
          <G slug="read-financial-reports">怎麼看非營利組織的財務報表</G>。
        </li>
      </Bullets>
    </DocSection>
  );
}

function DonateByCause() {
  return (
    <>
      <DocSection id="how" title="怎麼挑的">
        <p>跟本站首頁「幫我挑」同一套挑法，資料每天更新：</p>
        <Bullets>
          <li>有重大裁罰紀錄的不列。</li>
          <li>近 5 年有公益勸募紀錄，或現在正在募款。</li>
          <li>依揭露層級、有沒有進行中的募款、近 5 年公開募款金額排序；名稱看得出跟這個領域相關的優先。</li>
        </Bullets>
        <p>
          每個領域只列三家。想看常被推薦的大型機構，見<G slug="popular-charities">捐款機構推薦</G>。
        </p>
      </DocSection>
      <GuideCausePicks />
      <ReadCard />
    </>
  );
}

const BODIES: Record<string, () => ReactNode> = {
  "check-before-donating": CheckBeforeDonating,
  "fundraising-permit": FundraisingPermit,
  "read-financial-reports": ReadFinancialReports,
  "donation-tax-deduction": DonationTaxDeduction,
  "foundation-vs-association": FoundationVsAssociation,
  "popular-charities": PopularCharities,
  "donate-by-cause": DonateByCause,
};

export function GuideBody({ guide }: { guide: Guide }) {
  const Body = BODIES[guide.slug];
  return (
    <>
      <Body />
      <GuideCheckNow />
      <DocSection id="faq" title="常見問題">
        <dl className="space-y-5">
          {guide.faq.map((f) => (
            <div key={f.q}>
              <dt className="font-semibold text-ink-900">{f.q}</dt>
              <dd className="mt-1">{f.a}</dd>
            </div>
          ))}
        </dl>
      </DocSection>
      <DocSection id="sources" title={guide.sourcesTitle ?? "法規出處"}>
        <ul className="list-disc space-y-1.5 pl-5 text-sm">
          {guide.sources.map((s) => (
            <li key={s.url}>
              <TextLink href={s.url}>{s.label}</TextLink>
            </li>
          ))}
        </ul>
        <p className="text-sm text-ink-600">
          最後檢查：{formatGuideDate(guide.checked)}。法規會修正，引用前請以全國法規資料庫與主管機關公告為準。
        </p>
      </DocSection>
      <MoreGuides current={guide.slug} />
    </>
  );
}

function MoreGuides({ current }: { current: string }) {
  return (
    <nav aria-labelledby="more-guides" className="space-y-3 border-t border-ink-200 pt-8">
      <h2 id="more-guides" className="font-display text-xl font-extrabold text-ink-900">
        其他指南
      </h2>
      <ul className="space-y-2">
        {GUIDES.filter((g) => g.slug !== current).map((g) => (
          <li key={g.slug}>
            <TextLink href={guidePath(g.slug)}>{g.title}</TextLink>
          </li>
        ))}
        <li>
          <TextLink href="/guides">全部捐款指南</TextLink>
        </li>
      </ul>
    </nav>
  );
}
