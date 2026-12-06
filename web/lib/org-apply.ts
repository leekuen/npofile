// LK-220：申請收錄須知的內容（純資料，給 node --test 測）。
// 「不收錄」的類別跟 server/crawling/out_of_scope.py（LK-64）的 category() 同一套：那邊加減類別，這裡跟著改（測試會擋）。
// 「要準備什麼」跟 LK-221 申請表（community.models.OrgApplication）欄位一一對應：表單加減欄位，這裡跟著改。

/** 申請表網址（LK-221）；設成 null 時須知頁不放按鈕 */
export const APPLY_FORM_HREF: string | null = "/orgs/apply/new";

export interface NotIncluded {
  /** 類別名稱（前四項以外的要跟 out_of_scope.py 的類別對得上） */
  label: string;
  why: string;
}

export const NOT_INCLUDED: readonly NotIncluded[] = [
  { label: "公司行號", why: "以營利為目的，不是非營利組織。" },
  { label: "公立學校", why: "經費來自政府預算，財務由政府公開。" },
  { label: "政府機關與專戶", why: "屬於政府本身，預算與捐款由機關自行公開。" },
  { label: "農會、漁會與合作社", why: "為會員經濟利益而設，不是公益團體。" },
  { label: "社區發展協會", why: "多數沒有自己的統一編號，對不到政府資料。" },
  { label: "參選人", why: "收的是政治獻金，由監察院公開，不是公益捐款。" },
  { label: "未立案、沒有統一編號的團體", why: "沒辦法跟政府資料核對身分。" },
];

export interface PrepareItem {
  label: string;
  optional?: boolean;
}

export interface PrepareGroup {
  key: string;
  title: string;
  note?: string;
  items: readonly PrepareItem[];
}

export const PREPARE: readonly PrepareGroup[] = [
  {
    key: "org",
    title: "組織基本資料",
    items: [
      { label: "統一編號（8 碼）" },
      { label: "正式全名" },
      { label: "團體類型：財團法人、社團法人、人民團體、宗教團體或其他" },
      { label: "主管機關" },
      { label: "立案（登記）字號" },
      { label: "成立日期", optional: true },
      { label: "登記地址" },
      { label: "所在縣市" },
      { label: "官網", optional: true },
      { label: "公開聯絡電話或信箱", optional: true },
    ],
  },
  {
    key: "evidence",
    title: "佐證網址",
    note: "下面任一種都可以，至少附一個、最多三個；打開要看得到組織全名或統一編號。",
    items: [
      { label: "法院的法人登記公告" },
      { label: "主管機關的團體名冊或立案公告" },
      { label: "組織官網的「關於我們」頁" },
    ],
  },
  {
    key: "applicant",
    title: "申請人",
    note: "申請要先用 Google 帳號登入；你的姓名和信箱只有你和本站管理員看得到。",
    items: [
      { label: "姓名" },
      { label: "單位信箱" },
      { label: "跟組織的關係：承辦人、理監事／董事或其他" },
    ],
  },
  {
    key: "more",
    title: "其他",
    items: [
      { label: "組織介紹，200 字內", optional: true },
      { label: "最近一年的財務報告或年報網址", optional: true },
    ],
  },
];
