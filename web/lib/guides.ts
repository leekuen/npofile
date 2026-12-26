// LK-251：捐款指南文章（教人怎麼查、怎麼判斷；不給稅務個案建議）。
// LK-259 加兩篇清單型：〈捐款機構推薦〉列網路常被推薦的機構（不是本站背書）、〈各議題捐款推薦〉沿用首頁「幫我挑」的挑法，都附本站資料卡。
// 內容放程式碼庫、不做後台。每篇的標題、描述、問答、出處都在這裡，頁面、sitemap、llms.txt、結構化資料共用這一份；
// 內文在 components/guide-articles.tsx。法規一律連全國法規資料庫的條文頁，改文章時重查並更新 checked。

export type GuideSource = { label: string; url: string };
export type GuideFaq = { q: string; a: string };

export type Guide = {
  slug: string;
  /** 頁面大標與 <title> */
  title: string;
  /** 列表卡片上的一句話，也是 meta description */
  description: string;
  /** 色帶上的小標 */
  eyebrow: string;
  /** 色帶上的引言 */
  lead: string;
  /** 首次發布（YYYY-MM-DD） */
  published: string;
  /** 法規與數字最後一次對過一手來源（YYYY-MM-DD） */
  checked: string;
  toc: readonly (readonly [string, string])[];
  /** 頁面下方「常見問題」那一區，同一份也給 FAQPage 結構化資料 */
  faq: GuideFaq[];
  sources: GuideSource[];
  /** 出處那一節的標題；沒寫是「法規出處」（LK-259 清單型文章的出處不全是法規） */
  sourcesTitle?: string;
};

import { POPULAR_COUNT, POPULAR_GROUPS } from "./guide-orgs.ts";

/** 〈各議題捐款推薦〉的目錄（LK-259）：首頁「幫我挑」的公益大類（orgs/taxonomy.py FIELDS，不含非公益類） */
export const CAUSE_FIELDS = [
  ["welfare", "社會福利"],
  ["education", "教育"],
  ["culture", "文化藝術"],
  ["health", "醫療健康"],
  ["environment", "環境保護"],
  ["animal", "動物保護"],
  ["international", "國際援助"],
  ["rights", "人權與公民"],
] as const;

const LAW = "https://law.moj.gov.tw/LawClass/LawSingle.aspx";
/** 全國法規資料庫單一條文頁 */
export function lawUrl(pcode: string, article: number): string {
  return `${LAW}?pcode=${pcode}&flno=${article}`;
}

/** 本站用到的法規（pcode 是全國法規資料庫的法規代碼） */
export const LAWS = {
  charity: { name: "公益勸募條例", pcode: "D0050138" },
  charityRules: { name: "公益勸募條例施行細則", pcode: "D0050146" },
  incomeTax: { name: "所得稅法", pcode: "G0340003" },
  politicalDonations: { name: "政治獻金法", pcode: "D0020049" },
  foundations: { name: "財團法人法", pcode: "I0020030" },
  civilAssociations: { name: "人民團體法", pcode: "D0050091" },
  civilCode: { name: "民法", pcode: "B0000001" },
  socialGroupFinance: { name: "社會團體財務處理辦法", pcode: "D0050097" },
  sexualAssault: { name: "性侵害犯罪防治法", pcode: "D0080079" },
} as const;

export type LawKey = keyof typeof LAWS;

export function lawSource(law: LawKey, article: number): GuideSource {
  const l = LAWS[law];
  return { label: `${l.name}第 ${article} 條`, url: lawUrl(l.pcode, article) };
}

export const MOHW_CHARITY_SYSTEM: GuideSource = { label: "衛生福利部公益勸募管理系統", url: "https://sasw.mohw.gov.tw/app39/" };
export const JUDGMENT_SEARCH: GuideSource = { label: "司法院裁判書系統", url: "https://judgment.judicial.gov.tw/FJUD/default.aspx" };
export const NTBNA_E_RECEIPT: GuideSource = {
  label: "財政部北區國稅局：綜合所得稅捐贈扣除額單據電子化",
  url: "https://www.ntbna.gov.tw/singlehtml/374fe8c4b18e48c691a6806ac02b9984?cntId=451ecf2257904fbb9f2b33d8194b74f3",
};

export const EINVOICE_PLATFORM: GuideSource = { label: "財政部電子發票整合服務平台（愛心碼查詢）", url: "https://www.einvoice.nat.gov.tw/" };

const PUBLISHED = "2026-12-07";
const CHECKED = "2026-12-07";

export const GUIDES: Guide[] = [
  {
    slug: "check-before-donating",
    title: "捐款前怎麼查一個基金會或協會",
    description: "捐款前的五個步驟：確認統一編號、看有沒有公益勸募許可、看財報與年報、查裁罰紀錄、看捐贈名單清冊。每一步都附法規出處與查詢方式。",
    eyebrow: "捐款指南",
    lead: "想捐給一個沒聽過的組織，可以照這五步查一遍。每一步都是公開資料，查完再決定要不要捐。",
    published: PUBLISHED,
    checked: "2026-12-27",
    toc: [
      ["identity", "1. 確認是哪一家"],
      ["permit", "2. 有沒有勸募許可"],
      ["finance", "3. 看財報與年報"],
      ["penalties", "4. 查裁罰紀錄"],
      ["donor-lists", "5. 看捐贈名單清冊"],
      ["faq", "常見問題"],
      ["sources", "法規出處"],
    ],
    faq: [
      {
        q: "查不到公益勸募許可，代表這個組織有問題嗎？",
        a: "不一定。向會員或所屬人員募款、接受外界主動捐贈的，依公益勸募條例第 6 條開收據、定期公開徵信、依指定用途使用，不另申請勸募許可。宗教團體為宗教活動募款、政治團體為政治活動募款，不適用這個條例（第 3 條）。",
      },
      {
        q: "財團法人每年要公開什麼？",
        a: "依財團法人法第 25 條，財團法人每年結束後五個月內，要把前一年度的工作報告與財務報表送主管機關備查，備查後一個月內公開；也要公開前一年度的接受捐贈名單清冊（只公開捐贈者姓名或名稱與金額，捐贈者事先書面反對的不公開）。",
      },
      {
        q: "非營利檔案的資料從哪裡來？",
        a: "來自衛生福利部、財政部、勞動部、環境部等機關的公開資料與組織官網，每天更新一次；資料與原始來源不一致時，以原始機關或組織的公告為準。",
      },
    ],
    sources: [
      lawSource("charity", 3),
      lawSource("charity", 5),
      lawSource("charity", 6),
      lawSource("charity", 7),
      lawSource("charity", 18),
      lawSource("charity", 24),
      lawSource("foundations", 25),
      lawSource("socialGroupFinance", 11),
      lawSource("sexualAssault", 15),
      MOHW_CHARITY_SYSTEM,
      JUDGMENT_SEARCH,
    ],
  },
  {
    slug: "fundraising-permit",
    title: "公益勸募許可字號是什麼、怎麼查",
    description: "公開向大眾募款要先取得主管機關許可。字號會寫在哪裡、怎麼查真假、活動期限多久、沒有字號或過期代表什麼，依公益勸募條例逐條說明。",
    eyebrow: "捐款指南",
    lead: "街頭、網路、電視上的募款，依法要先取得許可；勸募人員要出示許可文件，媒體宣傳可以只寫許可文號，收據上一定要寫。看到募款時，可以先找這個字號。",
    published: PUBLISHED,
    checked: CHECKED,
    toc: [
      ["what", "許可是什麼"],
      ["who", "誰可以發起勸募"],
      ["where", "字號寫在哪裡"],
      ["lookup", "怎麼查"],
      ["after", "募完之後要公開什麼"],
      ["no-permit", "沒有字號或過期"],
      ["faq", "常見問題"],
      ["sources", "法規出處"],
    ],
    faq: [
      {
        q: "公益勸募許可字號要去哪裡查？",
        a: "跨縣市的勸募由衛生福利部許可，可以在衛生福利部公益勸募管理系統查；只在一個直轄市或縣市辦的勸募由當地政府許可（公益勸募條例第 7 條），查不到時可以問該縣市的社會局處。非營利檔案的組織頁「募款與捐款人」分頁也會列出收錄到的勸募活動與許可文號。",
      },
      {
        q: "一次勸募許可可以募多久？",
        a: "依公益勸募條例第 12 條，勸募活動期間最長一年。",
      },
      {
        q: "沒有許可就募款會怎樣？",
        a: "依公益勸募條例第 22 條，未經許可或超過許可期間募得的財物，應返還捐贈人；經制止仍不遵從的，依第 24 條處新臺幣 4 萬元以上 20 萬元以下罰鍰，並公告名稱與違規事實。",
      },
    ],
    sources: [
      lawSource("charity", 3),
      lawSource("charity", 5),
      lawSource("charity", 6),
      lawSource("charity", 7),
      lawSource("charity", 12),
      lawSource("charity", 15),
      lawSource("charity", 16),
      lawSource("charity", 18),
      lawSource("charity", 20),
      lawSource("charity", 22),
      lawSource("charity", 24),
      lawSource("charityRules", 6),
      MOHW_CHARITY_SYSTEM,
    ],
  },
  {
    slug: "read-financial-reports",
    title: "怎麼看非營利組織的財務報表",
    description: "非營利組織的財報去哪裡找、收入來源怎麼看、支出與行政費比例怎麼解讀、有哪些限制。附財團法人法、社會團體財務處理辦法與公益勸募條例的出處。",
    eyebrow: "捐款指南",
    lead: "財報回答兩個問題：錢從哪裡來、花到哪裡去。看的時候比對同一個組織的不同年度，比只看一個比例可靠。",
    published: PUBLISHED,
    checked: CHECKED,
    toc: [
      ["where", "財報去哪裡找"],
      ["income", "收入從哪裡來"],
      ["spending", "錢花到哪裡去"],
      ["admin-ratio", "行政費比例的限制"],
      ["balance", "結餘與淨資產"],
      ["audit", "會計師查核"],
      ["faq", "常見問題"],
      ["sources", "法規出處"],
    ],
    faq: [
      {
        q: "非營利組織的行政費比例多少才合理？",
        a: "公益勸募條例與財團法人法都沒有對整個組織的行政費比例訂標準。公益勸募條例第 17 條只規定單次勸募活動的必要支出，可以從勸募所得支應的上限：所得 1,000 萬元以下為 15%，以上分段遞減。行政費比例會受組織規模、服務型態與會計分類方式影響，建議和同一組織的往年比較，並搭配年報看實際做了什麼。",
      },
      {
        q: "財團法人的財報要經會計師查核嗎？",
        a: "依財團法人法第 24 條，財產總額或年度收入總額達主管機關訂的一定金額以上，財務報表要經會計師查核簽證；未達門檻的不一定有會計師查核。",
      },
    ],
    sources: [
      lawSource("foundations", 24),
      lawSource("foundations", 25),
      lawSource("socialGroupFinance", 11),
      lawSource("socialGroupFinance", 12),
      lawSource("socialGroupFinance", 20),
      lawSource("charity", 17),
      lawSource("charity", 18),
      lawSource("charity", 19),
      lawSource("charity", 20),
      lawSource("charity", 22),
      lawSource("charityRules", 11),
    ],
  },
  {
    slug: "donation-tax-deduction",
    title: "捐款收據與報稅抵稅：列舉扣除上限與要準備什麼",
    description: "個人捐款報綜合所得稅可以列舉扣除，上限是綜合所得總額的 20%，捐給政府不受限制。哪些對象可以扣、收據要注意什麼、政治獻金另外算，附所得稅法條文出處。",
    eyebrow: "捐款指南",
    lead: "捐款可以在報綜合所得稅時列舉扣除，但有上限、有對象限制，也要有收據或捐贈資料。以下整理法條怎麼寫，實際認定以國稅局為準。",
    published: PUBLISHED,
    checked: CHECKED,
    toc: [
      ["limit", "可以扣多少"],
      ["who", "捐給誰才能扣"],
      ["choose", "列舉還是標準扣除"],
      ["receipt", "收據與捐贈資料"],
      ["political", "政治獻金另外算"],
      ["business", "公司捐款"],
      ["faq", "常見問題"],
      ["sources", "法規出處"],
    ],
    faq: [
      {
        q: "個人捐款抵稅的上限是多少？",
        a: "依所得稅法第 17 條，納稅義務人、配偶及受扶養親屬對教育、文化、公益、慈善機構或團體的捐贈，列舉扣除總額以綜合所得總額的 20% 為限；有關國防、勞軍的捐贈及對政府的捐獻，不受金額限制。實際認定以國稅局為準。",
      },
      {
        q: "報稅時一定要附捐款收據正本嗎？",
        a: "看受贈單位有沒有參加捐贈扣除額單據電子化（財政部北區國稅局說明）。有參加的機關團體會把個人現金捐贈資料上傳給國稅局，報稅時可以查詢下載、自動帶入，免附收據正本；這是受贈單位自願參加的，報稅時查不到的捐款，收據請自己保存。",
      },
      {
        q: "捐給政黨或候選人也是 20% 嗎？",
        a: "政治獻金另依政治獻金法第 19 條計算：每一申報戶可扣除的總額不超過當年度綜合所得總額的 20%，而且不超過新臺幣 20 萬元，不適用所得稅法第 17 條的公益捐贈扣除。沒有受贈收據、捐給最後沒有登記為候選人的擬參選人，或捐給推薦候選人得票率都未達 1% 的政黨，不能扣除（同條第 3 項）。",
      },
    ],
    sources: [
      lawSource("incomeTax", 11),
      lawSource("incomeTax", 17),
      lawSource("incomeTax", 36),
      lawSource("politicalDonations", 19),
      lawSource("charity", 16),
      NTBNA_E_RECEIPT,
    ],
  },
  {
    slug: "foundation-vs-association",
    title: "財團法人、社團法人、人民團體差在哪",
    description: "基金會、協會、學會在法律上是哪一種組織？財團法人與社團法人、人民團體的成立方式、誰做決定、依法要公開哪些資料，附民法、財團法人法、人民團體法出處。",
    eyebrow: "捐款指南",
    lead: "組織名稱前面的「財團法人」「社團法人」不只是稱呼：成立方式、由誰做決定、依法要公開的資料都不同，捐款前查得到的東西也不同。",
    published: PUBLISHED,
    checked: CHECKED,
    toc: [
      ["foundation", "財團法人"],
      ["association", "社團法人與人民團體"],
      ["compare", "一張表比較"],
      ["what-to-check", "捐款前能查什麼"],
      ["faq", "常見問題"],
      ["sources", "法規出處"],
    ],
    faq: [
      {
        q: "財團法人和社團法人最大的差別是什麼？",
        a: "財團法人是捐助人捐出一定財產成立，依捐助章程運作（民法第 60、62 條、財團法人法第 2 條），民間捐助的要設董事會（財團法人法第 39 條）；社團法人由社員組成、設立時要訂章程，最高機關是總會（民法第 47、50 條）。",
      },
      {
        q: "協會一定是社團法人嗎？",
        a: "不一定。依人民團體法第 11 條，人民團體經主管機關核准立案後，「得」向法院辦理法人登記，所以有立案但沒有辦法人登記的協會也存在。公益勸募條例第 5 條能發起勸募的是公益性社團法人與財團法人等，沒有法人資格的團體不在其中。",
      },
    ],
    sources: [
      lawSource("civilCode", 46),
      lawSource("civilCode", 47),
      lawSource("civilCode", 50),
      lawSource("civilCode", 59),
      lawSource("civilCode", 60),
      lawSource("civilCode", 62),
      lawSource("foundations", 2),
      lawSource("foundations", 25),
      lawSource("foundations", 39),
      lawSource("civilAssociations", 4),
      lawSource("civilAssociations", 11),
      lawSource("civilAssociations", 18),
      lawSource("civilAssociations", 34),
      lawSource("socialGroupFinance", 11),
      lawSource("socialGroupFinance", 20),
      lawSource("charity", 5),
      lawSource("charity", 6),
    ],
  },
  {
    slug: "popular-charities",
    title: `捐款機構推薦：網路常推薦的 ${POPULAR_COUNT} 家，公開資料一次比`,
    description:
      "家扶、創世、世界展望會、伊甸、勵馨、綠色和平……網路上常被推薦的捐款機構，依兒少、老人與身障、婦女、醫療、環境、動物、教育分類，每家附揭露層級、捐款用途、經費去向與有沒有重大行政裁罰。",
    eyebrow: "捐款指南",
    lead: "網路上的捐款推薦文章多半只列名字和官網。這裡把常被推薦的機構分類整理，每家附上公開資料，比較完再決定捐給誰。",
    published: "2026-12-08",
    checked: "2026-12-27",
    toc: [
      ["how", "這份名單怎麼來"],
      ...POPULAR_GROUPS.map((g) => [g.id, g.title] as const),
      ["read-card", "資料卡怎麼看"],
      ["faq", "常見問題"],
      ["sources", "出處"],
    ],
    faq: [
      {
        q: "這份名單是本站推薦的嗎？",
        a: "不是。名單彙整自網路上常見的捐款推薦文章，本站沒有收費、也沒有替任何機構背書，只在每家旁邊附上公開資料。卡片依揭露層級高到低排，層級只代表資料公開得齊不齊，不代表做得好不好。",
      },
      {
        q: "小額捐款可以怎麼捐？",
        a: "多數機構官網都有信用卡、轉帳、郵政劃撥等捐款方式，可以單次也可以定期定額。不方便捐錢的話，結帳時把電子發票捐給機構的愛心碼也是一種方式，愛心碼可以在財政部電子發票整合服務平台查詢。",
      },
      {
        q: "捐給這些機構可以抵稅嗎？",
        a: "個人捐給教育、文化、公益、慈善機構或團體，報綜合所得稅時可以列舉扣除，上限是綜合所得總額的 20%（所得稅法第 17 條），要保留收據或確認受贈單位已上傳捐贈資料。實際認定以國稅局為準。",
      },
      {
        q: "我想捐的機構不在名單上，怎麼查？",
        a: "用機構名稱或統一編號在本站搜尋，組織頁有一樣的資料：勸募活動、財報、裁罰紀錄、捐贈名單清冊。名單只是起點，查一家組織的完整步驟見〈捐款前怎麼查一個基金會或協會〉。",
      },
    ],
    sources: [
      { label: "104 職場力：公益捐款平台與捐款單位整理（名單參考）", url: "https://blog.104.com.tw/charity-donations-taiwan/" },
      { label: "羅慧夫顱顏基金會：捐款機構推薦（名單參考）", url: "https://www.nncf.org/news/index/1/best-charities-to-donate" },
      { label: "台灣一起夢想公益協會：捐款指南（名單參考）", url: "https://510.org.tw/agencies/faq" },
      lawSource("incomeTax", 17),
      EINVOICE_PLATFORM,
    ],
    sourcesTitle: "出處",
  },
  {
    slug: "donate-by-cause",
    title: "各議題捐款推薦：社福、教育、醫療、環境、動物保護怎麼挑",
    description:
      "依你關心的議題找捐款對象：每個領域列出資料公開最齊、沒有重大行政裁罰、近 5 年有公開募款的三個組織，附理念、捐款用途與經費去向，資料每天跟著更新。",
    eyebrow: "捐款指南",
    lead: "不知道要捐給誰，可以先從關心的議題開始。每個領域先列三個資料公開最齊的組織，挑法寫在最前面。",
    published: "2026-12-08",
    checked: "2026-12-27",
    toc: [
      ["how", "怎麼挑的"],
      ...CAUSE_FIELDS.map(([code, label]) => [`field-${code}`, label] as const),
      ["read-card", "資料卡怎麼看"],
      ["faq", "常見問題"],
      ["sources", "出處"],
    ],
    faq: [
      {
        q: "推薦的組織是怎麼挑的？",
        a: "跟本站首頁「幫我挑」同一套：先排除有重大裁罰紀錄的，再只看近 5 年有公益勸募或正在募款的，依揭露層級、有沒有進行中的募款、近 5 年公開募款金額排序，名稱看得出跟這個領域相關的優先。資料每天更新，推薦也會跟著變。",
      },
      {
        q: "為什麼我知道的大型機構不在這裡？",
        a: "每個領域只列三家，而且只看本站收得到的公開資料。沒有辦公益勸募、或財報沒有公開在本站找得到的地方，層級就比較低，不一定代表做得不好。常被推薦的大型機構整理在〈捐款機構推薦〉。",
      },
      {
        q: "捐給這些組織可以抵稅嗎？",
        a: "個人捐給教育、文化、公益、慈善機構或團體，報綜合所得稅時可以列舉扣除，上限是綜合所得總額的 20%（所得稅法第 17 條）。實際認定以國稅局為準。",
      },
    ],
    sources: [lawSource("incomeTax", 17), MOHW_CHARITY_SYSTEM],
    sourcesTitle: "出處",
  },
];

export const GUIDES_TITLE = "捐款指南";
export const GUIDES_DESCRIPTION = "捐款前怎麼查一個組織：勸募許可字號、財務報表、捐款抵稅、財團法人與社團法人的差別。每篇附法規出處，教你自己查、自己判斷。";

export function guidePath(slug: string): string {
  return `/guides/${slug}`;
}

export function getGuide(slug: string): Guide | undefined {
  return GUIDES.find((g) => g.slug === slug);
}

/** 2026-12-07 → 2026 年 12 月 7 日 */
export function formatGuideDate(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return `${y} 年 ${m} 月 ${d} 日`;
}
