// 年度報告頁、首頁預覽卡、報告分享圖用的照片（LK-306）：沿用領域頁已在用的 CC0 照片（LK-147，黑白處理過），
// 出處同 FIELD_PHOTOS；不用印有特定組織名稱的照片，免得看起來像替某個組織背書。
import { FIELD_PHOTOS } from "./field-about.ts";

export interface ReportPhoto {
  code: string;
  src: string;
  credit: string;
  url: string;
}

const CODES = ["welfare", "education", "environment", "animal", "health", "international"] as const;

export const REPORT_PHOTOS: ReportPhoto[] = CODES.filter((c) => FIELD_PHOTOS[c]).map((c) => ({
  code: c,
  src: `/fields/${c}.jpg`,
  credit: FIELD_PHOTOS[c].credit,
  url: FIELD_PHOTOS[c].url,
}));
