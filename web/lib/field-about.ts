/** 幫我挑領域頁的一句領域介紹（LK-141）。2026-12-01 看過 prod 各領域推薦前段組織的一句話介紹與小類分布後寫的；
 *  數字不寫在這裡（即時資料在 guide 的 topics／targets）。沒有對應的領域就不顯示。 */
export const FIELD_ABOUT: Record<string, string> = {
  welfare: "照顧長者、身心障礙者和弱勢家庭，也有陪伴受暴婦幼、急難救助和發放物資的組織。",
  education: "課後輔導與助學、技職培力、推廣閱讀，也包括線上學習平台和學術研究單位。",
  culture: "表演藝術團體最多，其次是族群文化、傳統文化與文化資產保存，以及在地文史。",
  health: "推廣公共衛生、陪伴癌症與罕見疾病病友、關心心理健康，也有到偏鄉看診的醫療團體。",
  environment: "以生態保育為主，也有守護海洋、推動能源轉型、防治污染和做環境教育的組織。",
  animal: "流浪犬貓的絕育、救援和送養占多數，也有野生動物救傷和推動動物福利的組織。",
  international: "到海外做人道救援、災後重建，或在其他國家支持兒童教育與醫療。",
  rights: "推動公民參與、監督政府，也有司法改革、法律扶助和性別平權的組織。",
};

/** 幫我挑領域頁頂端色帶的背景照片（LK-147）：都是 CC0／公眾領域、沒有可辨識的人臉，檔案在 web/public/fields/（醫療切掉左邊的筆電、動物左右翻轉讓貓在右邊，避開左側文字；人權那張石柱太亮，壓暗到 62%）
 *  （已轉黑白、縮到 ≤1600px、每張 ≤150KB）。pos＝焦點：電腦版色帶很扁、手機版接近 4:3，兩邊各調一次，
 *  每張都在 1280 與 375 寬實際看過裁切。credit／url 放在色帶右下角（CC0 不必署名，仍附來源）。 */
export const FIELD_PHOTOS: Record<string, { pos: string; posMobile: string; credit: string; url: string }> = {
  welfare: { pos: "40% 62%", posMobile: "40% 62%", credit: "Nilo Velez／WordPress Photos", url: "https://wordpress.org/photos/photo/76266603a3/" },
  education: { pos: "50% 45%", posMobile: "50% 30%", credit: "RionaJean／Wikimedia Commons", url: "https://commons.wikimedia.org/w/index.php?curid=164353297" },
  culture: { pos: "50% 92%", posMobile: "50% 80%", credit: "rawpixel", url: "https://www.rawpixel.com/image/3297996/free-photo-image-stage-theatre-auditorium" },
  health: { pos: "50% 50%", posMobile: "50% 40%", credit: "Negative Space／StockSnap", url: "https://stocksnap.io/photo/stethoscope-medical-9M1HWW2JFV" },
  environment: { pos: "50% 45%", posMobile: "50% 40%", credit: "leaf0605／Wikimedia Commons", url: "https://commons.wikimedia.org/w/index.php?curid=140747553" },
  animal: { pos: "50% 50%", posMobile: "60% 58%", credit: "Erik-Jan Leusink／StockSnap", url: "https://stocksnap.io/photo/cat-sleeping-4VZJQM2IVS" },
  international: { pos: "62% 50%", posMobile: "60% 45%", credit: "João Silas／StockSnap", url: "https://stocksnap.io/photo/globe-world-F3BLO7N7WB" },
  rights: { pos: "50% 50%", posMobile: "50% 50%", credit: "The Building Envelope／StockSnap", url: "https://stocksnap.io/photo/architecture-column-01VGNXPYYL" },
};
