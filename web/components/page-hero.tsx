import type { ReactNode } from "react";

/**
 * 頁首色帶（LK-126）：和首頁登陸頁（LK-123）同一套——整條深青墨色帶貼著頁首、
 * 小標＋昭源圓體大標＋一句說明，下面可以放這一頁的主要動作（搜尋框）。
 * 捐款企業、查資料庫、資料說明共用；色帶本身用 globals.css 的 `bleed`。
 */
export const heroBand = "bleed landing-hero -mt-8 text-white [--bleed:var(--color-brand-900)] sm:-mt-10";
export const heroTitle = "font-display text-[2rem] leading-[1.2] font-extrabold text-balance sm:text-[2.75rem]";

export function PageHero({
  id = "page-title",
  eyebrow,
  title,
  lead,
  top,
  compact,
  children,
}: {
  id?: string;
  /** 色帶最上面、標題之前（捐款人的「企業與團體｜政治人物」切換，LK-229） */
  top?: ReactNode;
  eyebrow?: string;
  title: ReactNode;
  lead?: ReactNode;
  /** 手機收緊上下留白與說明文字，讓底下的內容早一點出現（LK-320 捐款企業頁）；768px 以上不變 */
  compact?: boolean;
  children?: ReactNode;
}) {
  return (
    <section aria-labelledby={id} className={`${heroBand} ${compact ? "pt-5 pb-5" : "pt-9 pb-10"} md:pt-14 md:pb-14`}>
      {top}
      <div className="animate-rise">
        {eyebrow && <HeroEyebrow>{eyebrow}</HeroEyebrow>}
        <h1 id={id} className={`${heroTitle} ${eyebrow ? `mt-3 ${compact ? "max-md:mt-1.5" : ""}` : ""}`}>
          {title}
        </h1>
        {lead && (
          <p className={`mt-3 max-w-2xl text-base leading-[1.8] text-white/85 md:text-[1.0625rem] ${compact ? "max-md:mt-1.5 max-md:text-sm max-md:leading-relaxed" : ""}`}>{lead}</p>
        )}
      </div>
      {children && <div className={compact ? "mt-3.5 md:mt-6" : "mt-6"}>{children}</div>}
    </section>
  );
}

export function HeroEyebrow({ children }: { children: ReactNode }) {
  return (
    <p className="flex items-center gap-2 text-xs font-bold tracking-[0.14em] text-brand-400">
      <span aria-hidden className="h-0.5 w-6 bg-brand-400" />
      {children}
    </p>
  );
}

/** 色帶上的搜尋框：半透明玻璃底＋白色送出鈕。label 預設看得到；`labelHidden` 時只給螢幕報讀 */
export function HeroSearch({
  id,
  label,
  labelHidden,
  name = "q",
  defaultValue,
  placeholder,
  submit = "搜尋",
  className = "",
}: {
  id: string;
  label: string;
  labelHidden?: boolean;
  name?: string;
  defaultValue?: string;
  placeholder?: string;
  submit?: string;
  className?: string;
}) {
  return (
    <div className={className}>
      <label htmlFor={id} className={labelHidden ? "sr-only" : "text-sm font-medium text-white/85"}>
        {label}
      </label>
      <div className={`flex rounded-2xl border border-white/25 bg-white/10 p-1.5 backdrop-blur focus-within:border-brand-400 ${labelHidden ? "" : "mt-2"}`}>
        <input
          id={id}
          type="search"
          name={name}
          defaultValue={defaultValue}
          placeholder={placeholder}
          className="w-0 min-w-0 flex-1 bg-transparent px-3 py-2.5 text-base text-white placeholder:text-white/60 focus:outline-none sm:text-lg"
        />
        <button type="submit" className="shrink-0 rounded-xl bg-brand-400 px-5 text-base font-bold text-brand-900 transition-colors hover:bg-brand-300 sm:px-7">
          {submit}
        </button>
      </div>
    </div>
  );
}
