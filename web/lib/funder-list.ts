/** 企業捐款名單販售（LK-354）：一個領域一份。開賣只要把 Portaly 商品頁網址填進 FUNDER_LIST_BUY_URL；
 * 空白、或不是 https://portaly.cc/ 開頭，介紹頁就顯示「尚未開放購買」。
 * 價格與退款規則要跟 Portaly 商品頁上的一樣，改的時候兩邊一起改。 */
export const FUNDER_LIST_BUY_URL: string = "https://portaly.cc/npofile/product/4idkxYPVnLyKCb4bBOLp";
export const FUNDER_LIST_PRICE = 990;
export const FUNDER_LIST_OPEN = FUNDER_LIST_BUY_URL.startsWith("https://portaly.cc/");

export const FUNDER_LIST_NAME = "企業捐款名單";
/** 付款後幾個工作天內寄出；沒寄出就全額退款 */
export const FUNDER_LIST_DELIVERY_DAYS = 3;

/** 收到名單後幾天內可以申請退款、扣多少金流服務費（%） */
const REFUND_DAYS = 7;
const REFUND_FEE_PERCENT = 12;
const REFUND_AMOUNT = Math.floor((FUNDER_LIST_PRICE * (100 - REFUND_FEE_PERCENT)) / 100);

/** 不適用 7 日解除權的告知：扣 12% 的前提，付款前要單獨、明顯地寫，不能混在退款規則或條款裡
 * （消保法第 18 條第 1 項第 4 款、第 19 條；例外準則第 2 條第 5 款；行政院 109 年院臺消保字第 1090092557 號函）。
 * 只能寫「依法不適用」，不要寫成買家「放棄」解除權。介紹頁與服務條款共用。 */
export const FUNDER_LIST_NO_WITHDRAWAL =
  "一般網路購物，收到後 7 日內可以無條件解除契約，不用負擔費用（《消費者保護法》第 19 條第 1 項）。" +
  "名單是用 Email 寄出的線上數位內容，經你事先同意才提供，依《通訊交易解除權合理例外情事適用準則》第 2 條第 5 款，不適用這項權利。";

/** 本站自己另外給的退款，不是法定的 7 日解除權。介紹頁與服務條款共用同一段，不要各寫各的 */
export const FUNDER_LIST_REFUND_RULE =
  `收到名單 ${REFUND_DAYS} 天內覺得不合用，可以申請退款，退款會扣除 ${REFUND_FEE_PERCENT}% 金流服務費（${FUNDER_LIST_PRICE} 元退 ${REFUND_AMOUNT} 元）。` +
  `付款後 ${FUNDER_LIST_DELIVERY_DAYS} 個工作天內沒有寄出名單，全額退款。`;
