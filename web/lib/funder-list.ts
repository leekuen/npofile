/** 企業捐款名單販售（LK-354）。開賣只要把 Portaly 商品頁網址填進 FUNDER_LIST_BUY_URL；
 * 空白、或不是 https://portaly.cc/ 開頭，介紹頁就顯示「尚未開放購買」。
 * 價格要跟 Portaly 商品頁上的一樣，改價時兩邊一起改。 */
export const FUNDER_LIST_BUY_URL: string = "";
export const FUNDER_LIST_PRICE = 990;
export const FUNDER_LIST_OPEN = FUNDER_LIST_BUY_URL.startsWith("https://portaly.cc/");

export const FUNDER_LIST_NAME = "同類組織企業捐款名單";
/** 付款後幾個工作天內寄出 */
export const FUNDER_LIST_DELIVERY_DAYS = 3;
/** 名單不到這個家數，寄出前先寫信告訴買家，讓買家選要不要退款 */
export const FUNDER_LIST_SMALL = 20;
/** 收到名單後幾天內可以全額退款 */
export const FUNDER_LIST_REFUND_DAYS = 7;
