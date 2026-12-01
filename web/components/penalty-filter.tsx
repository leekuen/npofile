"use client";

import { useState } from "react";

// 查資料庫的裁罰篩選（LK-145）：口徑同 LK-57——重大不限年份、一般只算近 5 年、輕微不算。
// 兩格連動放在同一格（ui-design〈10〉）：選了「有」才出現類型，選的當下就出現、不必先按搜尋。
export const PENALTY_OPTIONS = [
  { value: "major", label: "有重大裁罰", chip: "裁罰：有重大" },
  { value: "any", label: "有重大或近 5 年一般裁罰", chip: "裁罰：有重大或近 5 年一般" },
  { value: "none", label: "沒有重大或近 5 年一般裁罰", chip: "裁罰：沒有重大或近 5 年一般" },
] as const;

// 跟組織頁裁罰分頁的類型名稱同一套（org-detail.tsx PENALTY_CATEGORY）
export const PENALTY_TYPES = [
  { value: "labor", label: "勞動法令" },
  { value: "fundraising", label: "公益勸募" },
  { value: "environment", label: "環境保護" },
  { value: "procurement", label: "政府採購停權" },
  { value: "subsidy_stop", label: "社福補助停止" },
] as const;

export function hasPenaltyType(penalty: string) {
  return penalty === "major" || penalty === "any";
}

export function PenaltyFilter({ penalty, ptype, selectCls }: { penalty: string; ptype: string; selectCls: string }) {
  const [kind, setKind] = useState(penalty);
  const withType = hasPenaltyType(kind);
  return (
    <div className={`col-span-2 grid gap-2 sm:gap-3 ${withType ? "grid-cols-2" : "grid-cols-1"}`}>
      <label className="text-sm">
        <span className="sr-only">裁罰紀錄</span>
        <select name="penalty" value={kind} onChange={(e) => setKind(e.target.value)} className={selectCls}>
          <option value="">全部裁罰紀錄</option>
          {PENALTY_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
      </label>
      {withType && (
        <label className="text-sm">
          <span className="sr-only">裁罰類型</span>
          <select name="ptype" defaultValue={ptype} className={selectCls}>
            <option value="">全部裁罰類型</option>
            {PENALTY_TYPES.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
      )}
    </div>
  );
}
