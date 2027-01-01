// 查資料庫的裁罰篩選選項（LK-145）：口徑同 LK-57——重大不限年份、一般只算近 5 年、輕微不算。
// LK-348：「沒有」的那一項寫「行政裁罰」，免得讀成沒有出過事；「有」的說法不變。
// 放在 lib：伺服器元件（org-search）與瀏覽器元件（penalty-filter）都要讀
export const PENALTY_OPTIONS = [
  { value: "major", label: "有重大裁罰", chip: "裁罰：有重大" },
  { value: "any", label: "有重大或近 5 年一般裁罰", chip: "裁罰：有重大或近 5 年一般" },
  { value: "none", label: "沒有重大或近 5 年一般行政裁罰", chip: "行政裁罰：沒有重大或近 5 年一般" },
] as const;

// 跟組織頁裁罰分頁的類型名稱同一套（org-detail.tsx PENALTY_CATEGORY）
export const PENALTY_TYPES = [
  { value: "labor", label: "勞動法令" },
  { value: "fundraising", label: "公益勸募" },
  { value: "environment", label: "環境保護" },
  { value: "procurement", label: "政府採購停權" },
  { value: "subsidy_stop", label: "社福補助停止" },
  { value: "child_welfare", label: "兒少權益" },
  { value: "long_term_care", label: "長期照顧" },
  { value: "preschool", label: "教保服務" },
] as const;

export function hasPenaltyType(penalty: string) {
  return penalty === "major" || penalty === "any";
}
