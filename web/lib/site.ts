// 對外網址（LK-79）：canonical、sitemap、robots、llms.txt、結構化資料都用它。
// 正式環境由 compose 依 .env 的 DOMAIN 帶 SITE_URL（建置與執行時都要有）；本機沒設就用 localhost。
export const SITE_URL = (process.env.SITE_URL || process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000").replace(
  /\/$/,
  "",
);

export const SITE_NAME = "非營利檔案 NPOFile";

export const SITE_DESCRIPTION =
  "免費查詢台灣非營利組織的公益勸募、受捐紀錄、政府補助、財務報告與受裁罰紀錄。資料來自衛福部、財政部等政府公開資料，捐款前先查一下。";

/** 全站共用的社群分享預覽圖（LK-85，1200×630）；個別頁面自己設 openGraph 時也要帶上它，不然會被蓋掉 */
export const SITE_OG_IMAGE = {
  url: "/brand/og-default.png",
  width: 1200,
  height: 630,
  alt: "非營利檔案 NPOFile：看得透，才捐得安心。",
};

export function absoluteUrl(path: string): string {
  return `${SITE_URL}${path.startsWith("/") ? path : `/${path}`}`;
}
