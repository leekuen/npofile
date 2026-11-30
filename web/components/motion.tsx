"use client";

/**
 * LK-82：CSS 做不到的「換場」動態（Motion，framer-motion 的現名）。
 * - 只用 `m.*` + LazyMotion：功能包（motion-features.ts）晚一點才載入，首頁 JS 不會一下子變大。
 * - 系統開「減少動態」時（reducedMotion="user"）只留淡入淡出、不位移。
 * - 第一次畫面（伺服器渲染）一律是最後的樣子：AnimatePresence initial={false}，關掉 JS 也看得到內容。
 */
import { AnimatePresence, LazyMotion, MotionConfig } from "motion/react";
import * as m from "motion/react-m";
import { type CSSProperties, type ReactNode, useState } from "react";

const loadFeatures = () => import("./motion-features").then((r) => r.default);

const ease = [0.22, 1, 0.36, 1] as const;

export function MotionProvider({ children }: { children: ReactNode }) {
  return (
    <LazyMotion features={loadFeatures} strict>
      <MotionConfig reducedMotion="user">{children}</MotionConfig>
    </LazyMotion>
  );
}

/** 分頁「目前這一頁」的底線：同一組分頁共用一條線，切換時從舊分頁滑到新分頁。放在 relative 的分頁裡。 */
export function TabInk({ group }: { group: string }) {
  return (
    <m.span
      aria-hidden
      layoutId={`tab-ink-${group}`}
      className="pointer-events-none absolute inset-x-0 -bottom-0.5 h-0.5 bg-brand-700"
      transition={{ type: "spring", bounce: 0.15, duration: 0.35 }}
    />
  );
}

/**
 * 一排卡片換一批時：舊的淡出下沉、新的依序淡入上浮，留下來的平移補位。
 * 第一次畫面上的卡片照舊用 LK-50 的 CSS 出現動態（stagger animate-rise）。
 */
export function SwapList({
  items,
  ariaLabel,
  className = "",
  itemClassName = "",
}: {
  items: { key: string; node: ReactNode }[];
  ariaLabel?: string;
  className?: string;
  itemClassName?: string;
}) {
  const [first] = useState(() => new Set(items.map((it) => it.key)));
  return (
    <ul aria-label={ariaLabel} className={`relative ${className}`}>
      <AnimatePresence initial={false} mode="popLayout">
        {items.map((it, i) =>
          first.has(it.key) ? (
            <m.li
              key={it.key}
              layout="position"
              style={{ "--i": i } as CSSProperties}
              className={`stagger animate-rise ${itemClassName}`}
              exit={{ opacity: 0, y: 8, transition: { duration: 0.15 } }}
            >
              {it.node}
            </m.li>
          ) : (
            <m.li
              key={it.key}
              layout="position"
              className={itemClassName}
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0, transition: { duration: 0.32, ease, delay: 0.1 + i * 0.04 } }}
              exit={{ opacity: 0, y: 8, transition: { duration: 0.15 } }}
            >
              {it.node}
            </m.li>
          ),
        )}
      </AnimatePresence>
    </ul>
  );
}

/** 整塊內容換一批（例：搜尋結果換篩選、翻頁）：舊的先淡出，新的再淡入；不逐筆動，筆數多也不卡。 */
export function Swap({ k, children, className }: { k: string; children: ReactNode; className?: string }) {
  return (
    <AnimatePresence mode="wait" initial={false}>
      <m.div
        key={k}
        className={className}
        initial={{ opacity: 0 }}
        animate={{ opacity: 1, transition: { duration: 0.2, ease } }}
        exit={{ opacity: 0, transition: { duration: 0.12 } }}
      >
        {children}
      </m.div>
    </AnimatePresence>
  );
}
