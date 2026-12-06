import Link from "next/link";

import { formatNumber } from "@/lib/format";

/**
 * 「再推薦三個」（LK-80、LK-131；LK-239 抽成共用，首頁領域推薦與「跟著政治人物一起捐」同一個）：
 * 左邊「第 N／M 輪・共 X 個符合」，右邊實心主按鈕；最後一輪再按回到第 1 輪。只有一輪就不出現。
 */
export function RerollButton({ round, rounds, total, href }: { round: number; rounds: number; total: number; href: (next: number) => string }) {
  if (rounds < 2) return null;
  const next = (round + 1) % rounds;
  return (
    <div className="flex items-center justify-between gap-3 sm:gap-4">
      <span className="min-w-0 text-[13px] tabular-nums text-ink-600 sm:text-sm">
        第 {round + 1}／{rounds} 輪・共 {formatNumber(total)} 個符合
      </span>
      <Link
        href={href(next)}
        scroll={false}
        className="group inline-flex min-h-11 shrink-0 items-center gap-2 rounded-full bg-brand-400 px-5 font-bold sm:px-6 whitespace-nowrap text-brand-900 shadow-sm transition-colors hover:bg-brand-300"
      >
        {next === 0 ? "從頭再看一次" : "再推薦三個"}
        <span aria-hidden className="transition-transform group-hover:translate-x-0.5">
          {next === 0 ? "↺" : "→"}
        </span>
      </Link>
    </div>
  );
}
