"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";

import { gaEvent } from "@/lib/ga";

import {
  DEFAULT_SLOGAN,
  RECOMMEND_SLOGANS,
  recommendFilename,
  type RecommendSloganKey,
} from "@/lib/recommend-card";

function noopSubscribe() {
  return () => {};
}

function detectCanSharePng(filename: string): boolean {
  try {
    if (typeof navigator !== "undefined" && typeof navigator.canShare === "function") {
      const probe = new File([new Uint8Array(1)], filename, { type: "image/png" });
      return navigator.canShare({ files: [probe] });
    }
  } catch {
    return false;
  }
  return false;
}

/**
 * 組織社群推薦小卡入口與預覽視窗（AGY-01）：
 * 僅在「有公開資料」且「營運中」的組織頁出現（由呼叫端以 canRecommendOrg 控制）。
 * 免登入，點開可切換 3 句預設標語、預覽 4:5 小卡、一鍵下載 PNG（手機支援原生分享）或複製連結。
 */
export function RecommendCardButton({ ubn, orgName }: { ubn: string; orgName: string }) {
  const [open, setOpen] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);

  const close = useCallback(() => {
    setOpen(false);
    // 關掉視窗後把焦點還給原按鈕（鍵盤無障礙）
    requestAnimationFrame(() => triggerRef.current?.focus());
  }, []);

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        data-track-share="open"
        onClick={() => setOpen(true)}
        className="inline-flex min-h-11 items-center gap-2 rounded-full bg-white px-4 py-1.5 text-sm font-semibold text-brand-900 shadow-[0_1px_2px_rgba(15,58,66,0.06)] ring-1 ring-brand-300 ring-inset transition-colors hover:bg-brand-50 active:scale-[0.98] sm:min-h-9"
      >
        <ShareCardIcon />
        分享推薦小卡
      </button>
      {open && <RecommendCardDialog ubn={ubn} orgName={orgName} onClose={close} />}
    </>
  );
}

export function RecommendCardDialog({
  ubn,
  orgName,
  onClose,
}: {
  ubn: string;
  orgName: string;
  onClose: () => void;
}) {
  const [slogan, setSlogan] = useState<RecommendSloganKey>(DEFAULT_SLOGAN);
  const [retry, setRetry] = useState(0);
  const [imgState, setImgState] = useState<"loading" | "ready" | "error">("loading");
  const [action, setAction] = useState<"idle" | "downloading" | "downloaded" | "sharing" | "error">("idle");
  const [copied, setCopied] = useState(false);

  const closeBtnRef = useRef<HTMLButtonElement>(null);
  const imgUrl = `/orgs/${ubn}/recommend.png?slogan=${slogan}${retry ? `&r=${retry}` : ""}`;
  const filename = recommendFilename(ubn, orgName);

  // 檢查瀏覽器是否支援以 Web Share API 直接分享 PNG 檔案（多半是手機瀏覽器）
  const canShareFile = useSyncExternalStore(
    noopSubscribe,
    () => detectCanSharePng(filename),
    () => false,
  );

  // 打開時鎖住背景捲動、焦點進關閉鈕，並支援按 Esc 關閉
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

  // 圖片掛上來時若瀏覽器已命中快取，直接切換為就緒，不卡在載入態
  const handleImgRef = useCallback((el: HTMLImageElement | null) => {
    if (el && el.complete && el.naturalWidth > 0) {
      setImgState("ready");
    }
  }, []);

  useEffect(() => {
    if (action !== "downloaded") return;
    const t = setTimeout(() => setAction("idle"), 2000);
    return () => clearTimeout(t);
  }, [action]);

  useEffect(() => {
    if (!copied) return;
    const t = setTimeout(() => setCopied(false), 2000);
    return () => clearTimeout(t);
  }, [copied]);

  function selectSlogan(next: RecommendSloganKey) {
    if (next === slogan) return;
    setSlogan(next);
    setImgState("loading");
    setAction("idle");
  }

  async function fetchCardBlob(): Promise<Blob> {
    const res = await fetch(imgUrl);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.blob();
  }

  async function handleDownload() {
    setAction("downloading");
    try {
      const blob = await fetchCardBlob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      setAction("downloaded");
    } catch {
      setAction("error");
    }
  }

  async function handleNativeShare() {
    setAction("sharing");
    try {
      const blob = await fetchCardBlob();
      const file = new File([blob], filename, { type: "image/png" });
      const chosen = RECOMMEND_SLOGANS.find((s) => s.key === slogan) ?? RECOMMEND_SLOGANS[0];
      await navigator.share({
        files: [file],
        title: `${orgName}｜非營利檔案`,
        text: `${chosen.text} ${window.location.origin}/orgs/${ubn}`,
      });
      gaEvent("share", { method: "native", content_type: "org_card", item_id: ubn }); // LK-208
      setAction("idle");
    } catch (e) {
      // 使用者在系統分享面板按取消不算失敗
      if (e instanceof DOMException && e.name === "AbortError") {
        setAction("idle");
      } else {
        setAction("error");
      }
    }
  }

  async function handleCopyLink() {
    const pageUrl = `${window.location.origin}/orgs/${ubn}`;
    try {
      await navigator.clipboard.writeText(pageUrl);
      gaEvent("share", { method: "copy_link", content_type: "org", item_id: ubn }); // LK-208
      setCopied(true);
    } catch {
      setAction("error");
    }
  }

  const busy = action === "downloading" || action === "sharing";
  const disabledActions = busy || imgState !== "ready";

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
        aria-labelledby="recommend-card-title"
        className="animate-rise flex max-h-[94dvh] w-full max-w-lg flex-col overflow-hidden rounded-t-3xl bg-white shadow-2xl ring-1 ring-ink-200 sm:rounded-3xl"
      >
        <div className="flex items-center justify-between gap-3 border-b border-ink-100 px-5 py-3.5">
          <div className="min-w-0">
            <h2 id="recommend-card-title" className="font-display text-lg font-bold text-ink-900">
              分享推薦小卡
            </h2>
            <p className="text-xs text-ink-600">4:5 尺寸，適用 FB、IG、Threads</p>
          </div>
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

        <div className="flex-1 space-y-4 overflow-y-auto px-5 py-4">
          {/* 3 句預設標語切換 */}
          <fieldset className="space-y-2">
            <legend className="text-xs font-semibold text-ink-600">推薦標語</legend>
            <div role="radiogroup" aria-label="推薦標語" className="flex flex-wrap gap-2">
              {RECOMMEND_SLOGANS.map((s) => {
                const active = s.key === slogan;
                return (
                  <button
                    key={s.key}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    onClick={() => selectSlogan(s.key)}
                    className={`min-h-11 rounded-full px-3.5 py-1.5 text-sm font-medium transition-colors sm:min-h-9 ${
                      active
                        ? "bg-brand-900 text-white ring-1 ring-brand-900"
                        : "bg-white text-ink-800 ring-1 ring-ink-200 hover:bg-brand-50"
                    }`}
                  >
                    {s.label}
                  </button>
                );
              })}
            </div>
          </fieldset>

          {/* 4:5 即時預覽區（載入／錯誤／正常） */}
          <div className="mx-auto flex w-full max-w-[340px] items-center justify-center">
            <div className="relative aspect-[4/5] w-full overflow-hidden rounded-2xl bg-brand-50 ring-1 ring-brand-100">
              {imgState === "loading" && (
                <div
                  role="status"
                  aria-live="polite"
                  className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-brand-50 text-sm text-ink-600"
                >
                  <span className="size-6 animate-spin rounded-full border-2 border-brand-300 border-t-brand-800" />
                  <span>產生小卡中⋯</span>
                </div>
              )}

              {imgState === "error" ? (
                <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 px-6 text-center">
                  <p className="text-sm font-medium text-ink-800">目前無法產生小卡，請稍後再試</p>
                  <button
                    type="button"
                    onClick={() => {
                      setImgState("loading");
                      setRetry((n) => n + 1);
                    }}
                    className="min-h-11 rounded-full bg-white px-4 text-sm font-semibold text-brand-900 ring-1 ring-brand-300 hover:bg-brand-50"
                  >
                    重試
                  </button>
                </div>
              ) : (
                // eslint-disable-next-line @next/next/no-img-element -- 動態產生的 PNG 卡片，需監聽載入狀態與直接下載
                <img
                  key={imgUrl}
                  ref={handleImgRef}
                  src={imgUrl}
                  alt={`${orgName}社群推薦小卡預覽`}
                  onLoad={() => setImgState("ready")}
                  onError={() => setImgState("error")}
                  className={`h-full w-full object-contain transition-opacity duration-200 ${
                    imgState === "ready" ? "opacity-100" : "opacity-0"
                  }`}
                />
              )}
            </div>
          </div>

          {action === "error" && (
            <p role="alert" className="text-center text-sm text-red-700">
              操作失敗，請稍後再試
            </p>
          )}
        </div>

        {/* 底部操作列：主按鈕下載圖片，手機環境加直接分享，旁附複製連結 */}
        <div className="flex flex-wrap items-center gap-2.5 border-t border-ink-100 bg-ink-50/70 px-5 py-3.5">
          <button
            type="button"
            onClick={handleDownload}
            data-track-share="download"
            disabled={disabledActions}
            className="min-h-11 flex-1 rounded-xl bg-brand-900 px-4 text-sm font-semibold text-white transition-colors hover:bg-brand-800 disabled:cursor-not-allowed disabled:opacity-45"
          >
            {action === "downloading" ? "下載中⋯" : action === "downloaded" ? "✓ 已下載" : "下載圖片"}
          </button>

          {canShareFile && (
            <button
              type="button"
              onClick={handleNativeShare}
              data-track-share="share"
              disabled={disabledActions}
              className="min-h-11 shrink-0 rounded-xl bg-brand-400 px-4 text-sm font-semibold text-brand-900 transition-colors hover:bg-brand-300 disabled:cursor-not-allowed disabled:opacity-45"
            >
              {action === "sharing" ? "開啟中⋯" : "分享"}
            </button>
          )}

          <button
            type="button"
            onClick={handleCopyLink}
            data-track-share="copy"
            className="min-h-11 shrink-0 rounded-xl bg-white px-4 text-sm font-medium text-ink-800 ring-1 ring-ink-200 transition-colors hover:bg-ink-50"
            aria-live="polite"
          >
            {copied ? "✓ 已複製" : "複製連結"}
          </button>
        </div>
      </div>
    </div>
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
