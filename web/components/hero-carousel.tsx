"use client";

import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";

/**
 * 首頁主視覺右邊的功能輪播（LK-307）：卡片內容在伺服器端做好，這裡只管換張。
 * - 一條橫向 scroll-snap 軌道：手機用手指滑、電腦用箭頭／圓點，換張都是捲動軌道，所以兩邊同一套
 * - 自動換張：滑鼠移上去、鍵盤焦點在裡面、分頁切到背景都暫停；系統設「減少動態」的人不自動換
 * - 自己動手換過（滑、按箭頭、按圓點）就停止自動換，暫停鈕變成播放鈕（WCAG 2.2.2：自動換張一定要有看得到的暫停鈕）
 * - 不在畫面上的卡片加 inert：Tab 不會跳進看不到的連結
 */

export interface HeroSlide {
  key: string;
  /** 資料夾標籤上的字，也當這張的名稱（圓點、螢幕閱讀器用） */
  label: string;
  node: ReactNode;
}

const INTERVAL = 6500;

export function HeroCarousel({ slides, className = "" }: { slides: HeroSlide[]; className?: string }) {
  const n = slides.length;
  const track = useRef<HTMLDivElement>(null);
  /** 程式捲動的目的地：捲到之前不拿途中經過的位置改 index（從最後一張繞回第一張會經過中間每一張） */
  const target = useRef<number | null>(null);
  const [index, setIndex] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [hover, setHover] = useState(false);
  const [focused, setFocused] = useState(false);
  const [reduced, setReduced] = useState(false);

  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const sync = () => setReduced(mq.matches);
    sync();
    mq.addEventListener("change", sync);
    return () => mq.removeEventListener("change", sync);
  }, []);

  const goTo = useCallback(
    (i: number) => {
      const el = track.current;
      if (!el) return;
      const next = ((i % n) + n) % n;
      target.current = next;
      el.scrollTo({ left: next * el.clientWidth, behavior: reduced ? "auto" : "smooth" });
      setIndex(next);
    },
    [n, reduced],
  );

  // 捲動（含手指滑）停下來後，依位置對回第幾張
  useEffect(() => {
    const el = track.current;
    if (!el) return;
    let frame = 0;
    const onScroll = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        if (!el.clientWidth) return;
        // 只在停到某一張上才對回去：平滑捲動途中的位置不算，否則標籤會在兩張之間閃
        const pos = el.scrollLeft / el.clientWidth;
        const at = Math.round(pos);
        if (Math.abs(pos - at) >= 0.02) return;
        if (target.current !== null) {
          if (at === target.current) target.current = null;
          return;
        }
        setIndex(Math.min(n - 1, Math.max(0, at)));
      });
    };
    el.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      el.removeEventListener("scroll", onScroll);
    };
  }, [n]);

  const auto = playing && !reduced && !hover && !focused && n > 1;
  useEffect(() => {
    if (!auto) return;
    const id = window.setInterval(() => {
      // 被 CSS 藏起來（LK-310：手機版不出輪播）時不換張，免得每隔幾秒白白重畫
      if (!document.hidden && track.current?.offsetParent) goTo(index + 1);
    }, INTERVAL);
    return () => window.clearInterval(id);
  }, [auto, index, goTo]);

  const manual = (i: number) => {
    setPlaying(false);
    goTo(i);
  };

  if (n === 0) return null;
  const current = slides[index] ?? slides[0];

  return (
    <section
      aria-roledescription="carousel"
      aria-label="本站還可以看什麼"
      className={`relative mx-auto w-full max-w-[26rem] ${className}`}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      onFocus={() => setFocused(true)}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setFocused(false);
      }}
      onKeyDown={(e) => {
        if (e.key === "ArrowRight") manual(index + 1);
        else if (e.key === "ArrowLeft") manual(index - 1);
      }}
    >
      <div aria-hidden className="folder file-sway absolute -top-5 -right-4 -bottom-4 left-6 hidden rotate-[4deg] bg-brand-400/70 md:block" />
      <div className="folder relative bg-white text-ink-900 shadow-[0_30px_60px_-30px_rgb(0_0_0/0.6)]">
        <span aria-hidden className="absolute bottom-[calc(100%+0.3rem)] left-4 max-w-[40%] truncate text-xs font-bold tracking-[0.08em] text-ink-600">
          {current.label}
        </span>
        <div
          ref={track}
          aria-live={auto ? "off" : "polite"}
          className="flex snap-x snap-mandatory overflow-x-auto overscroll-x-contain [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
          onPointerDown={() => {
            target.current = null;
            setPlaying(false);
          }}
        >
          {slides.map((s, i) => (
            <div
              key={s.key}
              role="group"
              aria-roledescription="slide"
              aria-label={`第 ${i + 1} 張，共 ${n} 張：${s.label}`}
              inert={i !== index}
              className="w-full shrink-0 snap-start snap-always"
            >
              {s.node}
            </div>
          ))}
        </div>
      </div>
      {n > 1 && (
        <div className="relative mt-3 flex items-center justify-between gap-2 text-white">
          <button
            type="button"
            onClick={() => setPlaying((p) => !p)}
            aria-label={auto || (playing && !reduced) ? "暫停自動輪播" : "開始自動輪播"}
            className="grid size-9 place-items-center rounded-full text-white/80 transition-colors hover:bg-white/10 hover:text-white"
          >
            {playing && !reduced ? <PauseIcon /> : <PlayIcon />}
          </button>
          <ol className="flex items-center">
            {slides.map((s, i) => (
              <li key={s.key}>
                <button
                  type="button"
                  onClick={() => manual(i)}
                  aria-label={`第 ${i + 1} 張：${s.label}`}
                  aria-current={i === index ? "true" : undefined}
                  className="group grid h-9 min-w-6 place-items-center px-1"
                >
                  <span
                    aria-hidden
                    className={`block h-2 rounded-full transition-all duration-300 ${i === index ? "w-6 bg-brand-400" : "w-2 bg-white/40 group-hover:bg-white/70"}`}
                  />
                </button>
              </li>
            ))}
          </ol>
          <div className="flex">
            <button
              type="button"
              onClick={() => manual(index - 1)}
              aria-label="上一張"
              className="grid size-9 place-items-center rounded-full text-lg text-white/80 transition-colors hover:bg-white/10 hover:text-white"
            >
              <span aria-hidden>←</span>
            </button>
            <button
              type="button"
              onClick={() => manual(index + 1)}
              aria-label="下一張"
              className="grid size-9 place-items-center rounded-full text-lg text-white/80 transition-colors hover:bg-white/10 hover:text-white"
            >
              <span aria-hidden>→</span>
            </button>
          </div>
        </div>
      )}
    </section>
  );
}

function PauseIcon() {
  return (
    <svg viewBox="0 0 16 16" aria-hidden className="size-4 fill-current">
      <rect x="3.5" y="2.5" width="3" height="11" rx="1" />
      <rect x="9.5" y="2.5" width="3" height="11" rx="1" />
    </svg>
  );
}

function PlayIcon() {
  return (
    <svg viewBox="0 0 16 16" aria-hidden className="size-4 fill-current">
      <path d="M4.5 2.8v10.4a.8.8 0 0 0 1.2.7l8.2-5.2a.8.8 0 0 0 0-1.4L5.7 2.1a.8.8 0 0 0-1.2.7z" />
    </svg>
  );
}
