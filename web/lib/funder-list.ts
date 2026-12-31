/** 企業捐款名單販售（LK-354）：一個領域一份。開賣只要把 Portaly 商品頁網址填進 FUNDER_LIST_BUY_URL；
 * 空白、或不是 https://portaly.cc/ 開頭，介紹頁就顯示「尚未開放購買」。
 * 價格與退款規則要跟 Portaly 商品頁上的一樣，改的時候兩邊一起改。 */
export const FUNDER_LIST_BUY_URL: string = "";
export const FUNDER_LIST_PRICE = 990;
export const FUNDER_LIST_OPEN = FUNDER_LIST_BUY_URL.startsWith("https://portaly.cc/");

export const FUNDER_LIST_NAME = "企業捐款名單";
/** 付款後幾個工作天內寄出；沒寄出就全額退款 */
export const FUNDER_LIST_DELIVERY_DAYS = 3;

/** 收到名單後幾天內可以申請退款、扣多少金流服務費（%） */
const REFUND_DAYS = 7;
const REFUND_FEE_PERCENT = 12;
const REFUND_AMOUNT = Math.floor((FUNDER_LIST_PRICE * (100 - REFUND_FEE_PERCENT)) / 100);

/** 介紹頁與服務條款共用同一段，不要各寫各的 */
export const FUNDER_LIST_REFUND_RULE =
  `收到名單 ${REFUND_DAYS} 天內覺得不合用，可以申請退款，退款會扣除 ${REFUND_FEE_PERCENT}% 金流服務費（${FUNDER_LIST_PRICE} 元退 ${REFUND_AMOUNT} 元）。` +
  `付款後 ${FUNDER_LIST_DELIVERY_DAYS} 個工作天內沒有寄出名單，全額退款。`;
