"use client";

import { useEffect, useRef, useState, useSyncExternalStore } from "react";

import { gaEvent } from "@/lib/ga";

import { type CiteTemplate, citeTemplates, taipeiToday } from "@/lib/cite";

/** 「引用與媒體」頁的引用範本（LK-180）：每種格式一行字＋一顆「複製」。
 * 擷取日期＝按複製當天，所以在瀏覽器端才算（頁面可能被快取，伺服器端的日期會過期）；剪貼簿被擋時退回選取文字（同 CiteCopy） */
export function CiteTemplates({ siteUrl }: { siteUrl: string }) {
  // 伺服器端與水合前先用「今天」的字樣佔位；進瀏覽器後換成真正的日期
  const today = useSyncExternalStore(
    noopSubscribe,
    () => dayKey(),
    () => "",
  );
  const [y, m, d] = today ? today.split("-").map(Number) : [0, 0, 0];
  const templates = citeTemplates(siteUrl, today ? { y, m, d } : { y: 0, m: 0, d: 0 });

  return (
    <div className="space-y-4">
      {templates.map((t) => (
        <TemplateCard key={t.key} t={t} ready={!!today} />
      ))}
    </div>
  );
}

function dayKey(): string {
  const { y, m, d } = taipeiToday();
  return `${y}-${m}-${d}`;
}

function noopSubscribe() {
  return () => {};
}

function TemplateCard({ t, ready }: { t: CiteTemplate; ready: boolean }) {
  // 還沒拿到日期時（伺服器端輸出）顯示「<今天日期>」，不顯示 0 年 0 月
  const show = (text: string) => (ready ? text : text.replace("0 年 0 月 0 日", "<今天日期>"));
  return (
    <section aria-label={t.title} className="surface space-y-3 p-4 sm:p-5">
      <h3 className="font-display text-lg font-bold text-ink-900">{t.title}</h3>
      <FormatRow label="中文" text={show(t.zh)} disabled={!ready} />
    </section>
  );
}

function FormatRow({ label, text, disabled }: { label: string; text: string; disabled: boolean }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const textRef = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (state === "idle") return;
    const t = setTimeout(() => setState("idle"), 2000);
    return () => clearTimeout(t);
  }, [state]);

  async function copy() {
    gaEvent("share", { method: "copy_citation", content_type: "citation_template" }); // LK-208
    try {
      await navigator.clipboard.writeText(text);
      setState("copied");
      return;
    } catch {
      // 剪貼簿權限被擋：選取文字再用舊做法複製；還是不行就留著選取，讓人自己按 Ctrl+C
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
    <div>
      <p className="text-sm font-medium text-ink-900">{label}</p>
      <div className="mt-1.5 flex flex-col gap-2 sm:flex-row sm:items-stretch">
        <p
          ref={textRef}
          className="min-w-0 flex-1 rounded-lg bg-ink-50 px-3 py-2 text-sm leading-6 text-ink-800 ring-1 ring-ink-200 [overflow-wrap:anywhere]"
        >
          {text}
        </p>
        <button
          type="button"
          onClick={copy}
          disabled={disabled}
          className="min-h-11 shrink-0 rounded-lg bg-brand-400 px-4 text-sm font-medium text-brand-900 hover:bg-brand-300 disabled:opacity-50"
          aria-live="polite"
        >
          <span key={state} className={`inline-block ${state === "copied" ? "press-pop" : ""}`}>
            {state === "copied" ? "✓ 已複製" : state === "failed" ? "已選取，請按 Ctrl+C" : "複製"}
          </span>
        </button>
      </div>
    </div>
  );
}
