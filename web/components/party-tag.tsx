import type { CSSProperties } from "react";

import { partyStyle } from "@/lib/party";

/**
 * 政黨標籤（LK-230）：淡色底＋同色外框＋實心色點＋簡稱。字一律深色（對比照內文），顏色只當輔助。
 * 政黨空白時不顯示。
 */
export function PartyTag({ party, className = "" }: { party: string | null | undefined; className?: string }) {
  const s = partyStyle(party);
  if (!s) return null;
  return (
    <span
      title={s.full}
      aria-label={`政黨：${s.full}`}
      style={{ "--party": s.color } as CSSProperties}
      className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full border border-[color-mix(in_srgb,var(--party)_45%,white)] bg-[color-mix(in_srgb,var(--party)_12%,white)] px-2 py-px align-middle text-xs font-medium text-ink-800 ${className}`}
    >
      <span aria-hidden className="size-2 shrink-0 rounded-full bg-[var(--party)]" />
      <span aria-hidden>{s.short}</span>
    </span>
  );
}
