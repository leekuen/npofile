/** 受裁罰紀錄的等級（LK-57）：跟後端 orgs/penalty_levels.py 同一套。
 * 小問號、說明頁、標籤都讀這一份，說法只有一個版本。 */
export type PenaltyLevel = "major" | "general" | "minor";

export const PENALTY_LEVELS_HREF = "/penalty-levels";

export const PENALTY_LEVELS: Record<
  PenaltyLevel,
  { label: string; tip: string; examples: string[] }
> = {
  major: {
    label: "重大",
    tip: "會直接影響善款去向或服務對象安全的事，例如勸募許可被廢止、被要求停止募款後還繼續募、處分公告寫到侵占善款。不論多久以前都會列出。",
    examples: [
      "勸募許可被主管機關廢止或撤銷",
      "沒有許可、或許可期間過了還在募款，被要求停止後仍繼續",
      "交不出財務資料，或公開的收支資料不實",
      "處分公告寫到負責人涉及侵占善款、詐欺等刑事案件",
      "服務對象受到傷害，被命令停辦",
      "被停止參加政府採購（停權）",
      "薪資沒有全額給付或要員工回捐薪資，被衛福部停止補助",
      "兒少福利機構虐待或妨害兒少身心健康、設施不安全，或被命令停辦、廢止許可",
      "長照機構沒有妥善照顧或保護服務對象",
      "幼兒園人員不當對待幼兒",
    ],
  },
  general: {
    label: "一般",
    tip: "需要留意、但不到重大的違規，例如欠薪、超時加班、沒給休假，金額較高的環保罰款，或募款後沒有按時公開收支與成果。列出近 5 年的。",
    examples: [
      "欠薪、超時加班、沒有給例假或休假",
      "職場安全、性別平等或性騷擾防治沒有做到",
      "勞動法令罰款 2 萬元以上（投保手續類除外）",
      "環保罰款 10 萬元以上",
      "募款結束後沒有按時公開收支與成果，被警告後仍沒改善",
      "兒少福利機構評鑑丙、丁等沒有改善，或違反法令、捐助章程",
      "長照機構沒有許可就設立、擴充或遷移",
      "幼兒園超收、多收費，或用人、師生比不合規定",
    ],
  },
  minor: {
    label: "輕微",
    tip: "多半是遲繳費用、小額罰款或行政手續疏失，例如晚繳勞工退休金被加收滯納金、員工職保晚加保。收在「其他紀錄」，點開就看得到。",
    examples: [
      "晚繳勞工退休金，被加收滯納金",
      "員工職保的加保、退保或投保薪資申報手續沒辦好（不論罰款多少）",
      "環保罰款不到 10 萬元，例如亂丟垃圾、亂貼廣告、噪音",
      "不到 2 萬元、也跟員工權益無關的勞動法令罰款，例如沒有訂工作規則",
    ],
  },
};

/** 標籤顏色：重大實心紅、一般紅框、輕微灰（一定有字，顏色只是輔助） */
export const PENALTY_LEVEL_STYLE: Record<PenaltyLevel, string> = {
  major: "bg-red-700 text-white ring-red-700",
  general: "bg-red-50 text-red-800 ring-red-300",
  minor: "bg-ink-100 text-ink-700 ring-ink-300",
};

/** 裁罰類型的名稱（LK-36、LK-67）：裁罰分頁的標籤、組織頁裁罰卡、分享圖都讀這一份（LK-143 從 org-detail 搬來）。
 * 物件順序＝同筆數時的排序，跟後端 orgs/scoring.py 的 PENALTY_CATEGORY_ORDER 一致 */
export const PENALTY_CATEGORIES = {
  labor: "勞動法令",
  fundraising: "公益勸募",
  environment: "環境保護",
  procurement: "政府採購停權",
  subsidy_stop: "社福補助停止",
  child_welfare: "兒少權益",
  long_term_care: "長期照顧",
  preschool: "教保服務",
} as const;

export type PenaltyCategory = keyof typeof PENALTY_CATEGORIES;
