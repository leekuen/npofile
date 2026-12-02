"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

/** 引用本頁（LK-164）：引用句直接印在頁面上（看得到要複製的是什麼），旁邊一顆「複製引用」。
 * 剪貼簿被擋時退回選取文字、請人按 Ctrl+C（同 badge-embed 的 CodeRow） */
export function CiteCopy({ text }: { text: string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const textRef = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (state === "idle") return;
    const t = setTimeout(() => setState("idle"), 2000);
    return () => clearTimeout(t);
  }, [state]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setState("copied");
      return;
    } catch {
      // 剪貼簿權限被擋：選取文字再用舊做法複製；還是不行就留著選取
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
    <p className="text-xs leading-relaxed text-ink-600">
      引用本頁：<span ref={textRef} className="text-ink-800 [overflow-wrap:anywhere]">{text}</span>
      <button
        type="button"
        onClick={copy}
        className="ml-2 inline-flex min-h-11 items-center font-semibold text-brand-800 underline underline-offset-2 hover:text-brand-900 md:min-h-0"
        aria-live="polite"
      >
        <span key={state} className={state === "copied" ? "press-pop inline-block" : "inline-block"}>
          {state === "copied" ? "✓ 已複製" : state === "failed" ? "已選取，請按 Ctrl+C" : "複製引用"}
        </span>
      </button>
      {/* LK-180：其他格式（APA、捐款企業頁、整個資料庫）在引用與媒體頁 */}
      <Link
        href="/cite"
        className="flex min-h-11 w-fit items-center font-semibold text-brand-800 underline underline-offset-2 hover:text-brand-900 md:ml-3 md:inline-flex md:min-h-0"
      >
        更多引用格式
      </Link>
    </p>
  );
}
