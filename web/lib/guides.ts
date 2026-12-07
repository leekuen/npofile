// LK-251：捐款指南文章（教人怎麼查、怎麼判斷；不推薦捐哪一家、不給稅務個案建議）。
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
};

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
} as const;

export type LawKey = keyof typeof LAWS;

export function lawSource(law: LawKey, article: number): GuideSource {
  const l = LAWS[law];
  return { label: `${l.name}第 ${article} 條`, url: lawUrl(l.pcode, article) };
}

export const MOHW_CHARITY_SYSTEM: GuideSource = { label: "衛生福利部公益勸募管理系統", url: "https://sasw.mohw.gov.tw/app39/" };
export const NTBNA_E_RECEIPT: GuideSource = {
  label: "財政部北區國稅局：綜合所得稅捐贈扣除額單據電子化",
  url: "https://www.ntbna.gov.tw/singlehtml/374fe8c4b18e48c691a6806ac02b9984?cntId=451ecf2257904fbb9f2b33d8194b74f3",
};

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
    checked: CHECKED,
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
      MOHW_CHARITY_SYSTEM,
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
