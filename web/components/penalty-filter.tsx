"use client";

import { useState } from "react";

import { hasPenaltyType, PENALTY_OPTIONS, PENALTY_TYPES } from "@/lib/penalty-filter";

// 兩格連動放在同一格（ui-design〈10〉）：選了「有」才出現類型，選的當下就出現、不必先按搜尋。
export function PenaltyFilter({ penalty, ptype, selectCls }: { penalty: string; ptype: string; selectCls: string }) {
  const [kind, setKind] = useState(penalty);
  const withType = hasPenaltyType(kind);
  return (
    // 手機（窄）上下疊，避免「有重大或近 5 年一般裁罰」被截斷；md 起佔三格、左右並排
    <div className="col-span-2 grid gap-2 sm:gap-3 md:col-span-3 md:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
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
