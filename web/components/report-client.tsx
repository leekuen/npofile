"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { PopLabel } from "./button-feedback";

/**
 * 年度報告頁（LK-306）的互動小元件。數字與文字都在伺服器端輸出，這裡只管：
 * 黏頂列、複製／分享、前 10 名展開。JS 沒跑起來時頁面內容一樣完整。
 */


/** 寫剪貼簿：新的 API 不給用（權限、非安全網址）就退回舊做法；都失敗回 false */
async function copyText(s: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(s);
    return true;
  } catch {
    try {
      const ta = document.createElement("textarea");
      ta.value = s;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand("copy");
      ta.remove();
      return ok;
    } catch {
      return false;
    }
  }
}

const SECTIONS = [
  { id: "numbers", label: "數字" },
  { id: "top", label: "前 10 名" },
  { id: "purposes", label: "用途" },
  { id: "findings", label: "重點" },
  { id: "table", label: "數據表" },
] as const;

/** 主視覺捲到導覽列底下才出現的黏頂列：蓋在網站導覽列上、同高（做法同組織頁 LK-90）。放年度切換與區塊目錄 */
export function ReportStickyBar({ watchId, years, current }: { watchId: string; years: number[]; current: number }) {
  const [shown, setShown] = useState(false);
  const [navHeight, setNavHeight] = useState(0);
  const [active, setActive] = useState<string>("numbers");

  useEffect(() => {
    const target = document.getElementById(watchId);
    if (!target) return;
    const nav = document.querySelector<HTMLElement>("body header.sticky");
    let observer: IntersectionObserver | null = null;
    const watch = () => {
      const h = nav?.offsetHeight ?? 0;
      setNavHeight(h);
      observer?.disconnect();
      observer = new IntersectionObserver(
        ([entry]) => setShown(!entry.isIntersecting && entry.boundingClientRect.top < h),
        { rootMargin: `-${h}px 0px 0px 0px` },
      );
      observer.observe(target);
    };
    watch();
    window.addEventListener("resize", watch);
    return () => {
      window.removeEventListener("resize", watch);
      observer?.disconnect();
    };
  }, [watchId]);

  // 目前讀到哪一區：最後一個頂端已經捲過畫面 35% 高度的區塊
  useEffect(() => {
    let frame = 0;
    const update = () => {
      frame = 0;
      const line = window.innerHeight * 0.35;
      let cur: string = SECTIONS[0].id;
      for (const s of SECTIONS) {
        const el = document.getElementById(s.id);
        if (el && el.getBoundingClientRect().top <= line) cur = s.id;
      }
      setActive(cur);
    };
    const onScroll = () => {
      if (!frame) frame = requestAnimationFrame(update);
    };
    update();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      window.removeEventListener("scroll", onScroll);
      if (frame) cancelAnimationFrame(frame);
    };
  }, []);

  return (
    <div
      aria-hidden={!shown}
      inert={!shown}
      style={{ minHeight: navHeight }}
      className={`fixed inset-x-0 top-0 z-40 flex items-center border-b border-ink-200 bg-white/95 backdrop-blur transition-transform duration-200 ${
        shown ? "translate-y-0" : "-translate-y-full"
      }`}
    >
      <div className="mx-auto flex w-full max-w-6xl flex-col gap-1 px-4 py-1.5 sm:px-6 md:flex-row md:items-center md:justify-between md:gap-6">
        <nav aria-label="年度" className="-mx-1 flex gap-1.5 overflow-x-auto px-1 [scrollbar-width:none]">
          {years.map((y) => (
            <Link
              key={y}
              href={`/reports/${y}`}
              aria-current={y === current ? "page" : undefined}
              className={`inline-flex min-h-9 shrink-0 items-center rounded-full px-3 text-sm font-medium whitespace-nowrap tabular-nums ${
                y === current ? "bg-brand-800 text-white" : "text-ink-700 ring-1 ring-ink-200 hover:bg-brand-50"
              }`}
            >
              {y} 年
            </Link>
          ))}
        </nav>
        <nav aria-label="這一頁的區塊" className="flex gap-1 text-sm font-semibold">
          {SECTIONS.map((s) => (
            <a
              key={s.id}
              href={`#${s.id}`}
              className={`inline-flex min-h-9 items-center border-b-2 px-2 ${
                active === s.id ? "border-brand-600 text-brand-800" : "border-transparent text-ink-600 hover:text-ink-900"
              }`}
            >
              {s.label}
            </a>
          ))}
        </nav>
      </div>
    </div>
  );
}

/** 一句重點的「複製＋出處」與「分享」。分享優先叫手機的系統分享選單；沒有就複製連結 */
export function QuoteActions({ text, cite, url }: { text: string; cite: string; url: string }) {
  const [done, setDone] = useState<"" | "copied" | "linked" | "failed">("");

  async function copy(s: string, kind: "copied" | "linked") {
    setDone((await copyText(s)) ? kind : "failed");
    setTimeout(() => setDone(""), 2500);
  }

  async function share() {
    if (navigator.share) {
      try {
        await navigator.share({ text: `${text}（${cite}）`, url });
        return;
      } catch {
        return; // 使用者取消分享
      }
    }
    await copy(url, "linked");
  }

  const btn =
    "inline-flex min-h-11 flex-1 items-center justify-center rounded-lg bg-brand-50 px-3 text-sm font-bold text-brand-800 hover:bg-brand-100 md:min-h-9 md:flex-none";
  return (
    <div className="mt-3 flex gap-2">
      <button type="button" className={btn} onClick={() => copy(`${text}（${cite}）`, "copied")}>
        <PopLabel pop={done === "copied"}>{done === "copied" ? "✓ 已複製" : done === "failed" ? "請長按文字複製" : "複製＋出處"}</PopLabel>
      </button>
      <button type="button" className={btn} onClick={share}>
        <PopLabel pop={done === "linked"}>{done === "linked" ? "✓ 已複製連結" : "分享"}</PopLabel>
      </button>
      <span role="status" className="sr-only">
        {done === "copied" ? "已複製這句與出處" : done === "linked" ? "已複製連結" : done === "failed" ? "瀏覽器不讓複製，請長按文字自己複製" : ""}
      </span>
    </div>
  );
}

/** 手機底部固定的「分享這份報告」 */
export function ShareReportBar({ title, url }: { title: string; url: string }) {
  const [copied, setCopied] = useState(false);
  async function share() {
    if (navigator.share) {
      try {
        await navigator.share({ title, url });
      } catch {
        /* 使用者取消 */
      }
      return;
    }
    if (await copyText(url)) {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  }
  return (
    <div className="fixed inset-x-0 bottom-0 z-30 bg-gradient-to-t from-ink-50 via-ink-50/90 to-transparent px-4 pt-4 pb-[max(0.75rem,env(safe-area-inset-bottom))] md:hidden">
      <button
        type="button"
        onClick={share}
        className="flex min-h-12 w-full items-center justify-center gap-2 rounded-2xl bg-brand-900 text-[0.9375rem] font-extrabold text-white shadow-lg"
      >
        <PopLabel pop={copied}>{copied ? "✓ 已複製報告連結" : "分享這份報告"}</PopLabel>
      </button>
    </div>
  );
}

/** 手機前 10 名先給 5 名：按了才展開 6–10 名（電腦版一直全開，由 CSS 控制） */
export function RankMore({ listId }: { listId: string }) {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    document.getElementById(listId)?.setAttribute("data-expanded", String(open));
  }, [listId, open]);
  return (
    <button
      type="button"
      aria-expanded={open}
      aria-controls={listId}
      onClick={() => setOpen((v) => !v)}
      className="flex min-h-11 w-full items-center justify-center gap-1 text-sm font-bold text-brand-700 md:hidden"
    >
      {open ? "收起" : "看第 6–10 名"}
      <span aria-hidden className={`transition-transform ${open ? "rotate-180" : ""}`}>
        ▾
      </span>
    </button>
  );
}
