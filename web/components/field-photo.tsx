import type { CSSProperties } from "react";

import { FIELD_PHOTOS } from "@/lib/field-about";
import { avatarColor } from "@/lib/org-avatar";

/** 幫我挑領域頁色帶的背景照片（LK-147）：放在 `heroBand`（深青墨、往兩側鋪滿）裡，照片只鋪內容寬、
 *  左右淡出接回深青墨——看起來是整版，又不會用 100vw 撐出橫向捲軸。
 *  手機：照片是色帶上方 3/5 的橫條（模式切換與「所有領域」後面），往下淡成純深青墨，標題與介紹落在深色上；
 *  橫條夠扁，posMobile 的上下位置才有作用（挑出主體那一段）；電腦：照片從左 30% 開始淡入，左邊放字的地方是純深色。
 *  照片檔已是黑白，這裡再疊一層領域色（soft-light），讓 8 個領域各帶一點自己的顏色。純裝飾，來源連結在右下角。 */
export function FieldPhoto({ code }: { code: string }) {
  const p = FIELD_PHOTOS[code];
  if (!p) return null;
  const style = {
    backgroundImage: `url(/fields/${code}.jpg)`,
    "--pos": p.pos,
    "--pos-m": p.posMobile,
  } as CSSProperties;
  return (
    <>
      <div
        aria-hidden
        className="pointer-events-none absolute inset-x-0 top-0 -z-10 h-3/5 overflow-hidden [mask-image:linear-gradient(to_bottom,#000_30%,transparent)] md:inset-y-0 md:right-0 md:left-[34%] md:h-auto md:[mask-image:linear-gradient(to_right,transparent,#000_45%,#000_85%,transparent)]"
      >
        <div className="absolute inset-0 bg-cover [background-position:var(--pos-m)] md:[background-position:var(--pos)]" style={style} />
        <div className="absolute inset-0 bg-brand-900/60 md:bg-brand-900/50" />
        <div className="absolute inset-0 mix-blend-soft-light opacity-35" style={{ backgroundColor: avatarColor(code) }} />
      </div>
      <a
        href={p.url}
        target="_blank"
        rel="noopener noreferrer"
        className="absolute right-0 bottom-1.5 text-[11px] text-white/45 hover:text-white/80"
      >
        照片：{p.credit}（CC0）
      </a>
    </>
  );
}
