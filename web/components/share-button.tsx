"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";

import { gaEvent } from "@/lib/ga";
import { isMobileBrowser } from "@/lib/in-app-browser";
import { SHARE_CHANNELS, sharePageUrl, shareHref, type ShareChannel } from "@/lib/share-links";

import { PopLabel } from "./button-feedback";
import { RecommendCardDialog } from "./recommend-card-modal";

function noopSubscribe() {
  return () => {};
}

/**
 * 分享按鈕（LK-262）：組織頁、捐款企業頁、領域頁共用。
 * 點開：一排「傳給朋友」（LINE、Facebook、Messenger〔只手機〕、Threads、X）＋網址欄與「複製連結」；
 * 組織頁有推薦小卡時，下方可改做推薦小卡（接 AGY-01 的視窗）。
 */
export function ShareButton({
  path,
  title,
  contentType,
  itemId,
  recommend,
}: {
  /** 本頁路徑，例 /orgs/72818419 */
  path: string;
  /** 傳出去的一句標題，例「均一教育平台｜非營利檔案」 */
  title: string;
  /** GA 的 content_type：org｜donor｜category */
  contentType: string;
  itemId: string;
  /** 組織頁且符合推薦小卡條件時才給 */
  recommend?: { ubn: string; orgName: string };
}) {
  const [open, setOpen] = useState<"share" | "card" | null>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);

  const close = useCallback(() => {
    setOpen(null);
    requestAnimationFrame(() => triggerRef.current?.focus());
  }, []);

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        onClick={() => setOpen("share")}
        className="inline-flex min-h-11 items-center gap-2 rounded-full bg-white px-4 py-1.5 text-sm font-semibold text-brand-900 shadow-[0_1px_2px_rgba(15,58,66,0.06)] ring-1 ring-brand-300 ring-inset transition-colors hover:bg-brand-50 active:scale-[0.98] sm:min-h-9"
      >
        <ShareIcon />
        分享
      </button>
      {open === "share" && (
        <ShareDialog
          path={path}
          title={title}
          contentType={contentType}
          itemId={itemId}
          onClose={close}
          onRecommend={recommend ? () => setOpen("card") : undefined}
        />
      )}
      {open === "card" && recommend && (
        <RecommendCardDialog ubn={recommend.ubn} orgName={recommend.orgName} onClose={close} />
      )}
    </>
  );
}

function ShareDialog({
  path,
  title,
  contentType,
  itemId,
  onClose,
  onRecommend,
}: {
  path: string;
  title: string;
  contentType: string;
  itemId: string;
  onClose: () => void;
  onRecommend?: () => void;
}) {
  const [copied, setCopied] = useState(false);
  const [copyFailed, setCopyFailed] = useState(false);
  const closeBtnRef = useRef<HTMLButtonElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const url = useSyncExternalStore(
    noopSubscribe,
    () => sharePageUrl(window.location.origin, path),
    () => path,
  );
  const mobile = useSyncExternalStore(
    noopSubscribe,
    () => isMobileBrowser(navigator.userAgent, navigator.maxTouchPoints),
    () => false,
  );
  const channels = SHARE_CHANNELS.filter((c) => mobile || !c.mobileOnly);

  // 打開時鎖住背景捲動、焦點進關閉鈕，Esc 關閉（同推薦小卡視窗）
  useEffect(() => {
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeBtnRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKey);
    };
  }, [onClose]);

  useEffect(() => {
    if (!copied) return;
    const t = setTimeout(() => setCopied(false), 2000);
    return () => clearTimeout(t);
  }, [copied]);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      setCopyFailed(false);
      gaEvent("share", { method: "copy_link", content_type: contentType, item_id: itemId });
    } catch {
      // 剪貼簿不能用（例：部分 App 內建瀏覽器）：選取網址讓人自己複製
      setCopyFailed(true);
      inputRef.current?.focus();
      inputRef.current?.select();
    }
  }

  function track(channel: ShareChannel) {
    gaEvent("share", { method: channel, content_type: contentType, item_id: itemId });
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-ink-900/55 p-0 backdrop-blur-[2px] sm:items-center sm:p-4"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="share-dialog-title"
        className="animate-rise flex max-h-[94dvh] w-full max-w-md flex-col overflow-hidden rounded-t-3xl bg-white shadow-2xl ring-1 ring-ink-200 sm:rounded-3xl"
      >
        <div className="flex items-center justify-between gap-3 border-b border-ink-100 px-5 py-3.5">
          <h2 id="share-dialog-title" className="font-display text-lg font-bold text-ink-900">
            分享這一頁
          </h2>
          <button
            ref={closeBtnRef}
            type="button"
            onClick={onClose}
            aria-label="關閉"
            className="inline-flex size-11 shrink-0 items-center justify-center rounded-full text-xl text-ink-600 transition-colors hover:bg-ink-100 hover:text-ink-900"
          >
            ×
          </button>
        </div>

        <div className="space-y-5 overflow-y-auto px-5 py-4">
          <section aria-labelledby="share-friends-title" className="space-y-2.5">
            <h3 id="share-friends-title" className="text-xs font-semibold text-ink-600">
              傳給朋友
            </h3>
            <ul className="flex flex-wrap justify-between gap-y-2 sm:justify-start sm:gap-x-3">
              {channels.map((c) => (
                <li key={c.key}>
                  <a
                    href={shareHref(c.key, url, title)}
                    // Messenger 是開 App 的網址，開新分頁會留一頁空白
                    target={c.key === "messenger" ? undefined : "_blank"}
                    rel="noopener noreferrer"
                    onClick={() => track(c.key)}
                    data-track-page-share={c.key}
                    className="flex w-16 flex-col items-center gap-1.5 rounded-xl py-1.5 text-xs font-medium text-ink-800 transition-colors hover:bg-ink-50"
                  >
                    <ChannelIcon channel={c.key} />
                    {c.label}
                  </a>
                </li>
              ))}
            </ul>
          </section>

          <section aria-labelledby="share-link-title" className="space-y-2">
            <h3 id="share-link-title" className="text-xs font-semibold text-ink-600">
              複製連結
            </h3>
            <div className="flex items-center gap-2">
              <input
                ref={inputRef}
                type="text"
                readOnly
                value={url}
                aria-label="這一頁的網址"
                onFocus={(e) => e.currentTarget.select()}
                className="min-h-11 w-0 min-w-0 flex-1 rounded-xl bg-ink-50 px-3 font-num text-sm text-ink-800 ring-1 ring-ink-200 ring-inset"
              />
              <button
                type="button"
                onClick={handleCopy}
                data-track-page-share="copy"
                aria-live="polite"
                className="min-h-11 shrink-0 rounded-xl bg-brand-900 px-4 text-sm font-semibold text-white transition-colors hover:bg-brand-800"
              >
                <PopLabel pop={copied}>{copied ? "✓ 已複製" : "複製連結"}</PopLabel>
              </button>
            </div>
            {copyFailed && (
              <p role="alert" className="text-sm text-ink-700">
                這個瀏覽器不能自動複製，網址已選取，請長按或按 Ctrl＋C 複製。
              </p>
            )}
          </section>
        </div>

        {onRecommend && (
          <div className="border-t border-ink-100 bg-ink-50/70 px-5 py-3">
            <button
              type="button"
              onClick={onRecommend}
              data-track-share="open"
              className="inline-flex min-h-11 items-center gap-2 text-sm font-semibold text-brand-800 underline-offset-2 hover:underline"
            >
              {/* 頁首獨立的「分享推薦小卡」按鈕拿掉後（LK-264），入口只剩這一行：加圖示讓它好認 */}
              <ShareCardIcon />
              改做成推薦小卡（4:5 圖片）›
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

function ShareIcon() {
  return (
    <svg aria-hidden width="16" height="16" viewBox="0 0 20 20" fill="none" className="shrink-0">
      <path d="M10 12.5V3m0 0L6.5 6.5M10 3l3.5 3.5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M6 9.5H5a1.5 1.5 0 0 0-1.5 1.5v5A1.5 1.5 0 0 0 5 17.5h10a1.5 1.5 0 0 0 1.5-1.5v-5A1.5 1.5 0 0 0 15 9.5h-1" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    </svg>
  );
}

const CHANNEL_STYLE: Record<ShareChannel, { bg: string; glyph: string; size: number }> = {
  line: { bg: "#06C755", glyph: "LINE", size: 11 },
  facebook: { bg: "#1877F2", glyph: "f", size: 24 },
  messenger: { bg: "#0084FF", glyph: "", size: 0 },
  threads: { bg: "#000000", glyph: "@", size: 22 },
  x: { bg: "#000000", glyph: "X", size: 19 },
};

/** 各社群的代表色圓形圖示（字樣簡化，不放官方標誌檔） */
function ChannelIcon({ channel }: { channel: ShareChannel }) {
  const s = CHANNEL_STYLE[channel];
  return (
    <svg aria-hidden width="44" height="44" viewBox="0 0 44 44" className="shrink-0">
      <circle cx="22" cy="22" r="22" fill={s.bg} />
      {channel === "messenger" ? (
        <path d="M11 27.5 18.5 19l4 4 8.5-5-7.5 8.5-4-4z" fill="#fff" stroke="#fff" strokeWidth="1.2" strokeLinejoin="round" />
      ) : (
        <text
          x="22"
          y="22"
          textAnchor="middle"
          dominantBaseline="central"
          fill="#fff"
          fontSize={s.size}
          fontWeight="800"
          fontFamily="Arial, Helvetica, sans-serif"
        >
          {s.glyph}
        </text>
      )}
    </svg>
  );
}

function ShareCardIcon() {
  return (
    <svg aria-hidden width="16" height="16" viewBox="0 0 20 20" fill="none" className="shrink-0">
      <rect x="3" y="2.5" width="14" height="15" rx="2.5" stroke="currentColor" strokeWidth="1.7" />
      <path d="M6.5 7.5h7M6.5 11h4.5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
      <circle cx="13.5" cy="13.5" r="1.2" fill="currentColor" />
    </svg>
  );
}
