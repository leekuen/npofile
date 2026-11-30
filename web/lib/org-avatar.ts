/** 沒有 Logo 的組織用的字母章（LK-72）：取組織簡稱第一個字，顏色依 LK-09 大類領域。 */

/** 依大類領域的底色；字一律白色，每個底色對白字都 ≥ 4.5:1（WCAG AA，見 org-avatar.test.mts）。 */
export const FIELD_COLORS: Record<string, string> = {
  welfare: "#be123c", // 社會福利
  education: "#1d4ed8", // 教育
  culture: "#6d28d9", // 文化藝術
  health: "#0f766e", // 醫療健康
  environment: "#15803d", // 環境保護
  animal: "#b45309", // 動物保護
  international: "#4338ca", // 國際援助
  rights: "#a21caf", // 人權與公民
};

/** 沒分類、非公益類（other）、或分類代號不認得，用中性灰（= ink-600） */
export const NEUTRAL_COLOR = "#4b5f62";

export function avatarColor(field?: string | null): string {
  return (field && FIELD_COLORS[field]) || NEUTRAL_COLOR;
}

const CITIES = [
  "臺北", "台北", "新北", "桃園", "臺中", "台中", "臺南", "台南", "高雄", "基隆", "新竹", "嘉義",
  "苗栗", "彰化", "南投", "雲林", "屏東", "宜蘭", "花蓮", "臺東", "台東", "澎湖", "金門", "連江",
];

// 依序反覆剝掉，直到沒有可剝的（「社團法人中華民國臺北市私立…」要剝好幾層）
const PREFIXES = [
  /^(財團法人|社團法人|社會團體|社團|財團)/,
  /^中華民國/,
  /^(臺灣省|台灣省|臺灣|台灣)/,
  new RegExp(`^(${CITIES.join("|")})(縣|市)`),
  /^(私立|中華)/,
];

/** 組織簡稱：去掉「財團法人」「社團法人」「台灣」「中華民國」、縣市名等前綴。剝光了就回原名。 */
export function shortName(name: string): string {
  let s = name.replace(/[\s（(「『【〔]+/gu, "");
  let changed = true;
  while (changed) {
    changed = false;
    for (const re of PREFIXES) {
      const next = s.replace(re, "");
      if (next !== s && next.length > 0) {
        s = next;
        changed = true;
      }
    }
  }
  return s || name.trim();
}

/** 字母章上的字：簡稱第一個字（英文轉大寫）；名稱空白時給「?」 */
export function avatarLetter(name: string): string {
  const first = Array.from(shortName(name))[0];
  return first ? first.toUpperCase() : "?";
}

/** 從列表 API 的 tags（大類、小類、服務對象混在一起）找出第一個大類代號 */
export function fieldFromTags(tags: { code: string }[] | undefined): string | null {
  for (const t of tags ?? []) {
    const top = t.code.split(".")[0];
    if (top && top !== "target") return top;
  }
  return null;
}
