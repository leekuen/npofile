"use client";

import { useEffect, useRef, useState } from "react";

import { avatarColor, avatarLetter } from "@/lib/org-avatar";

/**
 * 組織頭像（LK-72／LK-68 共用）：有 Logo（logoUrl）就顯示 Logo，沒有或載入失敗就顯示本站產生的字母章——
 * 圓角方塊＋組織簡稱第一個字，底色依 LK-09 大類領域（field，例 "welfare"；沒分類用灰色）。
 * 純裝飾：名稱一定寫在旁邊，所以對螢幕閱讀器隱藏。尺寸：組織頁頂端 56、列表 32。
 */
export function OrgAvatar({
  name,
  field,
  logoUrl,
  size = 32,
  className = "",
}: {
  name: string;
  field?: string | null;
  logoUrl?: string | null;
  size?: number;
  className?: string;
}) {
  const [broken, setBroken] = useState(false);
  const img = useRef<HTMLImageElement>(null);
  // 伺服器算繪的 <img> 可能在 React 接手前就已經載入失敗，onError 不會再觸發：接手時補查一次
  useEffect(() => {
    const el = img.current;
    if (el && el.complete && el.naturalWidth === 0) setBroken(true);
  }, [logoUrl]);
  const box = { width: size, height: size, borderRadius: Math.round(size * 0.22) };

  if (logoUrl && !broken) {
    return (
      // 外部官網的圖，網域不固定，不走 next/image
      // eslint-disable-next-line @next/next/no-img-element
      <img
        ref={img}
        src={logoUrl}
        alt=""
        aria-hidden
        loading="lazy"
        referrerPolicy="no-referrer"
        onError={() => setBroken(true)}
        style={{ ...box, padding: Math.max(2, Math.round(size * 0.08)) }}
        className={`shrink-0 bg-white object-contain ring-1 ring-ink-200 ${className}`}
      />
    );
  }

  return (
    <span
      aria-hidden
      style={{ ...box, backgroundColor: avatarColor(field), fontSize: Math.round(size * 0.5) }}
      className={`inline-flex shrink-0 items-center justify-center leading-none font-bold text-white select-none ${className}`}
    >
      {avatarLetter(name)}
    </span>
  );
}
