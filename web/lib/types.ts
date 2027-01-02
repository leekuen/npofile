import type { PenaltyCategory, PenaltyLevel } from "./penalty-levels";

export type OrgStatus = "active" | "cancelled" | "revoked" | "closed";

/** 搜尋零結果的「你可能在找」一筆（LK-204，GET /api/orgs-suggest） */
export interface OrgSuggestion {
  ubn: string;
  name: string;
  city: string;
  org_type: string;
  status: OrgStatus;
  status_label: string;
}

export interface OrgSummary {
  ubn: string;
  name: string;
  org_type: string;
  city: string;
  status: OrgStatus;
  status_label: string;
  disclosure_level: number;
  /** 直接顯示的裁罰筆數（LK-57）：近 5 年的一般＋任何時期的重大；輕微不算 */
  penalty_count_5y: number;
  /** 其中重大的筆數（不限年份） */
  penalty_major_count: number;
  public_raised_5y: number;
  tags: CategoryTag[];
  /** 近 5 年內有總收入的最近一年（LK-17）；列表 API 才有，沒有財務數字是 null */
  latest_revenue?: { year: number; total_revenue: number } | null;
  /** 標誌縮圖網址（LK-68）；列表 API 才有，沒有標誌是 null */
  logo_url?: string | null;
  /** 靠別名找到的才有（LK-142）：結果卡名稱下方的「又稱：家扶」；列表 API 才有 */
  matched_aliases?: string[];
}

export interface Page<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
  /** 查資料庫：完全符合 0 筆、改列「你可能在找」裡最接近的幾筆時是 true（LK-252） */
  approximate?: boolean;
}

/** 開放資料下載（LK-175）：/api/open-data 回的目前這一版；還沒產生過是 { available: false } */
export interface OpenDataFile {
  name: string;
  bytes: number;
  sha256: string;
}
export interface OpenDataField {
  key: string;
  title: string;
  type: string;
  desc: string;
}
export interface OpenDataset {
  name: string;
  title: string;
  about: string;
  anchor: string;
  rows: number;
  csv: OpenDataFile;
  json: OpenDataFile;
  fields: OpenDataField[];
}
export type OpenData =
  | { available: false }
  | {
      available: true;
      data_date: string;
      generated_at: string;
      license: { name: string; url: string };
      gov_license: { name: string; url: string };
      zip: OpenDataFile & { alias: string };
      readme: OpenDataFile;
      datapackage: OpenDataFile;
      datasets: OpenDataset[];
    };

export interface Stats {
  organizations: number;
  /** 組織頁上有任一種紀錄（勸募、集資、補助、財報、年報、捐款、裁罰）的組織數（LK-46） */
  with_data: number;
  /** 鑽石級（揭露層級 4）組織數（LK-46） */
  diamond: number;
  with_fundraising: number;
  penalized_5y: number;
  since_roc_year: number;
  /** 清冊上個人在同一活動累計達這個金額才逐筆存進資料庫（元）；姓名一律不對外顯示（LK-281） */
  donor_individual_threshold: number;
}

export interface Filters {
  cities: string[];
  statuses: { value: OrgStatus; label: string }[];
}

export interface SourceLink {
  name: string;
  url: string;
}

export interface Annual {
  year: number;
  raised: number;
  target: number;
  achievement_rate: number | null;
  source_name: string;
  source_url: string;
}

export interface Project {
  id: number;
  /** 來源上的編號（衛福部活動編號）：首頁的卡片連到 `?tab=projects#p-<這個>`（LK-18） */
  external_id: string;
  name: string;
  category: string;
  start_date: string | null;
  end_date: string | null;
  target: number | null;
  raised: number | null;
  permit_no: string;
  /** 核准機關（LK-170）：空字串＝衛福部；地方核准的是社會局名稱 */
  authority: string;
  region: string;
  result_filed_on: string | null;
  closed_filed_on: string | null;
  /** 活動頁的備查狀態（LK-43）：期限是法定期限；done＝已備查（null＝沒讀過活動頁）；late＝活動頁標「逾期備查」 */
  result_due_on: string | null;
  result_done: boolean | null;
  result_late: boolean;
  closed_due_on: string | null;
  closed_done: boolean | null;
  closed_late: boolean;
  description: string;
  source_name: string;
  source_url: string;
  /** permit＝衛福部勸募活動；crowdfunding＝群眾集資（挖貝，LK-15） */
  channel: "permit" | "crowdfunding";
  monthly_raised: number | null;
  backers: number | null;
}

/** 監察院案件（LK-173）：監察院就機構發生的事件糾正主管機關、或調查報告寫到這間機構。不是裁罰，不算進裁罰筆數與分級。 */
export interface ControlYuanCase {
  id: number;
  /** 例：114社正0010 */
  case_no: string;
  case_type: "correction" | "investigation" | "impeachment";
  /** 糾正／調查／彈劾 */
  case_type_label: string;
  decided_on: string | null;
  /** 被糾正機關（糾正案才有；例：花蓮縣政府）；沒有是空字串 */
  respondent: string;
  event_category: "sexual" | "abuse" | "unreported" | "supervision" | "other";
  event_category_label: string;
  /** 案文裡的機構名稱（例：財團法人佛教私立禪光育幼院） */
  facility_name: string;
  /** summary＝案由寫到這間機構；body＝只在案文，前台標「調查報告提及」 */
  mention: "summary" | "body";
  pdf_url: string;
  page_url: string;
}

export interface Penalty {
  id: number;
  decided_on: string | null;
  authority: string;
  document_no: string;
  content: string;
  fine_text: string;
  reason: string;
  source_name: string;
  source_url: string;
  /** 類別（LK-36 起存在資料表）：labor 勞動法令、fundraising 公益勸募、environment 環境保護、procurement 政府採購停權、subsidy_stop 社福補助停止（LK-67）、child_welfare 兒少權益（LK-172）、long_term_care 長期照顧（LK-350）、preschool 教保服務（LK-349） */
  category: PenaltyCategory;
  /** 違反法條（例：廢棄物清理法第27條第11款）；沒有就是空字串 */
  law: string;
  /** 等級（LK-57）：major 重大、general 一般、minor 輕微 */
  level: PenaltyLevel;
  /** 重大紀錄的白話狀況（例：勸募許可被廢止）；判斷不出來或不是重大就是空字串 */
  level_note: string;
  /** 組織頁直接顯示（任何時期的重大＋近 5 年的一般）；false 收在「其他紀錄」 */
  shown: boolean;
}

export type DonorKind = "company" | "group" | "individual";

export interface DonationRow {
  id: number;
  donor_name: string;
  donor_id: number | null;
  donor_kind: DonorKind | null;
  purpose: string;
  amount: number;
  /** 金額讀不出確定數字時的原文（LK-49，例「新台幣20-30萬元」）；有值就顯示它、不算進加總 */
  amount_note: string;
  donated_on: string | null;
  /** 財團法人年度捐贈名單清冊（LK-48）只有年度（民國）、沒有日期；其他是 null */
  year: number | null;
  /** 組織每月公開徵信（LK-118）只有月份：donated_on 是該月最後一天，畫面只顯示年月 */
  month_only: boolean;
  source_name: string;
  source_url: string;
}

/** 揭露層級（LK-35）：四層依序達成，每一層的條件全部達到才算 */
export interface LevelCheck {
  key: string;
  label: string;
  met: boolean;
  /** 補充說明，例如「已備查 3／4」；沒有是空字串 */
  hint: string;
  /** LK-91：這一項為什麼重要（固定一句） */
  why: string;
  /** LK-91：資料出處；查不到是空字串 */
  source_name: string;
  source_url: string;
  /** LK-91：出處的民國年度；不分年度的（例如基本資料）是 null */
  year: number | null;
}

export interface LevelLayer {
  level: number;
  /** 銅、銀、金、鑽石 */
  medal: string;
  name: string;
  met: boolean;
  checks: LevelCheck[];
}

export interface DisclosureLevels {
  level: number;
  /** 資料不足、銅、銀、金、鑽石 */
  medal: string;
  name: string;
  max_level: number;
  active: boolean;
  layers: LevelLayer[];
  results_due: number;
  results_filed: number;
}

/** 一個會計年度的財務摘要（LK-17，參照 Candid Financials）；金額單位元，報告沒列的是 null */
export interface FinancialYear {
  year: number;
  total_revenue: number | null;
  contributions: number | null;
  government_grants: number | null;
  program_service_revenue: number | null;
  investment_income: number | null;
  other_revenue: number | null;
  total_expenses: number | null;
  program_expenses: number | null;
  admin_expenses: number | null;
  fundraising_expenses: number | null;
  surplus: number | null;
  total_assets: number | null;
  total_liabilities: number | null;
  net_assets: number | null;
  program_expense_ratio: number | null;
  audited: boolean | null;
  method: "ai" | "manual" | "official" | "text" | "ocr";
  document_url: string;
  document_title: string;
}

export interface OrgDocument {
  id: number;
  year: number;
  kind: "financial" | "annual" | "work";
  kind_label: string;
  title: string;
  url: string;
  found_on: string;
  /** 每月報告的系列（LK-287）：同一年同一系列在組織頁收合成一行；一般報告是空字串 */
  series: string;
  month: number | null;
}

/** 近 5 年公開募款（LK-20）：勸募申報＋群眾集資；勸募已申報的年度不再加當年集資 */
export interface PublicRaised {
  total: number;
  permit: number;
  crowdfunding: number;
  crowdfunding_counted: number;
}

/** 政府對民間團體的補(捐)助（LK-19）：金額是核定金額（含累積） */
/** 司法院法人登記公告（LK-31）：只有組織層級的欄位 */
export type CourtCaseType = "setup" | "change" | "dissolution" | "liquidator" | "liquidation_end";

export interface CourtRegistration {
  id: number;
  posted_on: string | null;
  registered_on: string | null;
  court: string;
  case_no: string;
  reg_no: string;
  category: "association" | "foundation" | "";
  category_label: string;
  case_type: CourtCaseType;
  case_label: string;
  property_total: number | null;
  change_items: string[];
  source_name: string;
  source_url: string;
}

export interface CourtDissolution {
  posted_on: string | null;
  registered_on: string | null;
  court: string;
  case_type: "dissolution" | "liquidation_end";
  case_label: string;
  source_url: string;
}

/** 兒少安置機構評鑑（LK-174）：主管機關公告的等第，只是參考資訊（不是裁罰、不影響揭露層級） */
export interface CareEvaluation {
  year: number;
  /** 評鑑名單上的機構名稱（附設機構跟組織名稱不同） */
  name: string;
  grade: "優" | "甲" | "乙" | "丙" | "丁";
  grade_label: string;
  /** 有沒有複評；來源沒寫是 null */
  recheck: boolean | null;
  recheck_passed: boolean | null;
  note: string;
  authority: string;
  source_name: string;
  source_url: string;
  file_url: string;
}

export interface Grant {
  id: number;
  year: number;
  quarter: number;
  agency: string;
  county: string;
  recipient: string;
  facility: string;
  purpose: string;
  approved_on: string | null;
  amount: number;
  source_name: string;
  source_url: string;
}

export interface DonationTrendRow {
  year: number;
  permit: number;
  crowdfunding: number;
  grants: number;
}

/** 主管機關名冊（LK-32）：名稱對到這個組織的那一列；個人姓名與聯絡方式不存 */
export interface RegistryEntry {
  authority: string;
  registry_name: string;
  permit_no: string;
  founded_on: string | null;
  registered_assets: number | null;
  status: string;
  service_targets: string;
  business_category: string;
  /** 寺廟名冊的教別（LK-191）；其他名冊是空字串 */
  religion: string;
  /** 寺廟名冊的登記別：正式登記／補辦登記（LK-191） */
  registration: string;
  /** 地方人民團體名冊的團體類別：社會服務及慈善團體、宗親會、社區發展協會…（LK-240）；其他名冊是空字串 */
  group_type: string;
  /** 資料集最近更新日 */
  data_date: string | null;
  source_name: string;
  source_url: string;
}

/** 組織標誌（LK-68）：官網首頁抓的縮圖（最長邊 256px）。權利屬於該組織，顯示時要標註並附申請移除 */
export interface OrgLogo {
  url: string;
  width: number;
  height: number;
  /** 在哪一頁找到（官網首頁）；管理員上傳的是空字串 */
  page_url: string;
  /** 管理員換過圖 */
  manual: boolean;
  /** 組織自己上傳的（LK-70），優先於官網抓的 */
  uploaded: boolean;
}

/** 組織自己上傳的圖（LK-70）：公開欄位只有圖、說明、攝影者 */
export interface OrgMediaItem {
  id: number;
  kind: "logo" | "photo";
  url: string;
  width: number;
  height: number;
  caption: string;
  photographer: string;
}

export interface OrgMediaListing {
  logo: OrgMediaItem | null;
  photos: OrgMediaItem[];
  max_photos: number;
  can_manage: boolean;
}

/** 組織理念（LK-54）：一句話介紹＋宗旨原文。優先順序：管理員改過 > 主管機關名冊 > 組織官網（核准後） */
export interface OrgMission {
  /** 40 字內，顯示在組織名稱下方與推薦卡 */
  summary: string;
  /** 2～3 行白話介紹（想達成什麼、做哪些事、幫助誰；LK-65），沒整理過是空陣列 */
  intro: string[];
  text: string;
  origin: "manual" | "registry" | "twnpos" | "website" | "five_ten";
  /** 原文出處的名稱：「教育部名冊」「台灣公益資訊中心會員頁」「組織官網」「本站整理」 */
  origin_label: string;
  source_name: string;
  source_url: string;
  summary_method: "claude" | "first_sentence" | "manual";
  /** 一句話是本站用 AI 整理的（不是管理員寫的）：旁邊標「由本站用 AI 整理」。只取第一句的不會送來（LK-97） */
  summarized_by_site: boolean;
  fetched_on: string | null;
}

/** 電子發票捐贈碼（LK-32）：用統編對到這個組織 */
export interface DonationCode {
  code: string;
  short_name: string;
  source_name: string;
  source_url: string;
}

/** 媒體報導：只有標題、媒體、日期、連結（依組織名稱自動比對） */
export interface NewsItem {
  title: string;
  media: string;
  published_at: string;
  url: string;
}

/** 政治人物（LK-227）：名冊上的立委、縣市長、議員；title 是前台稱呼（「立委」「臺北市議員」） */
export interface PoliticianRef {
  id: number;
  name: string;
  title: string;
  role: string;
  area: string;
  party: string;
}

/** 新聞提到的捐贈（LK-116、LK-227）共同欄位：AI 從新聞標題與前言整理，不併進捐款金額 */
interface NewsGiftBase {
  amount: number | null;
  amount_text: string;
  goods: string;
  gift_date: string | null;
  published_at: string;
  media: string;
  url: string;
  ai: true;
}

/** 組織頁：誰捐的。對到企業頁給 donor_id、對到組織給 donor_ubn、政治人物給 politician */
export interface OrgNewsGift extends NewsGiftBase {
  donor_name: string;
  donor_id: number | null;
  donor_ubn: string | null;
  politician: PoliticianRef | null;
}

/** 政治人物頁、企業頁：捐給誰 */
export interface RecipientNewsGift extends NewsGiftBase {
  recipient_name: string;
  recipient_ubn: string;
}

/** 政治獻金賸餘捐贈（LK-226）：監察院申報資料，經政府資料開放平臺下載；不併進捐款金額 */
interface FundGiftBase {
  amount: number;
  gift_date: string;
  election: string;
  source: string;
  dataset_url: string;
}

/** 政治人物頁：捐給誰。受贈方是站上組織才有 recipient_org_ubn */
export interface PoliticianFundGift extends FundGiftBase {
  recipient_name: string;
  recipient_ubn: string | null;
  recipient_org_ubn: string | null;
  report: string;
  purpose: string;
}

/** 組織頁：哪位政治人物捐的。title 是前台稱呼（「立委」「107年高雄市議員參選人」） */
export interface OrgFundGift extends FundGiftBase {
  declarant: string;
  politician_id: number | null;
  title: string;
  /** LK-230：對到名冊的人才有，沒有是空字串 */
  party?: string;
}

/** 年是民國年 */
export interface AgencyMonth {
  year: number;
  month: number;
}

/** 有讀到金額的月份相加；months＝幾個月有資料 */
export interface AgencyTotal {
  amount: number;
  months: number;
}

/** 一起夢想代募款的月報（LK-271）；金額讀不出來是 null，不是 0 */
export interface AgencyReports {
  source_name: string;
  recent: { reports: number; since: AgencyMonth; until: AgencyMonth; raised: AgencyTotal; topped_up: AgencyTotal; spent: AgencyTotal };
  months: (AgencyMonth & {
    raised: number | null;
    topped_up: number | null;
    spent: number | null;
    balance: number | null;
    total_balance: number | null;
    url: string;
  })[];
}

/** 政治人物列表（LK-229）：只有筆數、沒有金額 */
export interface PoliticianListRow extends PoliticianRef {
  news_count: number;
  fund_count: number;
  /** 政治獻金賸餘捐出的總金額（元）；沒有賸餘捐贈是 0（LK-253） */
  fund_total: number;
}

/** 跟著政治人物一起捐（LK-235）：政治人物捐過、本站有資料、營運中的組織；後端已依捐過的人數排好 */
export interface PoliticianOrg {
  ubn: string;
  name: string;
  city: string;
  disclosure_level: number;
  gift_count: number;
  politicians: PoliticianRef[];
}

export interface PoliticianDetail extends PoliticianRef {
  term: string;
  in_office: boolean;
  source_url: string;
  news_gifts: RecipientNewsGift[];
  fund_gifts: PoliticianFundGift[];
}

/** 組織官網上的社群帳號（LK-69）：沒有的平台是空字串 */
export interface OrgSocial {
  facebook: string;
  instagram: string;
  youtube: string;
  /** 有才嵌入 YouTube 最新影片（訪客按了才載入） */
  youtube_channel_id: string;
}

/** 官網「最新消息」的文章：只有標題、日期、一句摘要、原文連結，圖片一律不存 */
export interface OrgPost {
  title: string;
  url: string;
  published_on: string;
  summary: string;
}

/** 近期動態（LK-69）：近 12 個月、新到舊、最多 5 則 */
export interface OrgUpdates {
  social: OrgSocial | null;
  posts: OrgPost[];
  checked_on: string | null;
}

export interface OrgDetail extends Omit<OrgSummary, "public_raised_5y"> {
  public_raised: PublicRaised;
  representative: string;
  registered_address: string;
  contact_address: string;
  phone: string;
  website: string;
  /** LK-268：捐款頁，後台填；有填時「去官網捐款」連這裡，沒填是空字串（退回官網） */
  donate_url?: string;
  /** LK-238：Wikidata 項目編號（例 Q717899），沒有對照是空字串；只給 JSON-LD sameAs 用，畫面不顯示 */
  /** 常用簡稱（LK-302）：組織頁標題、問答、JSON-LD alternateName 用；舊名稱不列 */
  aliases: string[];
  wikidata_qid: string;
  purposes: string;
  source_links: SourceLink[];
  levels: DisclosureLevels;
  /** LK-146：官網無法自動讀取——"blocked"（擋自動讀取）、"unreachable"（連不上），讀得到或沒爬過是空字串 */
  site_unreadable?: "blocked" | "unreachable" | "";
  annual_records: Annual[];
  financials: FinancialYear[];
  spending: YearSpending[];
  documents: OrgDocument[];
  projects: Project[];
  penalties: Penalty[];
  /** 監察院案件（LK-173）：管理員核准上架的，新到舊；不算裁罰 */
  control_yuan_cases: ControlYuanCase[];
  /** 政府補助（LK-19），近 5 年，金額大的在前 */
  grants: Grant[];
  /** 近 5 年受捐款趨勢（LK-33）：每年勸募實募、群眾集資、政府補助（元），不相加；今年都是 0 時不列 */
  donation_trend: DonationTrendRow[];
  court_registrations: CourtRegistration[];
  court_dissolution: CourtDissolution | null;
  care_evaluations: CareEvaluation[];
  /** 主管機關名冊與發票捐贈碼（LK-32）：沒有資料是空陣列 */
  registries: RegistryEntry[];
  donation_codes: DonationCode[];
  donations: DonationRow[];
  corporate_donors: CorporateDonorRank[];
  /** 個人捐款只給人次與金額，不給姓名（LK-281）；沒有是 null */
  individual_donations: { count: number; amount: number } | null;
  /** 政府機關給的錢（LK-335）：不算捐款人、不在 corporate_donors 裡，只給筆數與合計；沒有是 null */
  agency_donations: { count: number; amount: number } | null;
  /** 名稱被清冊遮住的企業與團體（LK-332）：排行不列，只給筆數與合計；沒有是 null，舊後端沒有這欄 */
  masked_donations?: { count: number; amount: number } | null;
  donor_summary: DonorSummary | null;
  /** 官網公開的年度捐贈名單清冊（LK-48），近 5 年 */
  annual_donor_lists: AnnualDonorListLink[];
  since_roc_year: number;
  categories: OrgCategories;
  /** 沒有理念是 null */
  mission: OrgMission | null;
  /** 做了什麼（LK-59）：官網整理、管理員核准的服務計畫與成果數字；沒有是 null */
  impact: OrgImpact | null;
  /** 近期新聞（LK-55）：近 90 天、新到舊、最多 10 則 */
  news: NewsItem[];
  /** 新聞提到的捐贈（LK-116、LK-227）：新到舊最多 20 筆 */
  news_gifts?: OrgNewsGift[];
  /** 政治人物以政治獻金捐贈（LK-226）：新到舊最多 20 筆 */
  fund_gifts?: OrgFundGift[];
  /** 經一起夢想募得（LK-271）：近 5 年的月報，新到舊；沒有是 null。不算進公開募款 */
  agency_reports?: AgencyReports | null;
  /** 近期動態（LK-69）：官網上的社群帳號與文章標題；都沒有是 null */
  updates: OrgUpdates | null;
  /** 標誌（LK-68）；沒有、下架、不再抓取是 null */
  logo: OrgLogo | null;
  /** 組織自己上傳的活動照片（LK-70），新的在前 */
  photos: OrgMediaItem[];
  updated_at: string;
  /** 組織頁上有任一種紀錄（LK-46 口徑）；有的才產生專屬分享預覽圖（LK-95） */
  has_data: boolean;
  /** 給搜尋引擎收錄嗎（LK-305）：false 時組織頁 noindex、不放 canonical；舊後端沒有這欄當作收錄 */
  indexable?: boolean;
}

/** 成果數字（LK-59）：value_text 照官網原寫法；as_of 是西元 YYYY 或 YYYY-MM（空字串＝看不出來）；
 *  series 是同一指標兩個以上有時間的數值（舊到新），畫小折線用，不足兩個是空陣列 */
export interface ImpactMetric {
  label: string;
  value: number;
  value_text: string;
  unit: string;
  as_of: string;
  quote: string;
  source_url: string;
  series: { as_of: string; value: number; value_text: string }[];
}

export interface ImpactProgram {
  name: string;
  description: string;
  audience: string;
  region: string;
  source_url: string;
}

export interface OrgImpact {
  metrics: ImpactMetric[];
  programs: ImpactProgram[];
  fetched_on: string | null;
}

export interface Me {
  email: string;
  /** 還沒設定時是空字串（needs_display_name） */
  display_name: string;
  is_staff: boolean;
  /** 用 Google 帳號登入（LK-163）；舊 Email＋密碼帳號還沒綁時是 false，不能留言 */
  google: boolean;
  needs_display_name: boolean;
  /** 第一次登入時預填的 Google 名字（只在 needs_display_name 時有值） */
  suggested_name: string;
  /** 送過申請收錄（LK-223）：頁首才出現「我的申請」 */
  has_org_applications?: boolean;
}

/** 申請收錄的一筆（LK-223 進度頁）：只回本人的 */
export interface OrgApplicationRow {
  id: number;
  ubn: string;
  name: string;
  status: "pending" | "approved" | "rejected" | "withdrawn";
  status_label: string;
  created_at: string;
  updated_at: string;
  decided_at: string | null;
  /** 只在退回時有值 */
  reject_reason: string;
  applicant_email: string;
  email_verified: boolean;
  /** 待審核且信箱還沒驗證 */
  needs_verification: boolean;
  can_withdraw: boolean;
  can_edit: boolean;
  /** 只在已核准時有值 */
  org_url: string;
  manage_url: string;
}

/** GET /api/org-applications/<id>：本人的完整申請，給 /orgs/apply/new?edit=<id> 預填（LK-223） */
export interface OrgApplicationDetail extends OrgApplicationRow {
  org_type: string;
  authority: string;
  registration_no: string;
  founded_on: string | null;
  address: string;
  city: string;
  website: string;
  public_contact: string;
  intro: string;
  report_url: string;
  evidence_urls: string[];
  applicant_name: string;
  relation: string;
  relation_note: string;
}

export interface CommentRow {
  id: number;
  author_name: string;
  body: string;
  status: "pending" | "approved" | "rejected";
  status_label: string;
  reject_reason: string;
  created_at: string;
  is_mine: boolean;
}

export interface ApiErrorBody {
  error: { code: string; message: string; fields: Record<string, string[]> };
}

export interface CorporateDonorRank {
  donor_id: number;
  name: string;
  kind: "company" | "group";
  kind_label: string;
  ubn: string;
  total: number;
  count: number;
  /** 金額來自哪幾份清冊（衛福部勸募清冊、財團法人年度清冊…，LK-48） */
  sources: string[];
}

export interface AnnualDonorListLink {
  year: number;
  direction: "receive" | "pay";
  direction_label: string;
  title: string;
  url: string;
  /** 掃描檔：還沒讀出名單 */
  scanned: boolean;
  kept_rows: number;
}

export interface DonorSummary {
  lists: number;
  total_rows: number;
  total_amount: number;
  small_individual_count: number;
  small_individual_amount: number;
  anonymous_rows: number;
  anonymous_amount: number;
  threshold: number;
}

export interface DonorSummaryRow {
  id: number;
  name: string;
  kind: "company" | "group";
  kind_label: string;
  ubn: string;
  total: number;
  org_count: number;
  donation_count: number;
  /** 近 5 年有捐款的年度數（有日期、不晚於今天的才算；LK-38） */
  active_year_count: number;
  last_donated_on: string | null;
}

export interface DonorYear {
  /** 民國年 */
  year: number;
  total: number;
  org_count: number;
  count: number;
}

export interface DonorOverview {
  /** 同類（企業或團體）依近 5 年總額的名次，同額同名次；只捐政策性捐助的不排名（null，LK-144） */
  rank: number | null;
  rank_of: number;
  active_years: number[];
  first_donated_on: string | null;
  last_donated_on: string | null;
  max_donation: number;
  yearly: DonorYear[];
}

export interface DonorDisasters {
  total: number;
  count: number;
  /** 一個災害（清冊上的捐贈用途）一列，金額大的在前 */
  campaigns: { campaign: string; recipient: string; total: number; count: number; last_donated_on: string | null }[];
  sources: { name: string; url: string }[];
}

export interface DonorDetail extends DonorSummaryRow {
  registered_name: string;
  representative: string;
  capital: number | null;
  address: string;
  organizations: {
    ubn: string;
    name: string;
    total: number;
    count: number;
    /** 支持過的民國年度 */
    years: number[];
    /** 這個組織直接顯示的裁罰筆數（LK-57：近 5 年一般＋任何時期重大，跟組織頁頁首同口徑） */
    penalty_count: number;
    /** 其中重大的筆數（LK-284）：只有重大才用紅字 */
    penalty_major_count: number;
    /** 政策性捐助的受贈單位（信用保證基金等，LK-144）：排在一般捐款後面 */
    policy: boolean;
  }[];
  overview: DonorOverview;
  /** 政策性捐助（LK-144）：不算在 total、org_count、donation_count、overview、fields_breakdown 裡；沒有是 null */
  policy: { total: number; count: number; label: string } | null;
  /** 給搜尋引擎收錄嗎（LK-305）：近 5 年總額滿 5 萬才收錄；false 時捐款企業頁 noindex、不放 canonical */
  indexable?: boolean;
  /** 上市櫃公司自己申報的 ESG（LK-39）；非上市櫃或對不到是 null */
  esg: CompanyEsg | null;
  /** 災害捐款（LK-113）：捐進政府賑災專戶的錢，不算在 total、overview 裡；沒有是 null */
  disasters: DonorDisasters | null;
  fields_breakdown: { code: string; label: string; total: number }[];
  donations: {
    id: number;
    donated_on: string | null;
    year: number | null;
    /** 見 DonationRow.month_only（LK-118） */
    month_only: boolean;
    amount: number;
    /** 見 DonationRow.amount_note（LK-49） */
    amount_note: string;
    purpose: string;
    org_ubn: string;
    org_name: string;
    project_name: string;
    source_name: string;
    source_url: string;
    /** 捐給政策性捐助受贈單位的（LK-144） */
    policy: boolean;
  }[];
}

/** 合併掉的捐款人：舊網址回保留那筆的編號（LK-144） */
export interface DonorMoved {
  moved_to: number;
}

/** 公告的捐款都記在子公司名下的母公司（LK-357）：沒有捐款數字，只有說明與子公司連結 */
export interface DonorCredited {
  id: number;
  name: string;
  kind_label: string;
  ubn: string;
  subsidiaries: { id: number; name: string }[];
}

export interface CompanyEsg {
  market: "listed" | "otc";
  market_label: string;
  code: string;
  name: string;
  short_name: string;
  website: string;
  /** 民國年度 */
  report_year: number;
  published_on: string | null;
  scope1: number | null;
  scope1_verified: string;
  scope2: number | null;
  scope2_verified: string;
  scope3: number | null;
  scope3_verified: string;
  /** 百分比數字，例 6.59 */
  renewable_ratio: number | null;
  female_manager_ratio: number | null;
  /** 仟元／人 */
  salary_median: number | null;
  climate_governance: string;
  climate_strategy: string;
  climate_actions: string;
  transition_plan: string;
  climate_targets: string;
  source_name: string;
  source_url: string;
}

export type CategorySource = "official" | "inferred" | "admin";

export interface CategoryTag {
  code: string;
  label: string;
  source: CategorySource;
}

export interface OrgCategories {
  fields: (CategoryTag & { subs: CategoryTag[] })[];
  targets: CategoryTag[];
}

export interface TaxonomyNode {
  code: string;
  label: string;
  count: number;
}

export interface Taxonomy {
  fields: (TaxonomyNode & { subs: TaxonomyNode[] })[];
  targets: TaxonomyNode[];
}

export interface CategoryOverview {
  code: string;
  label: string;
  dimension: "field" | "target";
  parent: { code: string; label: string } | null;
  subs: { code: string; label: string }[];
  since_roc_year: number;
  org_count: number;
  raised_5y: number;
  penalized_5y: number;
  top_level: {
    ubn: string;
    name: string;
    city: string;
    disclosure_level: number;
  }[];
  top_raised: {
    ubn: string;
    name: string;
    city: string;
    disclosure_level: number;
    raised_5y: number;
  }[];
  top_donors: {
    donor_id: number;
    name: string;
    kind_label: string;
    total: number;
    org_count: number;
  }[];
  penalties: {
    id: number;
    decided_on: string | null;
    content: string;
    fine_text: string;
    level: PenaltyLevel;
    level_note: string;
    org_ubn: string;
    org_name: string;
  }[];
  /** 直接顯示的裁罰筆數（LK-57：近 5 年一般＋任何時期重大） */
  penalty_total: number;
}

/** 首頁探索區（LK-18） */
export interface DiscoverEnding {
  project_id: string;
  name: string;
  end_date: string;
  target: number;
  days_left: number;
  org_ubn: string;
  org_name: string;
  org_level: number;
}

export interface DiscoverPenalty {
  decided_on: string;
  /** 白話的違規類型（重大的是狀況說明）；歸不進去是空字串 */
  kind: string;
  fine_text: string;
  /** 首頁只列重大與一般（LK-57） */
  level: PenaltyLevel;
  org_ubn: string;
  org_name: string;
}

export interface DiscoverGift {
  donated_on: string;
  amount: number;
  donor_id: number;
  donor_name: string;
  org_ubn: string;
  org_name: string;
}

export interface Discover {
  ending: DiscoverEnding[];
  penalties: DiscoverPenalty[];
  gifts: DiscoverGift[];
}

/** 首頁領域區（LK-18） */
/** 推薦卡一張（引導模式與領域區共用，LK-51／LK-52） */
export interface FieldPickOrg {
  ubn: string;
  name: string;
  city: string;
  level: number;
  raised_5y: number;
  /** Logo 縮圖網址（LK-68）；沒有用字母章（LK-72） */
  logo_url?: string | null;
  /** 跟這個領域相關的進行中募款 */
  campaign: { project_id: string; name: string; end_date: string; target: number } | null;
  /** 沒有進行中募款時：最近一次公益勸募活動 */
  latest_project: { project_id: string; name: string; year: number | null } | null;
  /** 組織理念（LK-54）：一句話介紹；null 是沒有理念（寫「尚無資料」） */
  mission?: PickMission | null;
  /** 經費（LK-53）：最近一年「每 100 元花在哪」一行；null 時卡片退回近 5 年實募 */
  spending: string | null;
  /** 近期新聞（LK-55）：最近一則（近 90 天）；null 是沒有（寫「尚無資料」） */
  news: NewsItem | null;
  /** 有沒有重大裁罰（LK-259）：只有指定名單的卡片（/api/orgs-cards）才有；首頁、領域頁的卡片本來就不列有重大裁罰的 */
  major_penalty?: boolean;
}

/** 指定名單的推薦卡（LK-259 捐款指南） */
export interface ListCards {
  penalty_sources: string[];
  orgs: FieldPickOrg[];
}

export interface PickMission {
  summary: string;
  /** 本站用 AI 整理的（不是管理員寫的）：旁邊標「由本站用 AI 整理」 */
  summarized_by_site: boolean;
}

export interface FieldPicks {
  code: string;
  label: string;
  /** 「裁罰紀錄」那一行寫的查過的來源（機關） */
  penalty_sources: string[];
  orgs: FieldPickOrg[];
}

/** 經費怎麼花（LK-53）：一年一筆，財報優先、沒有才用勸募活動；口徑見 server/orgs/spending.py */
export type SpendingPart = {
  /** purpose：服務／行政／募款；nature（LK-215）：人事／辦公行政／活動與業務 */
  key: "service" | "admin" | "fundraising" | "personnel" | "office" | "activity" | "other";
  label: string;
  hint: string;
  amount: number;
  per100: number;
};

export type YearSpending = {
  year: number;
  source: "financial" | "fundraising";
  source_label: string;
  /** purpose＝按用途（服務／行政／募款）；nature＝報告只按科目性質分，照報告科目畫（LK-215） */
  basis: "purpose" | "nature";
  total: number;
  parts: SpendingPart[];
  unlisted: string[];
  method: string;
  machine_read: boolean;
  document_url: string;
  document_title: string;
  project_count: number;
  line: string;
};

/** 引導模式「再推薦三個」（LK-80）：一個領域第 round 輪（0 起算）的推薦，共 rounds 輪、total 個符合 */
export interface GuidePool extends FieldPicks {
  round: number;
  rounds: number;
  total: number;
}

/** 首頁引導模式（LK-51）：每個公益大類最多三張推薦卡；0 張的大類另列 */
export interface Guide {
  penalty_sources: string[];
  /** subs：領域方塊上那一行，taxonomy 前 4 個小類（LK-78） */
  fields: {
    code: string;
    label: string;
    count: number;
    subs: string[];
    orgs: FieldPickOrg[];
    /** 領域方塊上的小頭像（LK-131）：有 Logo 的先放、不夠再用推薦卡補；舊快取沒有這欄就用 orgs */
    thumbs?: Pick<FieldPickOrg, "ubn" | "name" | "logo_url">[];
    /** 領域頁「看得出主題的組織裡最多是…；常服務…」（LK-141）：小類、服務對象依組織數多到少前 3；舊快取沒有這兩欄 */
    topics?: { label: string; count: number }[];
    targets?: { label: string; count: number }[];
  }[];
  empty: { code: string; label: string }[];
  /** 「我在意的事」可以勾的項目（LK-56），網址參數 care 用 key，逗號分隔 */
  cares: { key: string; label: string }[];
  /** 這次有勾的（後端整理過：認得的、固定順序） */
  picked: string[];
}

/** 分享圖用的組織摘要（LK-95 預覽圖＋AGY-01 推薦小卡共用，/api/orgs/<統編>/share）：數字口徑同組織頁與列表 */
export interface OrgShareCard {
  ubn: string;
  name: string;
  status: OrgStatus;
  has_data: boolean;
  disclosure_level: number;
  public_raised_5y: number;
  penalty_count_5y: number;
  /** 其中重大的筆數（LK-143） */
  penalty_major_count: number;
  /** 直接顯示的裁罰有哪幾類，筆數多的在前（LK-143） */
  penalty_categories: PenaltyCategory[];
  /** 已公開的一句話介紹（AGY-01，遵守 LK-97）；沒有是空字串 */
  mission_summary: string;
  /** 標誌縮圖網址（LK-68）；沒有是 null */
  logo_url: string | null;
  /** 第一個大類領域代號（AGY-01，無標誌時字母章底色用）；沒分類是 null */
  primary_field: string | null;
}

/** 同樣做 XX 的組織（LK-205）：/api/orgs/<統編>/similar；組織沒分類或同領域沒別家時 similar 是 null */
export interface SimilarOrgs {
  /** 領域代號（大類 welfare 或小類 welfare.family） */
  code: string;
  label: string;
  /** 跟搜尋結果同一種卡片，最多 4 家，不含自己 */
  orgs: OrgSummary[];
}

/** 同議題組織的資助者（LK-120）：/api/orgs/<統編>/peer-funders；資料不足時 peer_funders 是 null */
export type PeerFunder = {
  key: string;
  name: string;
  type: "company" | "state_owned" | "foundation" | "group" | "government";
  type_label: string;
  donor_id: number | null;
  org_count: number;
  record_count: number;
  recent: boolean;
  median_amount: number | null;
  funded_self: boolean;
};

export type PeerFunders = {
  field: { code: string; label: string; level: 1 | 2; parent_label: string | null };
  peer_org_count: number;
  since_roc_year: number;
  recent_since_roc_year: number;
  groups: { key: "private" | "government"; label: string; funders: PeerFunder[] }[];
  /** 看的人是誰（LK-387）：沒認領每組前 3 名；已認領看企業與基金會前 10 名、政府補助全部；本站管理員全部 */
  tier: "public" | "claimed" | "full";
  /** 各組還有幾家沒列出來；本站管理員是 null */
  locked: { private: number; government: number } | null;
};

/** 付費名單介紹頁的範例（LK-354） */
export type FunderLists = {
  lists: { key: string; label: string; total: number; recent: number }[];
  sample: {
    label: string;
    funders: (Pick<PeerFunder, "name" | "type_label" | "org_count" | "recent" | "median_amount"> & { donor_id: number })[];
  } | null;
};

export type PeerFunderRecords = {
  key: string;
  name: string;
  orgs: {
    ubn: string;
    name: string;
    total: number;
    records: {
      year: number | null;
      amount: number;
      amount_note: string;
      purpose: string;
      source_name: string;
      source_url: string;
    }[];
  }[];
};

/** 主題落地頁清單（LK-165）：內容夠厚的領域×縣市、有排行的年度 */
export interface TopicItem {
  field: string;
  field_label: string;
  city: string;
  /** 活動可查（第 2 層）以上的組織數 */
  org_count: number;
}

export interface Topics {
  topics: TopicItem[];
  ranking_years: { year: number; org_count: number }[];
  since_roc_year: number;
}

/** 年度公益勸募實募排行（LK-165） */
export interface YearRanking {
  year: number;
  org_count: number;
  total: number;
  years: number[];
  top: { ubn: string; name: string; city: string; disclosure_level: number; raised: number }[];
}

/** 組織認領（LK-193）：只有申請人本人拿得到自己的那筆 */
export type OrgClaimStatus = "pending_code" | "pending_review" | "approved" | "rejected" | "revoked";

export interface OrgClaimState {
  /** 組織官網的網域；沒有官網或在共用平台上是空字串（只能走管理員核准） */
  domain: string;
  /** 站上有設寄信（沒有就一律管理員核准） */
  mail_enabled: boolean;
  /** 這個組織頁暫停認領（LK-319）：不能送出申請，也不能輸入驗證碼 */
  paused: boolean;
  claim: {
    name: string;
    email: string;
    method: "domain" | "manual";
    status: OrgClaimStatus;
    status_label: string;
    reason: string;
    created_at: string;
    /** 還要幾秒才能重寄驗證碼 */
    resend_wait: number;
  } | null;
}
