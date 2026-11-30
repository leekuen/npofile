"use client";

import Link from "next/link";
import { useEffect, useId, useRef, useState } from "react";

import { PENALTY_LEVEL_STYLE, PENALTY_LEVELS, PENALTY_LEVELS_HREF, type PenaltyLevel } from "@/lib/penalty-levels";

/** 等級標籤＋小問號（LK-57）：手機點、電腦點或滑過都打開白話說明，最後連到裁罰分級說明頁 */
export function PenaltyLevelTag({ level, help = true }: { level: PenaltyLevel; help?: boolean }) {
  const info = PENALTY_LEVELS[level];
  return (
    <span className="inline-flex items-center gap-1">
      <span
        className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-semibold whitespace-nowrap ring-1 ring-inset ${PENALTY_LEVEL_STYLE[level]}`}
      >
        <span className="sr-only">裁罰等級：</span>
        {info.label}
      </span>
      {help && <PenaltyLevelHelp level={level} />}
    </span>
  );
}

export function PenaltyLevelHelp({ level }: { level: PenaltyLevel }) {
  const info = PENALTY_LEVELS[level];
  const [open, setOpen] = useState(false);
  const pinned = useRef(false); // 點開的要再點一次或點外面才關；滑過打開的，滑走就關
  const box = useRef<HTMLSpanElement>(null);
  const id = useId();

  useEffect(() => {
    if (!open) return;
    const away = (e: PointerEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) close();
    };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && close();
    document.addEventListener("pointerdown", away);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("pointerdown", away);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);

  function close() {
    pinned.current = false;
    setOpen(false);
  }

  return (
    <span
      ref={box}
      className="relative inline-flex"
      onPointerEnter={(e) => e.pointerType === "mouse" && setOpen(true)}
      onPointerLeave={(e) => e.pointerType === "mouse" && !pinned.current && setOpen(false)}
    >
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        aria-label={`「${info.label}」是什麼意思`}
        onClick={() => {
          if (open && pinned.current) return close();
          pinned.current = true;
          setOpen(true);
        }}
        // 點擊範圍比看到的圓圈大（手機好按）；LK-101：手機再撐到 44×44，md 以上還原原本 32
        className="-m-2 inline-flex h-8 w-8 min-h-[44px] min-w-[44px] items-center justify-center rounded-full text-ink-500 hover:text-brand-800 focus-visible:outline-2 focus-visible:outline-brand-600 md:min-h-0 md:min-w-0"
      >
        <span aria-hidden className="inline-flex h-4 w-4 items-center justify-center rounded-full border border-current text-xs leading-none font-bold md:text-[0.65rem]">
          ?
        </span>
      </button>
      {open && (
        // 外層的 pt-1 是圖示和說明框之間的空隙：算在框裡，滑鼠移過去點「完整說明」時不會先關掉
        <span id={id} role="note" className="absolute top-full -left-12 z-30 block w-64 max-w-[calc(100vw-2rem)] pt-1">
          <span className="block rounded-lg bg-white p-3 text-left text-sm font-normal leading-relaxed text-ink-800 shadow-lg ring-1 ring-ink-200">
            <span className="block font-semibold text-ink-900">{info.label}</span>
            <span className="mt-1 block">{info.tip}</span>
            <Link
              href={PENALTY_LEVELS_HREF}
              className="mt-2 inline-block text-brand-800 underline underline-offset-2 hover:text-brand-950"
            >
              完整說明
            </Link>
          </span>
        </span>
      )}
    </span>
  );
}
