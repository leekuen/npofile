import type { Metadata } from "next";
import { type ReactNode, Suspense } from "react";

import { LevelLadder } from "@/components/home-landing";
import { PageHero } from "@/components/page-hero";
import { Skeleton, TextLink } from "@/components/ui";
import { formatMoney } from "@/lib/format";
import { ApiUnavailableError, getStats } from "@/lib/server-api";
import { ReportForm } from "@/components/report-form";
import { jsonLdString } from "@/lib/org-seo";
import { absoluteUrl } from "@/lib/site";
import { siteDatasetJsonLd } from "@/lib/structured-data";
import { ScrollToHash } from "@/components/hash-highlight";

// LK-148：每頁自己的描述與 canonical（帶 ?page=、?q= 的都指回這一頁）
export const metadata: Metadata = {
  title: "資料說明",
  description: "本站資料從哪裡來、每天何時更新、近 5 年與實募金額等數字怎麼算、揭露層級怎麼分，以及發現資料有錯時怎麼回報。",
  alternates: { canonical: "/about" },
};

const SOURCES = [
  {
    name: "財政部非營利事業機關團體資料集",
    url: "https://eip.fia.gov.tw/data/BGMOPEN99.csv",
    what: "組織名冊：統一編號、名稱、縣市、營運狀態",
  },
  {
    name: "財政部全國營業(稅籍)登記資料集",
    url: "https://data.gov.tw/dataset/9400",
    what: "有營業稅籍的財團法人、社團法人（例：企業基金會）：統一編號、名稱、縣市；分支、附設單位、門市不收",
  },
  {
    name: "衛生福利部公益勸募管理系統",
    url: "https://sasw.mohw.gov.tw/app39/",
    what: "勸募團體的基本資料與年度募款、每一個勸募活動、活動公開的捐贈人清冊、違規公告（裁罰）",
  },
  {
    name: "經濟部商工登記公示資料",
    url: "https://data.gcis.nat.gov.tw/",
    what: "捐款企業的統一編號、代表人、資本額（名稱完全相同才對上）",
  },
  {
    name: "臺灣證券交易所、證券櫃檯買賣中心 企業 ESG 資訊揭露彙總資料",
    url: "https://openapi.twse.com.tw/",
    what: "上市櫃公司自行申報的溫室氣體排放、再生能源、人力與氣候治理內容，放在對到的捐款企業頁（統一編號相同，沒有統編時公司全名相同才對上；每週更新，本站不查證、不改寫）",
  },
  {
    name: "公開資訊觀測站重大訊息（企業捐贈）",
    url: "https://mops.twse.com.tw/mops/#/web/t05st02",
    what: "上市櫃公司董事會通過捐贈時發布的重大訊息：捐款公司、受贈對象、金額、事實發生日（受贈對象名稱跟組織完全相同才對上；金額寫成範圍的照原文顯示、不算進加總）",
  },
  {
    name: "保險業公開資訊觀測站 捐贈情形表",
    url: "https://ins-info.ib.gov.tw/customer/announceinfo.aspx",
    what: "每家壽險、產險公司依法公開的對公益團體捐贈：受贈團體、日期、金額（對組織的方式同上；捐給政黨的不顯示）",
  },
  {
    name: "衛生福利部對民間團體及個人補(捐)助經費彙總表",
    url: "https://data.gov.tw/dataset/44952",
    what: "衛福部（含社會及家庭署等）每季公開的補助案件：補助機關、事項、核准日、金額（名稱完全相同才對上，附設單位算給上層法人）",
  },
  {
    name: "勞動部就業安定基金補(捐)助季報表",
    url: "https://data.gov.tw/dataset/128781",
    what: "就業安定基金（多元培力就業計畫、身障就業等）每季公開的補助案件，對組織的方式同上",
  },
  {
    name: "勞動部勞動力發展署及所屬補(捐)助經費季報表",
    url: "https://data.gov.tw/dataset/143623",
    what: "勞動力發展署與各分署的補助案件（公務預算與特別預算），對組織的方式同上；表上寫「對個人」的不收，跟就業安定基金重複列的只算一次",
  },
  {
    name: "教育部國民及學前教育署補(捐)助經費彙總表",
    url: "https://data.gov.tw/dataset/48670",
    what: "國教署每季公開的補助案件，對組織的方式同上",
  },
  {
    name: "新住民發展基金獎補助經費季報表",
    url: "https://data.gov.tw/dataset/86171",
    what: "新住民發展基金補助個人及團體的案件（不含補助縣市政府），對組織的方式同上",
  },
  {
    name: "海洋委員會主管預算補(捐)助經費彙總表",
    url: "https://data.gov.tw/dataset/139265",
    what: "海委會（含所屬機關）每季公開的補助案件，對組織的方式同上；民國 111、112 年只公開 PDF，沒有收錄",
  },
  {
    name: "臺北市政府勞動局違反勞動基準法事業單位公布總表",
    url: "https://data.gov.tw/dataset/121435",
    what: "勞動局依勞基法公布的處分（處分日期、文號、違反條款、罰鍰），只收非營利組織的，標示為「勞動法令」；負責人姓名不收",
  },
  {
    name: "勞動部違反勞動法令事業單位（雇主）查詢系統",
    url: "https://announcement.mol.gov.tw/",
    what: "全國各縣市勞動局、勞保局、職安署依勞基法、職安法、就服法、勞退條例等公布的處分，只收非營利組織的，標示為「勞動法令」；負責人姓名不收",
  },
  {
    name: "環境部列管事業污染源裁處資料",
    url: "https://data.gov.tw/dataset/34101",
    what: "各縣市環保局與環境部對列管事業的裁處（處分日期、裁處書字號、違反法條、罰鍰、違規事實），用統一編號對到站上的組織，標示為「環境保護」；違規人名稱與地址不收",
  },
  {
    name: "行政院公共工程委員會拒絕往來廠商公告",
    url: "https://data.gov.tw/dataset/5988",
    what: "機關依政府採購法第 101 條公告停權的廠商（停權期間、公告機關、違反款次、案名），用統一編號對到站上的組織，標示為「政府採購停權」；負責人、身分證、聯絡人與地址不收",
  },
  {
    name: "衛生福利部社福人員勞動申訴及溝通平臺 違規停止補助名單",
    url: "https://socialcom.mohw.gov.tw/swalPublic/front/taIndex",
    what: "受衛福部補助的單位薪資未全額給付或要員工回捐薪資，查到屬實後停止補助並公布名稱（公告單位、查獲屬實日、事由、停止補助期間），停補期間已過的也收，標示為「社福補助停止」",
  },
  {
    name: "衛生福利部社會及家庭署 兒少權益保障資訊網 兒少法裁罰專區",
    url: "https://crc.sfaa.gov.tw/ChildYoungLaw/Sanction",
    what: "各縣市政府依兒童及少年福利與權益保障法處分兒少福利機構（安置機構、育幼院、托嬰中心等）的紀錄（處分機關、裁罰日期、裁罰依據與違法條文、事實摘要），附設機構歸到母法人，標示為「兒少權益」；只收對象是機構的，負責人與行為人姓名不收，事實摘要裡的姓名以○○○代替",
  },
  {
    name: "挖貝 WaBay 群眾集資平台",
    url: "https://wabay.tw",
    what: "非營利組織提的集資專案（非政府資料，另外標示，不算進揭露層級與任何加總）",
  },
];

// 揭露層級（LK-102）：桌機畫表格、手機畫卡片，兩邊同一份資料，數字與用語一致
const LEVELS = [
  {
    medal: "銅",
    what: "身分可查",
    need: "營運中，而且統一編號、團體類型、地址、宗旨（勸募用途或主管機關名冊的成立宗旨）、電話或官網都有",
  },
  {
    medal: "銀",
    what: "活動可查",
    need: "近 5 年有看得到的活動：政府許可的勸募活動、政府補助，或主管機關名冊上的主要業務。有辦勸募的，募到款、而且成果備查期限已過的活動都要已向主管機關成果備查（依公益勸募條例第 18 條，期限是勸募活動期滿後 30 日；還沒到期的先不算，逾期才補交的也算交了）",
  },
  {
    medal: "金",
    what: "財務可查",
    need: "最近兩個年度內有財務報告，至少看得到總收入與總支出",
  },
  {
    medal: "鑽石",
    what: "長期可查",
    need: "連續 3 個年度都有財務報告，而且最近兩個年度內有年報或工作／成果報告（不看有沒有經會計師查核：公開了財報就算）",
  },
];

// 本頁目錄：順序與下面各節相同
const TOC = [
  ["sources", "資料從哪來"],
  ["ai", "程式或 AI 整理的內容"],
  ["report", "資料有誤怎麼辦"],
  ["public-raised", "公開募款不是全部捐款"],
  ["period", "收哪些期間"],
  ["score", "揭露層級怎麼算"],
  ["categories", "分類怎麼來"],
  ["donors", "捐款人與隱私"],
] as const;

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="scroll-mt-24 space-y-3">
      <h2 id={id} className="scroll-mt-32 font-display text-2xl leading-tight font-extrabold text-ink-900 md:text-[1.75rem]">
        {title}
      </h2>
      <div className="space-y-3 text-sm leading-relaxed text-ink-800 sm:text-base">{children}</div>
    </section>
  );
}

export default function AboutPage() {
  return (
    <div className="space-y-8 md:space-y-12">
      {/* LK-148：整個資料庫當成一份資料集，附上每個政府來源 */}
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: jsonLdString(siteDatasetJsonLd(absoluteUrl("/about"), SOURCES)) }}
      />
      {/* LK-126：頁首改成和首頁同一套色帶；內容左邊加本頁目錄（手機是一排膠囊） */}
      <PageHero eyebrow="每一筆都有出處" title="資料說明" lead="這裡的資料都來自公開來源，每天凌晨更新一次。以下說明收了什麼、數字怎麼算、怎麼回報錯誤。" />
      <div className="grid gap-8 lg:grid-cols-[12rem_minmax(0,48rem)] lg:gap-14">
        <nav aria-label="本頁內容" className="lg:sticky lg:top-24 lg:self-start">
          <ul className="flex flex-wrap gap-2 lg:block lg:space-y-0.5 lg:border-l lg:border-ink-200">
            {TOC.map(([id, label]) => (
              <li key={id}>
                <a
                  href={`#${id}`}
                  className="inline-flex min-h-11 items-center rounded-full border border-ink-300 bg-white px-4 text-sm font-medium text-ink-800 hover:border-brand-400 hover:text-brand-900 lg:-ml-px lg:flex lg:min-h-0 lg:rounded-none lg:border-0 lg:border-l-2 lg:border-transparent lg:bg-transparent lg:py-2 lg:pl-4 lg:hover:border-brand-500"
                >
                  {label}
                </a>
              </li>
            ))}
          </ul>
        </nav>
        <article>
          <Suspense fallback={<Skeleton className="h-96 w-full" />}>
            <AboutBody />
          </Suspense>
        </article>
      </div>
    </div>
  );
}

/** 期間的起始年度與個人捐款人門檻從後端讀（跟實際規則同一個來源）；讀不到就用不帶數字的寫法 */
async function AboutBody() {
  let since: number | null = null;
  let threshold: number | null = null;
  try {
    const stats = await getStats();
    since = stats.since_roc_year;
    threshold = stats.donor_individual_threshold;
  } catch (e) {
    if (!(e instanceof ApiUnavailableError)) throw e;
  }
  const window5 = since ? `近 5 年（民國 ${since} 年起）` : "近 5 年";

  return (
    <div className="space-y-12 md:space-y-14">
      <ScrollToHash />
      <Section id="sources" title="資料從哪來">
        <ul className="surface divide-y divide-ink-100">
          {SOURCES.map((s) => (
            <li key={s.name} className="reveal-row px-4 py-3.5 sm:px-5">
              <p className="font-semibold text-ink-900">
                <TextLink href={s.url}>{s.name}</TextLink>
              </p>
              <p className="mt-1 text-sm text-ink-700">{s.what}</p>
            </li>
          ))}
        </ul>
        <p>
          政府開放資料依《政府資料開放授權條款－第 1 版》利用，提供機關即上面列的各機關。資料以各來源公告為準；發現與來源不符時，以來源為準。
          本站的角色與引用方式見
          <TextLink href="/terms" className="ml-1">
            服務條款
          </TextLink>
          。
        </p>
      </Section>

      <Section id="ai" title="哪些內容是程式或 AI 整理的">
        <p>
          本站剛起步，資料由程式從上面的公開來源自動抓下來、整理後<strong className="font-semibold">直接上架</strong>，沒有人工逐筆核對。
          政府開放資料照原樣整理；下面這幾種是程式或 AI 從文件裡「讀」出來的，比較可能出錯：
        </p>
        <ul className="list-disc space-y-2 pl-5">
          <li>
            <strong className="font-semibold">財報數字</strong>：組織官網或自律聯盟公開的財務報告 PDF，由程式讀取文字；掃描檔用影像辨識，或交給 AI（Anthropic 的 Claude）讀表格。
            上架前程式會自己對帳（例如收入減支出要等於餘絀、明細加起來不能超過合計），對不上的先不上架。畫面上會標「影像辨識」或「AI 讀取」。
          </li>
          <li>
            <strong className="font-semibold">組織介紹</strong>：從主管機關名冊的成立宗旨、組織在台灣公益資訊中心會員頁寫的介紹，或組織官網的「關於我們」整理而來。標「由本站用 AI 整理」的，是交給 AI（Anthropic 的 Claude）只根據原文改寫成白話，旁邊都可以看原文與出處。還沒經過 AI 整理的不顯示。
          </li>
          <li>
            <strong className="font-semibold">年報、財報與捐贈名單的歸類</strong>：程式依官網上的連結文字判斷是哪一年、哪一種報告；捐贈名單清冊由程式逐列讀出姓名與金額。
          </li>
          <li>
            <strong className="font-semibold">名稱比對</strong>：補助、新聞、企業捐贈只寫組織名稱時，程式用名稱比對到統一編號，名稱相近的組織可能對錯。
          </li>
        </ul>
        <p>每一筆都附原始來源連結；數字和原始文件不同時，請以原始文件為準，也歡迎告訴我們。</p>
      </Section>

      <Section id="report" title="資料有誤怎麼辦">
        <p>
          看到錯的、少的，或希望下架的內容（例如個人資料），填下面的表單就會送到管理員手上，不用登入。
          在組織頁底下回報，會自動帶上是哪個組織。
        </p>
        <div className="surface px-4 py-4 sm:px-5">
          <ReportForm />
        </div>
      </Section>

      {/* LK-167：站上「公開募款」的唯一完整定義，組織頁、列表、問答的短說明都連到這裡 */}
      <Section id="public-raised" title="公開募款不是全部捐款">
        <p>
          站上的「公開募款」，是組織申請公益勸募許可、向大眾募款後，在衛福部公益勸募管理系統申報的
          <strong className="font-semibold">實募金額</strong>；組織在群眾集資平台的專案也一起算（同一年已申報勸募的，不再重複加）。
        </p>
        <p>
          依公益勸募條例，<strong className="font-semibold">向不特定的大眾募款</strong>才需要先申請許可、事後申報。下面這些捐款不必申請，就不會出現在這裡：
        </p>
        <ul className="list-disc space-y-1.5 pl-5">
          <li>捐款人主動捐的錢，例如自己上官網設定定期定額</li>
          <li>向會員或組織內部人員募的錢</li>
          <li>企業指定捐贈</li>
          <li>邀請特定對象參加的募款餐會、義賣</li>
        </ul>
        <p>
          所以組織實際收到的捐款，通常比「公開募款」多。想看全部，請看組織頁「財務」分頁裡財報的
          <strong className="font-semibold">捐款收入</strong>。也因此，沒有公開募款紀錄不代表沒有人捐款；用這個數字比較組織規模時也要小心。
        </p>
      </Section>

      <Section id="period" title="收哪些期間">
        <p>
          募款、勸募活動、捐款紀錄只收{window5}，比較有參考性，也讓頁面載入快。<strong className="font-semibold">裁罰紀錄全部年度都保留</strong>，不會因為時間過去而消失。
        </p>
        <p>
          組織頁上的裁罰分成重大、一般、輕微三級：重大的不論多久以前都直接列出，近 5 年的一般也直接列出，輕微的與更早的一般收在「其他紀錄」裡。
          <TextLink href="/penalty-levels" className="ml-1">
            裁罰怎麼分級
          </TextLink>
        </p>
      </Section>

      <Section id="score" title="揭露層級怎麼算">
        <p>
          揭露層級看組織在政府與公開來源上留下了多少看得到的資料，分銅、銀、金、鑽石四級，要依序達到：前一級達到了，下一級才算。
          每一條都是站上查得到來源的資料，不收組織自己填的內容。層級不是好壞評等，也不代表本站背書；受裁罰不影響層級，另外標示。
        </p>
        <div className="rounded-[1.25rem] bg-brand-900 px-5 pt-6 pb-5 md:px-8">
          <LevelLadder />
        </div>
        <div className="surface px-4 sm:px-5">
          {/* 桌機（md 以上）維持原表格 */}
          <div className="hidden overflow-x-auto md:block">
            <table className="w-full min-w-[28rem] border-collapse text-sm">
              <thead>
                <tr className="border-b border-ink-200 text-left text-ink-600">
                  <th scope="col" className="py-2 pr-4 font-medium">等級</th>
                  <th scope="col" className="py-2 pr-4 font-medium">代表什麼</th>
                  <th scope="col" className="py-2 font-medium">要有哪些資料（全部都要）</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ink-100">
                {LEVELS.map((l) => (
                  <tr key={l.medal}>
                    <td className="py-2 pr-4 whitespace-nowrap tabular-nums">{l.medal}</td>
                    <td className="py-2 pr-4 whitespace-nowrap font-medium">{l.what}</td>
                    <td className="py-2">{l.need}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {/* 手機（md 以下）：一級一張卡，不用左右滑就讀得完 */}
          <ul className="divide-y divide-ink-100 md:hidden">
            {LEVELS.map((l) => (
              <li key={l.medal} className="py-3 first:pt-0 last:pb-0">
                <p className="flex items-baseline gap-2">
                  <span className="font-semibold tabular-nums text-ink-900">{l.medal}</span>
                  <span className="font-medium text-ink-800">{l.what}</span>
                </p>
                <p className="mt-1 text-ink-700">{l.need}</p>
              </li>
            ))}
          </ul>
        </div>
        <p className="text-ink-600">還沒達到銅級的是「未分級」，多半是只有財政部名冊上的名稱與縣市。已註銷、撤銷或歇業的組織不分層級。群眾集資平台上的專案沒有政府的成果備查，不算勸募活動。</p>
        <p>
          組織想知道怎麼升級、或想把揭露徽章貼到官網，請看 <TextLink href="/for-orgs">給非營利組織</TextLink>。
        </p>
      </Section>

      <Section id="categories" title="分類怎麼來">
        <p>
          大類先看衛福部登記的「勸募用途」。小類與服務對象（例：原住民、長者）是依組織名稱與近 5 年勸募活動的名稱推測的，畫面上會標「推測」，可能有誤。管理員修正過的分類，之後自動分類不會改掉。
        </p>
      </Section>

      <Section id="donors" title="捐款人與隱私">
        <ul className="list-disc space-y-2 pl-5">
          <li>企業與團體捐款人全部列出，可以看到捐給哪些組織、捐了多少。</li>
          <li>
            個人捐款人只在同一個勸募活動累計捐款達
            {threshold ? ` ${formatMoney(threshold)} ` : "門檻金額"}
            才顯示姓名，而且只出現在受捐組織的頁面；其餘只算人次與金額。
          </li>
          <li>匿名、「善心人士」，以及超商、電商、行動支付平台代收的小額捐款，不列名稱。</li>
          <li>收據編號不公開。</li>
        </ul>
        <p>
          公開姓名的依據，以及本人怎麼申請不在本站顯示，見
          <TextLink href="/privacy#public-names" className="ml-1">
            隱私權政策
          </TextLink>
          。
        </p>
      </Section>
    </div>
  );
}
