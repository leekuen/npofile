"use client";

import { useEffect, useRef, useState } from "react";

import { avatarColor, avatarLetter } from "@/lib/org-avatar";

/**
 * 組織頭像（LK-72／LK-68 共用）：有 Logo（logoUrl）就顯示 Logo，沒有或載入失敗（下架的回 404）就顯示本站產生的字母章——
 * 圓角方塊＋組織簡稱第一個字，底色依 LK-09 大類領域（field，例 "welfare"；沒分類用灰色）。
 * 純裝飾：名稱一定寫在旁邊，所以對螢幕閱讀器隱藏。
 *
 * - variant="header"（組織頁標題左邊）：高 56；官網標誌多半是橫的（圖案＋名稱），Logo 寬度隨圖、最寬 168。
 * - variant="row"（列表名稱那一行）：手機 48×24、sm 以上 64×32 的格子，Logo 與字母章都靠左放，
 *   每一列名稱起點一樣；sm 以上 -my-1 不把那一行撐高。
 * - variant="pick"（推薦卡頂帶上，LK-78）：64×64 方塊，白底白框壓在頂帶邊上；Logo 置中。
 * - variant="chip"（領域方塊上疊在一起的小頭像，LK-78）：32×32，白框。
 * - variant="card"（搜尋結果列表左邊那一欄，LK-76 參照 Candid）：手機 48×48、sm 以上 96×56 的格子，Logo 置中，
 *   字母章固定方塊，每一列名稱起點一樣。
 */
export function OrgAvatar({
  name,
  field,
  logoUrl,
  logoWidth,
  logoHeight,
  variant,
}: {
  name: string;
  field?: string | null;
  logoUrl?: string | null;
  /** Logo 縮圖的原始寬高（後端給的），先佔好位置、不跳版 */
  logoWidth?: number;
  logoHeight?: number;
  variant: "header" | "row" | "card" | "pick" | "chip";
}) {
  const [broken, setBroken] = useState(false);
  const img = useRef<HTMLImageElement>(null);
  // 伺服器算繪的 <img> 可能在 React 接手前就已經載入失敗，onError 不會再觸發：接手時補查一次
  useEffect(() => {
    const el = img.current;
    if (el && el.complete && el.naturalWidth === 0) setBroken(true);
  }, [logoUrl]);
  const row = variant === "row";
  const card = variant === "card";
  const pick = variant === "pick";
  const chip = variant === "chip";

  const body =
    logoUrl && !broken ? (
      // eslint-disable-next-line @next/next/no-img-element -- 後端給的小縮圖（最長邊 256px），不走 next/image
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
        className={`shrink-0 border border-ink-200 bg-white object-contain ${
          pick
            ? "size-16 rounded-2xl p-1.5 shadow-sm ring-4 ring-white"
            : chip
              ? "size-8 rounded-lg p-0.5 ring-2 ring-white"
              : row
            ? "h-6 w-12 rounded-md p-0.5 object-left sm:h-8 sm:w-16"
            : card
              ? "size-12 rounded-xl p-1 sm:h-14 sm:w-24"
              : "h-14 w-auto max-w-[10.5rem] rounded-xl p-1"
        }`}
      />
    ) : (
      <span
        aria-hidden
        style={{ backgroundColor: avatarColor(field) }}
        className={`inline-flex shrink-0 items-center justify-center leading-none font-bold text-white select-none ${
          pick
            ? "size-16 rounded-2xl text-[30px] shadow-sm ring-4 ring-white"
            : chip
              ? "size-8 rounded-lg text-sm ring-2 ring-white"
              : row
            ? "size-6 rounded-md text-xs sm:size-8 sm:text-base"
            : card
              ? "size-12 rounded-xl text-2xl sm:size-14 sm:text-[28px]"
              : "size-14 rounded-xl text-[28px]"
        }`}
      >
        {avatarLetter(name)}
      </span>
    );

  if (card) {
    return (
      <span aria-hidden className="flex w-12 shrink-0 justify-center sm:w-24">
        {body}
      </span>
    );
  }
  if (!row) return body;
  return (
    <span aria-hidden className="flex w-12 shrink-0 sm:-my-1 sm:w-16">
      {body}
    </span>
  );
}
