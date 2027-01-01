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
