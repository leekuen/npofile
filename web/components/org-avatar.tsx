"use client";

import { useEffect, useRef, useState } from "react";

import { avatarColor, avatarLetter } from "@/lib/org-avatar";

/**
 * 組織頭像（LK-72／LK-68 共用）：有 Logo（logoUrl）就顯示 Logo，沒有或載入失敗就顯示本站產生的字母章——
 * 圓角方塊＋組織簡稱第一個字，底色依 LK-09 大類領域（field，例 "welfare"；沒分類用灰色）。
 * 官網標誌多半是橫的（圖案＋名稱）：Logo 固定高度 size、寬度隨圖，最寬 maxLogoWidth（預設 size 的 3 倍）。
 * slot：列表用，給一個固定寬的格子（例 56），Logo 與字母章都靠左放在裡面，每一列名稱起點一樣。
 * 純裝飾：名稱一定寫在旁邊，所以對螢幕閱讀器隱藏。尺寸：組織頁頂端 56、列表 32（slot 56）。
 */
export function OrgAvatar({
  name,
  field,
  logoUrl,
  logoWidth,
  logoHeight,
  size = 32,
  maxLogoWidth,
  slot,
  className = "",
}: {
  name: string;
  field?: string | null;
  logoUrl?: string | null;
  /** Logo 縮圖的原始寬高（後端給的），先佔好位置、不跳版 */
  logoWidth?: number;
  logoHeight?: number;
  size?: number;
  maxLogoWidth?: number;
  slot?: number;
  className?: string;
}) {
  const [broken, setBroken] = useState(false);
  const img = useRef<HTMLImageElement>(null);
  // 伺服器算繪的 <img> 可能在 React 接手前就已經載入失敗，onError 不會再觸發：接手時補查一次
  useEffect(() => {
    const el = img.current;
    if (el && el.complete && el.naturalWidth === 0) setBroken(true);
  }, [logoUrl]);
  const radius = Math.round(size * 0.22);

  const body =
    logoUrl && !broken ? (
      // 外部官網的圖，網域不固定，不走 next/image
      // eslint-disable-next-line @next/next/no-img-element
      <img
        ref={img}
        src={logoUrl}
        alt=""
        aria-hidden
        width={logoWidth}
        height={logoHeight}
        loading="lazy"
        decoding="async"
        onError={() => setBroken(true)}
        style={{
          height: size,
          width: slot ?? "auto",
          maxWidth: slot ?? maxLogoWidth ?? size * 3,
          borderRadius: radius,
          padding: Math.max(2, Math.round(size * 0.08)),
        }}
        className={`shrink-0 border border-ink-200 bg-white object-contain ${slot ? "object-left" : ""} ${slot ? "" : className}`}
      />
    ) : (
      <span
        aria-hidden
        style={{ width: size, height: size, borderRadius: radius, backgroundColor: avatarColor(field), fontSize: Math.round(size * 0.5) }}
        className={`inline-flex shrink-0 items-center justify-center leading-none font-bold text-white select-none ${slot ? "" : className}`}
      >
        {avatarLetter(name)}
      </span>
    );

  if (!slot) return body;
  return (
    <span aria-hidden style={{ width: slot }} className={`flex shrink-0 ${className}`}>
      {body}
    </span>
  );
}
