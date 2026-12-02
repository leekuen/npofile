import Link from "next/link";
import type { ComponentProps, CSSProperties, ReactNode } from "react";

import { isExternalHref, isSafeHref } from "@/lib/safe-url";
import type { OrgStatus } from "@/lib/types";

/** LK-50：一組東西依序出現時，第 i 個晚一點（搭配 className="stagger animate-rise"） */
export function order(i: number): CSSProperties {
  return { "--i": i } as CSSProperties;
}

/** 全站唯一的文字連結長相：連結色＋底線。外部網址自動開新分頁。
 *  不是 http(s)、mailto、tel 或站內路徑的網址（例：javascript:）只顯示文字、不給連結（LK-154）。 */
export function TextLink({ href, children, className = "", ...rest }: ComponentProps<typeof Link>) {
  if (typeof href === "string" && !isSafeHref(href)) return <span className={className}>{children}</span>;
  const external = typeof href === "string" && isExternalHref(href);
  const cls = `text-brand-800 underline underline-offset-2 hover:text-brand-950 ${className}`;
  if (external) {
    return (
      <a href={href} target="_blank" rel="noopener noreferrer" className={cls}>
        {children}
        <span className="sr-only">（另開新視窗）</span>
      </a>
    );
  }
  return (
    <Link href={href} className={cls} {...rest}>
      {children}
    </Link>
  );
}

const STATUS_STYLE: Record<OrgStatus, string> = {
  active: "bg-emerald-50 text-emerald-800 ring-emerald-600/30",
  cancelled: "bg-ink-100 text-ink-700 ring-ink-500/30",
  revoked: "bg-ink-100 text-ink-700 ring-ink-500/30",
  closed: "bg-amber-50 text-amber-900 ring-amber-600/30",
};

export function StatusBadge({ status, label }: { status: OrgStatus; label: string }) {
  return (
    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${STATUS_STYLE[status]}`}>
      {label}
    </span>
  );
}

/** 直接顯示的裁罰筆數怎麼寫（LK-57）：近 5 年的一般＋任何時期的重大，所以有重大時另外講出來 */
export function penaltyCountText(count: number, major: number) {
  if (major <= 0) return `近 5 年 ${count} 筆`;
  return major >= count ? `重大 ${major} 筆` : `${count} 筆，含重大 ${major} 筆`;
}

/** 列表的裁罰徽章（LK-57）：只數直接顯示的；有重大的多一個實心「重大」標籤 */
export function PenaltyBadge({ count, major = 0, short = false }: { count: number; major?: number; short?: boolean }) {
  if (count <= 0) return null;
  return (
    <span className="inline-flex items-center gap-1.5 text-xs font-semibold whitespace-nowrap text-red-700">
      {major > 0 ? (
        <span className="rounded-full bg-red-700 px-1.5 py-px text-white">重大</span>
      ) : (
        <span aria-hidden className="h-2 w-2 rounded-full bg-red-600" />
      )}
      {short ? (
        <>
          <span className="sr-only">受裁罰 </span>
          {count} 筆
        </>
      ) : (
        <>受裁罰 {penaltyCountText(count, major)}</>
      )}
    </span>
  );
}

/** 揭露層級（LK-35；跟後端 orgs/scoring.py 的 LEVEL_MEDALS／LEVEL_NAMES 同一套）：
 * 給人看的是獎牌名稱，副標是這一級代表什麼。沒到銅級的獎牌寫「資料不足」（LK-158：原本「未分級」配獎牌容易被讀成負評） */
export const LEVEL_MEDALS = ["資料不足", "銅", "銀", "金", "鑽石"] as const;
export const LEVEL_NAMES = ["資料不足", "身分可查", "活動可查", "財務可查", "長期可查"] as const;
export const MAX_LEVEL = 4;

const MEDAL_STYLES = [
  "bg-ink-50 text-ink-500 ring-ink-200",
  "bg-orange-100 text-orange-900 ring-orange-300",
  "bg-zinc-100 text-zinc-800 ring-zinc-400",
  "bg-amber-100 text-amber-900 ring-amber-400",
  "bg-sky-100 text-sky-900 ring-sky-400",
];

function clampLevel(level: number) {
  return Math.max(0, Math.min(MAX_LEVEL, level));
}

export function levelMedal(level: number) {
  return LEVEL_MEDALS[clampLevel(level)];
}

export function levelName(level: number) {
  return LEVEL_NAMES[clampLevel(level)];
}

/** 獎牌旁的副標：沒到銅級時獎牌本身已寫「資料不足」，副標改寫「還沒到銅級」，不重複同一個詞（LK-158） */
export function levelCaption(level: number) {
  const n = clampLevel(level);
  return n === 0 ? "還沒到銅級" : LEVEL_NAMES[n];
}

/** 滑過徽章的提示 */
function levelTitle(n: number) {
  return `揭露層級：${levelMedal(n)}（${levelCaption(n)}）`;
}

/** 揭露層級徽章：獎牌名稱（顏色只是輔助，一定有字）；大尺寸再寫這一級代表什麼。只代表公開了多少，不做好壞評等 */
export function LevelBadge({ level, size = "sm" }: { level: number; size?: "sm" | "lg" | "xl" }) {
  const lg = size === "lg";
  const n = clampLevel(level);
  // xl：組織頁層級卡的大獎牌（LK-90），只有圓形獎牌與名稱；層名由卡片自己寫
  if (size === "xl") {
    return (
      <span
        className={`inline-flex size-20 shrink-0 items-center justify-center rounded-full font-display font-extrabold ring-2 ${MEDAL_STYLES[n]} ${n >= 3 ? "medal-sheen" : ""} ${
          n === 0 ? "text-center text-xl leading-tight" : "text-4xl"
        }`}
        title={levelTitle(n)}
      >
        <span className="sr-only">揭露層級 </span>
        {/* 「資料不足」四個字一行放不進圓牌，拆兩行維持原本字級（手機層級卡縮 0.6 倍時才讀得到） */}
        {n === 0 ? (
          <span>
            資料
            <br />
            不足
          </span>
        ) : (
          levelMedal(n)
        )}
      </span>
    );
  }
  return (
    <span className={`inline-flex shrink-0 items-center ${lg ? "gap-2" : ""}`} title={levelTitle(n)}>
      <span
        className={`inline-flex items-center justify-center whitespace-nowrap rounded-full font-semibold ring-1 ${MEDAL_STYLES[n]} ${n >= 3 ? "medal-sheen" : ""} ${
          lg ? "px-3 py-1 text-base" : "min-w-10 px-1.5 py-0.5 text-xs"
        }`}
      >
        <span className="sr-only">揭露層級 </span>
        {levelMedal(n)}
      </span>
      {lg && <span className="text-sm text-ink-700">{levelCaption(n)}</span>}
    </span>
  );
}

/** 揭露層級的四格進度（LK-50）：達到的格子依序亮起來；字在徽章上已經寫了，這裡只給眼睛看 */
export function LevelProgress({ level, className = "mt-3" }: { level: number; className?: string }) {
  return (
    <div aria-hidden className={`grid grid-cols-4 gap-1 ${className}`}>
      {[1, 2, 3, 4].map((n) => (
        <span key={n} className="h-1.5 overflow-hidden rounded-full bg-brand-100">
          {n <= level && (
            <span
              style={{ animationDelay: `${0.2 + n * 0.15}s` }}
              className="animate-grow-x block h-full origin-left rounded-full bg-gradient-to-r from-brand-400 to-brand-500"
            />
          )}
        </span>
      ))}
    </div>
  );
}

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`surface p-4 sm:p-5 ${className}`}>{children}</div>;
}

/** 頁面頂端：麵包屑（選用）＋大標＋一句說明（選用）＋右側區塊（選用）。全站頁首長同一個樣子。 */
export function PageHeader({
  crumbs,
  title,
  description,
  aside,
  leading,
  children,
}: {
  crumbs?: { href?: string; label: string }[];
  title: ReactNode;
  /** 標題左邊的圖像（組織頁的 Logo／字母章，LK-72） */
  leading?: ReactNode;
  description?: ReactNode;
  aside?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <header className="space-y-3">
      {crumbs && crumbs.length > 0 && (
        <nav aria-label="位置" className="flex flex-wrap items-center gap-x-1.5 text-sm text-ink-600">
          {crumbs.map((c, i) => (
            <span key={`${c.label}-${i}`} className="inline-flex items-center gap-x-1.5">
              {i > 0 && (
                <span aria-hidden className="text-ink-400">
                  /
                </span>
              )}
              {c.href ? (
                <Link href={c.href} className="inline-flex min-h-[44px] items-center rounded text-ink-600 underline-offset-2 hover:text-brand-800 hover:underline md:min-h-0">
                  {c.label}
                </Link>
              ) : (
                <span>{c.label}</span>
              )}
            </span>
          ))}
        </nav>
      )}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0 flex-1 space-y-2">
          {leading ? (
            // 橫式標誌加上長名稱在手機放不下：名稱不到 12rem 寬就換到圖的下一行（LK-68）
            <div className="flex flex-wrap items-center gap-x-3 gap-y-2 sm:gap-x-4">
              {leading}
              <h1 className="min-w-0 flex-[1_1_12rem] font-display text-2xl font-extrabold text-balance break-words text-ink-900 sm:text-[2rem] sm:leading-tight">
                {title}
              </h1>
            </div>
          ) : (
            <h1 className="font-display text-2xl font-extrabold text-balance break-words text-ink-900 sm:text-[2rem] sm:leading-tight">
              {title}
            </h1>
          )}
          {description && <div className="max-w-2xl text-ink-700">{description}</div>}
          {children}
        </div>
        {aside}
      </div>
    </header>
  );
}

/** 數字格：上面小字標籤、下面大數字。tone="alert" 用在裁罰這種要被注意的數字。 */
export function Stat({
  label,
  value,
  tone = "default",
  className = "",
}: {
  label: ReactNode;
  value: ReactNode;
  tone?: "default" | "alert";
  className?: string;
}) {
  return (
    <div className={`surface px-4 py-3 ${className}`}>
      <dt className="text-xs text-ink-600">{label}</dt>
      <dd
        className={`mt-1 font-num text-lg font-semibold tabular-nums sm:text-xl ${tone === "alert" ? "text-red-700" : "text-ink-900"}`}
      >
        {value}
      </dd>
    </div>
  );
}

/** 區塊標題（h2）：全站同一個字級與間距 */
export function SectionHeading({ id, children, className = "" }: { id?: string; children: ReactNode; className?: string }) {
  return (
    <h2 id={id} className={`font-display text-xl font-bold text-ink-900 ${className}`}>
      {children}
    </h2>
  );
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-2xl border border-dashed border-ink-300 bg-white/60 px-4 py-10 text-center">
      <p className="font-medium text-ink-800">{title}</p>
      {children && <div className="mt-1 text-sm text-ink-600">{children}</div>}
    </div>
  );
}

export function ErrorBox({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div role="alert" className="rounded-2xl border border-red-300 bg-red-50 px-4 py-4 text-red-900">
      <p className="font-semibold">
        <span aria-hidden>⚠ </span>
        {title}
      </p>
      {children && <div className="mt-1 text-sm">{children}</div>}
    </div>
  );
}

/** 骨架：淺灰底，一道玻璃青的光掃過（LK-130；動畫在 globals.css 的 .skeleton-shine） */
export function Skeleton({ className = "" }: { className?: string }) {
  return <div className={`skeleton-shine rounded bg-ink-200 ${className}`} aria-hidden />;
}

const FOLDER_PATH = "M9 0h22l8 9h38a9 9 0 0 1 9 9v49a9 9 0 0 1-9 9H9a9 9 0 0 1-9-9V9a9 9 0 0 1 9-9z";

/** 清單骨架上方的小提示：玻璃青小資料夾＋載入中（LK-130） */
export function LoadingHint() {
  return (
    <p role="status" className="flex items-center gap-2 text-sm text-ink-600">
      <svg viewBox="0 0 86 76" className="loader-bob h-4 w-5" aria-hidden>
        <path d={FOLDER_PATH} fill="var(--color-brand-400)" fillOpacity={0.85} />
      </svg>
      <span className="loader-dots">載入中</span>
    </p>
  );
}

/** 整頁在等資料時：資料夾打開、紙張探出來（LK-130「翻檔案」；動畫在 globals.css 的 .loader-*） */
export function PageLoader() {
  return (
    <div role="status" className="flex min-h-[50vh] flex-col items-center justify-center gap-4 py-16" aria-busy>
      <svg viewBox="0 0 96 96" className="h-24 w-24 overflow-visible" aria-hidden>
        <path
          fill="var(--color-brand-900)"
          d="M14 18h18l7 8h37a6 6 0 0 1 6 6v40a6 6 0 0 1-6 6H14a6 6 0 0 1-6-6V24a6 6 0 0 1 6-6z"
        />
        <rect className="loader-sheet" x="18" y="30" width="54" height="40" rx="3" />
        <rect className="loader-sheet" style={{ animationDelay: "150ms" }} x="24" y="34" width="54" height="40" rx="3" />
        <rect className="loader-sheet" style={{ animationDelay: "300ms" }} x="30" y="38" width="50" height="38" rx="3" />
        <path
          className="loader-flap"
          fill="var(--color-brand-400)"
          fillOpacity={0.9}
          d="M8 46h76a6 6 0 0 1 6 6v20a6 6 0 0 1-6 6H14a6 6 0 0 1-6-6z"
        />
      </svg>
      <p className="loader-dots text-sm tracking-widest text-ink-600">正在翻檔案</p>
    </div>
  );
}

export function SourceNote({ name, url }: { name: string; url: string }) {
  if (!name && !url) return null;
  return (
    <span className="text-xs text-ink-600">
      來源：{url ? <TextLink href={url}>{name || "原始資料"}</TextLink> : name}
    </span>
  );
}
