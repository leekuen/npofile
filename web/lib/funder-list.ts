/** 企業捐款名單販售（LK-354）：一個領域一份。開賣只要把 Portaly 商品頁網址填進 FUNDER_LIST_BUY_URL；
 * 空白、或不是 https://portaly.cc/ 開頭，介紹頁就顯示「尚未開放購買」。
 * 價格與退款規則要跟 Portaly 商品頁上的一樣，改的時候兩邊一起改：2027-02-01 網站會自動換成 1,599 元，Portaly 要人工改。 */
export const FUNDER_LIST_BUY_URL: string = "https://portaly.cc/npofile/product/4idkxYPVnLyKCb4bBOLp";
/** 新年優惠與之後的價格（LK-383）。1,599 元沒有賣過，不能寫成「原價」或劃掉的舊價（可能是不實的折扣），
 * 只能寫「2/1 起 1,599 元」；日期到了就要真的調價 */
const LATER_PRICE = 1599;
const PROMO_PRICE = 990;
/** 優惠最後一天（台灣日期） */
const PROMO_LAST_DAY = "2027-01-31";

/** 今天（台灣日期 YYYY-MM-DD）賣多少；laterPrice 有值代表優惠中，是 2/1 起的價格 */
export function funderListOffer(today: string): { price: number; laterPrice: number | null } {
  return today <= PROMO_LAST_DAY ? { price: PROMO_PRICE, laterPrice: LATER_PRICE } : { price: LATER_PRICE, laterPrice: null };
}
export const FUNDER_LIST_OPEN = FUNDER_LIST_BUY_URL.startsWith("https://portaly.cc/");

export const FUNDER_LIST_NAME = "企業捐款名單";
/** 年版（LK-385）：一年一版，出新版時連同下面兩個日期、付費檔案與 Portaly 商品頁一起改 */
export const FUNDER_LIST_EDITION = "2026 年版";
/** 捐款紀錄整理到哪一天、聯絡窗口哪一天查證：跟付費檔案第一頁與「查證日期」欄一樣 */
export const FUNDER_LIST_DATA_TO = "2026 年 12 月 25 日";
export const FUNDER_LIST_CHECKED_ON = "2027 年 1 月 1 日";
/** 買到的是這一版：付款前就要看得到，介紹頁與服務條款共用 */
export const FUNDER_LIST_EDITION_NOTE = "購買的是付款當時販售的年版，不含之後的更新；之後如果推出新的年版，會另外販售。";
/** 付款後幾個工作天內寄出 */
export const FUNDER_LIST_DELIVERY_DAYS = 3;

/** 不適用 7 日解除權的告知：寄出後不退款的前提，付款前要單獨、明顯地寫，不能只放常見問題或條款
 * （消保法第 18 條第 1 項第 4 款、第 19 條；例外準則第 2 條第 5 款；行政院 109 年院臺消保字第 1090092557 號函）。
 * 只能寫「依法不適用」，不要寫成買家「放棄」解除權。介紹頁與服務條款共用，介紹頁同一處還要寫 FUNDER_LIST_NO_REFUND_AFTER。 */
export const FUNDER_LIST_NO_WITHDRAWAL =
  "一般網路購物，收到後 7 日內可以無條件解除契約，不用負擔費用（《消費者保護法》第 19 條第 1 項）。" +
  "名單是用 Email 寄出的線上數位內容，經你事先同意才提供，依《通訊交易解除權合理例外情事適用準則》第 2 條第 5 款，不適用這項權利。";

/** 退款規則（負責人 2027-01-01 決定）：寄出前無條件全額退，寄出後不退。跟 Portaly 商品頁、結帳第 2 題同一套寫法，兩邊一起改 */
export const FUNDER_LIST_REFUND_BEFORE = "名單寄出前可以取消，不用說明理由，全額退款。";
export const FUNDER_LIST_REFUND_AFTER =
  "名單寄出後已經完成提供，不接受退款。檔案打不開或寄錯領域，我們會補寄正確的檔案。";
/** 付款按鈕上方的事先告知 */
export const FUNDER_LIST_NO_REFUND_AFTER = "名單寄出後不接受退款。";

/** 各領域提案模板的切入點：介紹頁的領域卡用。key 同 /api/funder-list；模板檔案隨名單寄出，不放在網站或程式庫 */
export const PITCH_ANGLES: Record<string, string> = {
  children: "認養一個班、一學期的課後陪伴",
  disability: "從友善職場與採購開始合作",
  elderly: "員工志工日加送餐、陪伴",
  poor: "把產品與物資送到需要的家庭",
  education: "用企業專長陪一所學校走三年",
  health: "員工健康日結合病友支持",
  animal: "認養一個園區的醫療與絕育",
  environment: "用一片棲地的變化說永續成果",
};

/** 免費查與買名單差在哪（介紹頁對照表）：[項目, 網站免費查, 買名單]，null 是沒有。
 * 免費那一欄要照實寫網站上看得到的，不能寫成「沒有」；看得到幾家照 server/orgs/peer_funders.py 的 SHOWN（LK-387） */
export const FREE_VS_PAID: readonly (readonly [string, string | null, string])[] = [
  ["企業捐給誰、每筆多少", "有，一家一家查", "前 200 大整理成一個 Excel"],
  ["同領域有哪些資助者", "組織頁上看前 3 家；認領後看前 10 家", "挑好的 30 家，加捐款金額前 200 大"],
  ["先找誰、為什麼", null, "30 家都寫推薦原因"],
  ["第一次開口多少", null, "有紀錄或申請辦法的寫金額，查不到的會註明"],
  ["聯絡窗口", null, "30 家逐家查證，附出處與查證日期"],
  ["怎麼申請、什麼時候收件", null, "有公開辦法的都寫明，附申請頁"],
  ["提案怎麼寫", null, "另附模板：開場信、提案書、追蹤信（Word）"],
];

/** 30 家裡，本站捐款紀錄還查不到捐給這個領域的有幾家：[領域, 家數]，由多到少。跟付費檔同一版，出新版時一起改 */
export const FUNDER_LIST_NO_RECORD: readonly (readonly [string, number])[] = [
  ["環境保護", 20],
  ["動物保護", 14],
  ["長者", 10],
  ["醫療健康", 10],
  ["弱勢家庭", 9],
  ["教育", 7],
  ["身心障礙", 5],
  ["兒童少年", 4],
];

/** 聯絡方式有哪幾種：介紹頁的購買區與常見問題共用，跟付費檔同一版，出新版時一起改 */
export const FUNDER_LIST_CONTACT_NOTE =
  "每家至少有 Email、電話或線上表單其中一種，不是每家都有 Email（每份有 22 到 25 家有）。";

/** 介紹頁的完整範例：兒童少年名單裡的一家。選它是因為它在自己的網站公開受理機構提案，放出來不會打擾對方。
 * 對方把信箱遮起來防垃圾信，所以頁面不放信箱。內容跟付費檔案同一列，更新名單時一起更新。 */
export const FUNDER_LIST_EXAMPLE = {
  field: "兒童少年",
  name: "財團法人明緯公益基金會",
  type: "基金會",
  donorId: 13686,
  reason:
    "近 5 年捐給 2 個兒童少年組織，包括至善社會福利基金會、臺北市基督教伯大尼兒少家庭基金會。紀錄在 114 年。各領域加起來捐過 4 個沒有關係的團體。公開收團體提案，可以照流程送件。",
  ask: "每單位 30 萬元",
  contact: "明緯公益基金會，02-2299-6100 分機 119",
  apply: "把機構簡介（含立案證書）、年度計畫書與預算、存摺影本併成一份 10 頁內的 PDF，在官網按「我要申請」送出",
  deadline: "每年 3 月底前；5 月初通知初審，5～7 月實地訪視",
  eligibility: "公益團體；要接受實地訪視，次年 3 月底前交結案報告",
  applyUrl: "https://www.meanwellfoundation.org/aboutrange.aspx?i=1",
  checkedOn: FUNDER_LIST_CHECKED_ON,
} as const;
