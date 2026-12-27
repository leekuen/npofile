// 主題落地頁（LK-165）：領域×縣市的網址代號與標題、年度排行的標題。純函式，方便測試。
import { formatMoney, formatNumber } from "./format.ts";

/** 縣市 ↔ 網址代號：網址用英文，免得分享出去變成一串 %E8… */
export const CITY_SLUGS: Record<string, string> = {
  臺北市: "taipei",
  新北市: "new-taipei",
  桃園市: "taoyuan",
  臺中市: "taichung",
  臺南市: "tainan",
  高雄市: "kaohsiung",
  基隆市: "keelung",
  新竹市: "hsinchu-city",
  嘉義市: "chiayi-city",
  新竹縣: "hsinchu-county",
  苗栗縣: "miaoli",
  彰化縣: "changhua",
  南投縣: "nantou",
  雲林縣: "yunlin",
  嘉義縣: "chiayi-county",
  屏東縣: "pingtung",
  宜蘭縣: "yilan",
  花蓮縣: "hualien",
  臺東縣: "taitung",
  澎湖縣: "penghu",
  金門縣: "kinmen",
  連江縣: "lienchiang",
};

const SLUG_CITIES = Object.fromEntries(Object.entries(CITY_SLUGS).map(([c, s]) => [s, c]));

export function citySlug(city: string): string | null {
  return CITY_SLUGS[city] ?? null;
}

export function cityFromSlug(slug: string): string | null {
  return SLUG_CITIES[slug] ?? null;
}

export function topicPath(field: string, city: string): string | null {
  const slug = citySlug(city);
  return slug ? `/categories/${field}/${slug}` : null;
}

export function topicTitle(t: { city: string; field_label: string }): string {
  return `${t.city}的${t.field_label}非營利組織`;
}

export function topicMetaDescription(t: {
  city: string;
  field_label: string;
  total: number;
  active_count: number;
  penalized: number;
  since_roc_year: number;
  top: string[];
}): string {
  const parts = [
    `${t.city}${t.field_label}領域共 ${formatNumber(t.total)} 個組織，${formatNumber(t.active_count)} 個公開資料到「活動可查」以上`,
    t.penalized > 0 ? `${formatNumber(t.penalized)} 個受過裁罰` : "沒有組織受過行政裁罰",
  ];
  const top = t.top.length ? `近 5 年（民國 ${t.since_roc_year} 年起）公開募款較多的有${t.top.slice(0, 3).join("、")}。` : "";
  return clip(`${parts.join("，")}。${top}資料來自衛福部公益勸募管理系統等政府公開資料。`);
}

export function rankingTitle(year: number): string {
  return `民國 ${year} 年公益勸募實募金額排行`;
}

export function rankingMetaDescription(r: { year: number; org_count: number; total: number; top: string[] }): string {
  const top = r.top.length ? `前三名：${r.top.slice(0, 3).join("、")}。` : "";
  return clip(
    `民國 ${r.year} 年共 ${formatNumber(r.org_count)} 個組織申報公益勸募實募，合計 ${formatMoney(r.total)}。${top}資料來自衛福部公益勸募管理系統。`,
  );
}

function clip(text: string): string {
  return text.length > 160 ? `${text.slice(0, 159)}…` : text;
}
