import type { ReactNode } from "react";

/**
 * 按鈕與送出結果的回饋（LK-321），全站共用同一種長相：
 * - BusyLabel：送出、上傳、確認…進行中，轉圈＋文字
 * - PopLabel：剛做完的那一下（例「✓ 已複製」）彈一下
 * - DoneTick：送出成功那句話前面的打勾，畫一筆出來
 * 圖示都只是輔助，意思由旁邊的文字講；系統開「減少動態」時 globals.css 會停掉動作，圖示照樣在。
 */
export function BusyLabel({ children }: { children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <svg aria-hidden viewBox="0 0 16 16" className="size-3.5 shrink-0 animate-spin" fill="none" stroke="currentColor" strokeWidth={2}>
        <circle cx={8} cy={8} r={6} className="opacity-30" />
        <path d="M14 8a6 6 0 0 0-6-6" strokeLinecap="round" />
      </svg>
      {children}
    </span>
  );
}

export function PopLabel({ pop, children }: { pop: boolean; children: ReactNode }) {
  return (
    <span key={String(pop)} className={`inline-block ${pop ? "press-pop" : ""}`}>
      {children}
    </span>
  );
}

export function DoneTick() {
  return (
    <svg
      aria-hidden
      viewBox="0 0 16 16"
      className="done-tick mr-1.5 inline-block size-4 align-[-0.15em]"
      fill="none"
      stroke="currentColor"
      strokeWidth={2.25}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d="M3 8.5 6.5 12 13 4.5" pathLength={1} />
    </svg>
  );
}
