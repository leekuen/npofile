"use client";

import { useEffect, useState } from "react";

import { OrgAvatar } from "./org-avatar";
import { LevelBadge } from "./ui";

/**
 * 組織頁捲動時的固定頂列（LK-90，參照 Charity Navigator 往下捲後的深色條）。
 * 頁首（watchId 那一塊）整個捲到導覽列底下才滑出，蓋在網站導覽列上、高度跟導覽列一樣，
 * 所以錨點跳轉被遮住的範圍和原本只有導覽列時相同。捲回頁首就收起。
 * 右側有官網就給官網連結（手機不放）。原本的發票捐贈碼複製鈕 LK-105 拿掉：捐贈碼是結帳時說出或掃描用的，
 * 複製到剪貼簿派不上用場；碼本身仍在右欄基本資料。
 */
export function OrgStickyBar({
  watchId,
  name,
  field,
  logoUrl,
  logoWidth,
  logoHeight,
  level,
  website,
}: {
  watchId: string;
  name: string;
  field?: string | null;
  logoUrl?: string | null;
  logoWidth?: number;
  logoHeight?: number;
  level: number;
  website?: string | null;
}) {
  const [shown, setShown] = useState(false);
  const [navHeight, setNavHeight] = useState(0);

  useEffect(() => {
    const target = document.getElementById(watchId);
    if (!target) return;
    const nav = document.querySelector<HTMLElement>("body header.sticky");
    let observer: IntersectionObserver | null = null;

    const watch = () => {
      const h = nav?.offsetHeight ?? 0;
      setNavHeight(h);
      observer?.disconnect();
      // 頁首的底邊捲過導覽列底邊 → 出現；只看「在上面離開」，頁首在畫面下方時不算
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

  return (
    <div
      aria-hidden={!shown}
      inert={!shown}
      style={{ minHeight: navHeight || undefined }}
      className={`fixed inset-x-0 top-0 z-40 flex items-center bg-brand-900 text-white shadow-lg transition-[translate,visibility] duration-200 ease-out ${
        shown ? "visible translate-y-0" : "invisible -translate-y-full"
      }`}
    >
      <div className="mx-auto flex w-full max-w-6xl flex-wrap items-center gap-x-3 gap-y-1.5 px-4 py-2 sm:flex-nowrap sm:px-6">
        <div className="flex min-w-0 flex-[1_1_12rem] items-center gap-2.5">
          <span className="hidden sm:contents">
            <OrgAvatar
              name={name}
              field={field}
              logoUrl={logoUrl}
              logoWidth={logoWidth}
              logoHeight={logoHeight}
              variant="chip"
            />
          </span>
          <p className="min-w-0 truncate font-display font-bold sm:text-lg" title={name}>
            {name}
          </p>
          <LevelBadge level={level} />
        </div>
        {website ? (
          <a
            href={website}
            target="_blank"
            rel="noopener noreferrer"
            className="hidden min-h-11 shrink-0 items-center rounded-lg px-3 text-sm font-medium text-white underline underline-offset-4 hover:bg-white/10 sm:inline-flex"
          >
            官方網站<span aria-hidden>&nbsp;↗</span>
            <span className="sr-only">（另開新分頁）</span>
          </a>
        ) : null}
      </div>
    </div>
  );
}
