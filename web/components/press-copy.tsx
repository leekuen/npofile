"use client";

import { useEffect, useRef, useState } from "react";

import { gaEvent } from "@/lib/ga";

/** 新聞室「標準簡介」的複製鈕（LK-189）：做法同 CiteCopy，剪貼簿被擋時退回選取文字 */
export function PressCopy({ text }: { text: string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const textRef = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (state === "idle") return;
    const t = setTimeout(() => setState("idle"), 2000);
    return () => clearTimeout(t);
  }, [state]);

  async function copy() {
    gaEvent("share", { method: "copy_press", content_type: "press" }); // LK-208
    try {
      await navigator.clipboard.writeText(text);
      setState("copied");
      return;
    } catch {
      // 剪貼簿權限被擋：選取文字再用舊做法複製
    }
    const el = textRef.current;
    const sel = window.getSelection();
    if (el && sel) {
      const range = document.createRange();
      range.selectNodeContents(el);
      sel.removeAllRanges();
      sel.addRange(range);
    }
    setState(document.execCommand?.("copy") ? "copied" : "failed");
  }

  return (
    <div className="space-y-2">
      <p ref={textRef} className="leading-relaxed text-ink-800">
        {text}
      </p>
      <button
        type="button"
        onClick={copy}
        aria-live="polite"
        className="inline-flex min-h-11 items-center font-semibold text-brand-800 underline underline-offset-2 hover:text-brand-900 md:min-h-0"
      >
        <span key={state} className={state === "copied" ? "press-pop inline-block" : "inline-block"}>
          {state === "copied" ? "✓ 已複製" : state === "failed" ? "已選取，請按 Ctrl+C" : "複製簡介"}
        </span>
      </button>
    </div>
  );
}
