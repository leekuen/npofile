/** 政府補助收錄了哪些機關（LK-19／24／30）：組織頁空狀態與頁尾共用同一份，加部會只改這裡（後端來源見 crawler grants.py） */
export const GRANT_AGENCIES =
  "衛生福利部、勞動部（勞動力發展署、就業安定基金）、教育部國民及學前教育署、新住民發展基金、海洋委員會";

/** 資料來源清單（LK-148；LK-175 起 /about 與 /data 的 Dataset 結構化資料共用） */
export type DataSource = {
  name: string;
  url: string;
  what: string;
  /** 本站的裁罰紀錄從這裡來（LK-183：組織頁「本站查的 N 個裁罰來源」的 N 就是這幾個） */
  penalty?: true;
};

export const DATA_SOURCES: DataSource[] = [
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
    penalty: true,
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
    penalty: true,
    url: "https://data.gov.tw/dataset/121435",
    what: "勞動局依勞基法公布的處分（處分日期、文號、違反條款、罰鍰），只收非營利組織的，標示為「勞動法令」；負責人姓名不收",
  },
  {
    name: "勞動部違反勞動法令事業單位（雇主）查詢系統",
    penalty: true,
    url: "https://announcement.mol.gov.tw/",
    what: "全國各縣市勞動局、勞保局、職安署依勞基法、職安法、就服法、勞退條例等公布的處分，只收非營利組織的，標示為「勞動法令」；負責人姓名不收",
  },
  {
    name: "環境部列管事業污染源裁處資料",
    penalty: true,
    url: "https://data.gov.tw/dataset/34101",
    what: "各縣市環保局與環境部對列管事業的裁處（處分日期、裁處書字號、違反法條、罰鍰、違規事實），用統一編號對到站上的組織，標示為「環境保護」；違規人名稱與地址不收",
  },
  {
    name: "行政院公共工程委員會拒絕往來廠商公告",
    penalty: true,
    url: "https://data.gov.tw/dataset/5988",
    what: "機關依政府採購法第 101 條公告停權的廠商（停權期間、公告機關、違反款次、案名），用統一編號對到站上的組織，標示為「政府採購停權」；負責人、身分證、聯絡人與地址不收",
  },
  {
    name: "衛生福利部社福人員勞動申訴及溝通平臺 違規停止補助名單",
    penalty: true,
    url: "https://socialcom.mohw.gov.tw/swalPublic/front/taIndex",
    what: "受衛福部補助的單位薪資未全額給付或要員工回捐薪資，查到屬實後停止補助並公布名稱（公告單位、查獲屬實日、事由、停止補助期間），停補期間已過的也收，標示為「社福補助停止」",
  },
  {
    name: "衛生福利部社會及家庭署 兒少權益保障資訊網 兒少法裁罰專區",
    penalty: true,
    url: "https://crc.sfaa.gov.tw/ChildYoungLaw/Sanction",
    what: "各縣市政府依兒童及少年福利與權益保障法處分兒少福利機構（安置機構、育幼院、托嬰中心等）的紀錄（處分機關、裁罰日期、裁罰依據與違法條文、事實摘要），附設機構歸到母法人，標示為「兒少權益」；只收對象是機構的，負責人與行為人姓名不收，事實摘要裡的姓名以○○○代替",
  },
  {
    name: "衛生福利部長照機構裁處名冊",
    penalty: true,
    url: "https://1966.gov.tw/LTC/cp-6443-84735-207.html",
    what: "各縣市政府依長期照顧服務法處分長照機構的紀錄（處分機關、裁處日期、違反條文、事由、罰鍰），由衛福部彙整公布；附設機構歸到母法人，只收非營利組織的，標示為「長期照顧」；負責人姓名不收",
  },
  {
    name: "教育部全國教保資訊網 裁罰紀錄",
    penalty: true,
    url: "https://ap.ece.moe.edu.tw/webecems/punishSearch.aspx",
    what: "各縣市政府依幼兒教育及照顧法、教保服務人員條例處分幼兒園與教保服務中心的紀錄（處分機關、日期、文號、依據、事由、罰鍰），由教育部彙整公布；依處分當時的園名歸到園所或當時的承辦單位，標示為「教保服務」；只收罰機構的，負責人與行為人姓名不收",
  },
  {
    name: "挖貝 WaBay 群眾集資平台",
    url: "https://wabay.tw",
    what: "非營利組織提的集資專案（非政府資料，另外標示，不算進揭露層級與任何加總）",
  },
];

/** 裁罰來源（LK-183）：沒有裁罰時寫「本站查的 N 個行政裁罰來源」，N 與清單都從 DATA_SOURCES 數，加來源只改上面那份。
 * 後端 API 的一句話摘要（server/orgs/api_v1/summary.py 的 PENALTY_SOURCE_COUNT）要跟著改，共用案例檔會擋 */
export const PENALTY_SOURCES = DATA_SOURCES.filter((s) => s.penalty);
export const PENALTY_SOURCE_COUNT = PENALTY_SOURCES.length;
/** 「N 個行政裁罰來源」（LK-348：寫明是行政裁罰）：noPenaltyText 與總覽卡的連結文字共用，總覽卡靠它把整句切開放連結 */
export const PENALTY_SOURCE_PHRASE = `${PENALTY_SOURCE_COUNT} 個行政裁罰來源`;
/** 來源清單在資料說明頁的位置 */
export const PENALTY_SOURCES_HREF = "/about#sources";

/** 沒有直接顯示的裁罰時的說法（LK-183）：查不到不等於沒有，所以寫查了幾個來源、不寫成斷言。
 * hasData＝組織頁有任何紀錄（後端 has_data；有任何一筆裁罰也算）：
 * 沒資料的組織一筆裁罰都沒有，寫「都沒有找到紀錄」；有資料的可能有輕微或更早的一般，只說沒有近 5 年重大或一般 */
export function noPenaltyText(hasData: boolean): string {
  return hasData
    ? `本站查的 ${PENALTY_SOURCE_PHRASE}沒有近 5 年重大或一般紀錄`
    : `本站查的 ${PENALTY_SOURCE_PHRASE}都沒有找到紀錄`;
}
