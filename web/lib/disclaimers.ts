// 裁罰與揭露層級的中性說明（LK-158）：組織頁、分享預覽圖、徽章頁、查資料庫、首頁推薦、/diamond、/about
// 都用這裡的同一句，不各寫各的。改字只改這裡。

/** 揭露層級旁邊那一句 */
export const LEVEL_DISCLAIMER = "層級只代表公開了多少資料，不代表本站背書或評價";

/** 裁罰紀錄旁邊那一句；後面接「對紀錄有疑義請回報」與回報連結（PENALTY_REPORT_TEXT） */
export const PENALTY_DISCLAIMER = "依各機關公告整理，處分可能仍在救濟中或已撤銷，以原機關公告為準";

/** 裁罰說明後面的回報入口文字 */
export const PENALTY_REPORT_TEXT = "對紀錄有疑義請回報";

/** 組織頁回報表單（DataNotice）預先打開、選好「資料有誤」的網址 */
export function penaltyReportHref(ubn: string) {
  return `/orgs/${ubn}?tab=penalties&report=wrong#data-notice`;
}

/** 清單、推薦卡這類同時出現層級與裁罰的地方：兩句合成一行 */
export const LEVEL_PENALTY_DISCLAIMER = `${LEVEL_DISCLAIMER}；裁罰${PENALTY_DISCLAIMER}。`;

/** 分享預覽圖底部小字：圖被轉傳到 LINE 群組時，至少知道這是政府公開資訊的整理；有裁罰才加「以原機關公告為準」。
 * 網域就在正上方那行組織網址裡，這裡不再重複 */
export function shareImageFooter(penalized: boolean) {
  const base = "資料整理自政府公開資訊";
  return penalized ? `${base}・裁罰以原機關公告為準` : base;
}
