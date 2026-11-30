import type { DisclosureLevels } from "@/lib/types";

import { LevelBadge, LevelProgress } from "./ui";

/**
 * 揭露層級卡的頂部（LK-90，參照 Charity Navigator 頁首右側的評等大卡）：
 * 斜角標寫層名、大獎牌、「4 層已達 N 層」。只講公開了多少，不寫好壞、不算百分比。
 * 「已達」數的是後端 layers 裡 met=true 的層，前端不另外算（票〈數字口徑〉）。
 */
export function LevelHero({ levels, statusLabel }: { levels: DisclosureLevels; statusLabel: string }) {
  const metCount = levels.layers.filter((l) => l.met).length;
  const ribbon = levels.active ? levels.name : `${statusLabel}・不分層級`;

  return (
    <div>
      {/* 斜角標：貼齊卡片左上角，右緣剪成燕尾 */}
      <p
        className="-mt-4 -ml-4 inline-block rounded-tl-2xl bg-brand-900 py-1.5 pr-6 pl-4 text-sm font-bold tracking-wider text-white [clip-path:polygon(0_0,100%_0,calc(100%-0.75rem)_50%,100%_100%,0_100%)] lg:-mt-5 lg:-ml-5 lg:pl-5"
      >
        {ribbon}
      </p>
      <div className="mt-3 flex items-center gap-4">
        <LevelBadge level={levels.level} size="xl" />
        <div className="min-w-0">
          <p className="font-display text-lg font-bold text-ink-900">揭露層級</p>
          {levels.active && (
            <p className="mt-0.5 text-sm text-ink-800">
              {levels.layers.length} 層已達 <span className="font-semibold tabular-nums">{metCount}</span> 層
            </p>
          )}
        </div>
      </div>
      {levels.active && <LevelProgress level={levels.level} className="mt-4" />}
    </div>
  );
}
