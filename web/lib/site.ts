// 對外網址（LK-79）：canonical、sitemap、robots、llms.txt、結構化資料都用它。
// 正式環境由 compose 依 .env 的 DOMAIN 帶 SITE_URL（建置與執行時都要有）；本機沒設就用 localhost。
export const SITE_URL = (process.env.SITE_URL || process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000").replace(
  /\/$/,
  "",
);

export const SITE_NAME = "非營利檔案 NPOFile";

/** 首頁標題（LK-209）：品牌在前、搜尋字在後；分享卡片的標題同一句 */
export const HOME_TITLE = `${SITE_NAME}｜查台灣非營利組織募款、捐款與裁罰紀錄`;

export const SITE_DESCRIPTION =
  "免費查詢台灣非營利組織的公益勸募、受捐紀錄、政府補助、財務報告與受裁罰紀錄。資料來自衛福部、財政部等政府公開資料，捐款前先查一下。";

/** 全站共用的社群分享預覽圖（LK-85，1200×630）；個別頁面自己設 openGraph 時也要帶上它，不然會被蓋掉 */
export const SITE_OG_IMAGE = {
  url: "/brand/og-default.png",
  width: 1200,
  height: 630,
  alt: "非營利檔案 NPOFile：看得透，才捐得安心。",
};

/** 官方 Instagram（LK-225）：頁尾「追蹤我們」與結構化資料 sameAs 共用 */
export const SITE_INSTAGRAM_URL = "https://www.instagram.com/npofile/";

/** 官方聯絡信箱（LK-276）：頁尾、資料說明、隱私、條款、引用、新聞室與結構化資料共用 */
export const SITE_EMAIL = "npofile@gmail.com";

/** IndexNow 金鑰（LK-148）：公開的、不是秘密；後端 settings.INDEXNOW_KEY 同一串，改要兩邊一起改 */
export const INDEXNOW_KEY = "223e6f2745d8b53cfc55bfd50eca254b";

export function absoluteUrl(path: string): string {
  return `${SITE_URL}${path.startsWith("/") ? path : `/${path}`}`;
}

/** 「公開募款」的一句話說明與完整定義的位置（LK-167）：組織頁、列表、問答的短說明都用這兩個，口徑只有一份 */
export const PUBLIC_RAISED_NOTE = "只算申請勸募許可的公開募款與群眾集資，定期定額、會員、企業等其他捐款不在內。";
export const PUBLIC_RAISED_HREF = "/about#public-raised";
