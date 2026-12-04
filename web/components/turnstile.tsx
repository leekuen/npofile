"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";

// LK-152：免登入表單的真人驗證（Cloudflare Turnstile）。site key 是公開值，build 時寫進來；
// 後端 TURNSTILE_SITE_KEY 設同一個。沒設＝不顯示方塊、照舊送出（本機開發、測試）。
export const TURNSTILE_SITE_KEY = process.env.NEXT_PUBLIC_TURNSTILE_SITE_KEY ?? "";
const SCRIPT_SRC = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";

interface TurnstileApi {
  render(
    el: HTMLElement,
    options: {
      sitekey: string;
      callback: (token: string) => void;
      "expired-callback"?: () => void;
      "error-callback"?: () => void;
      "timeout-callback"?: () => void;
      size?: "normal" | "flexible" | "compact";
      theme?: "light" | "dark" | "auto";
      language?: string;
    },
  ): string | undefined;
  remove(widgetId: string): void;
}

declare global {
  interface Window {
    turnstile?: TurnstileApi;
  }
}

let loading: Promise<TurnstileApi> | null = null;

function loadTurnstile(): Promise<TurnstileApi> {
  if (window.turnstile) return Promise.resolve(window.turnstile);
  loading ??= new Promise<TurnstileApi>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = SCRIPT_SRC;
    script.async = true;
    script.onload = () => (window.turnstile ? resolve(window.turnstile) : reject(new Error("turnstile")));
    script.onerror = () => {
      loading = null;
      script.remove();
      reject(new Error("turnstile"));
    };
    document.head.appendChild(script);
  });
  return loading;
}

function TurnstileWidget({ onToken }: { onToken: (token: string) => void }) {
  const boxRef = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState(false);
  // 最新的 callback 放 ref：方塊只 render 一次
  const onTokenRef = useRef(onToken);
  useEffect(() => {
    onTokenRef.current = onToken;
  }, [onToken]);

  useEffect(() => {
    let cancelled = false;
    let widgetId: string | undefined;
    loadTurnstile()
      .then((ts) => {
        if (cancelled || !boxRef.current) return;
        widgetId = ts.render(boxRef.current, {
          sitekey: TURNSTILE_SITE_KEY,
          callback: (token) => onTokenRef.current(token),
          "expired-callback": () => onTokenRef.current(""),
          "error-callback": () => onTokenRef.current(""),
          "timeout-callback": () => onTokenRef.current(""),
          size: "flexible",
          theme: "light",
          language: "zh-tw",
        });
      })
      .catch(() => !cancelled && setFailed(true));
    return () => {
      cancelled = true;
      if (widgetId && window.turnstile) window.turnstile.remove(widgetId);
    };
  }, []);

  if (failed) {
    return (
      <p role="alert" className="text-sm text-red-800">
        驗證方塊載入不了，請重新整理頁面再試
      </p>
    );
  }
  // 方塊載入前先佔好高度（Cloudflare 方塊 65px），版面不跳
  return <div ref={boxRef} className="min-h-[65px] w-full max-w-full" />;
}

/** 表單用：widget 放在送出鈕上方；ready＝可以送（沒開驗證，或已拿到 token）；每送一次就 reset（token 只能用一次）。 */
export function useTurnstile(): { widget: ReactNode; token: string; ready: boolean; reset: () => void } {
  const [token, setToken] = useState("");
  const [round, setRound] = useState(0);
  if (!TURNSTILE_SITE_KEY) return { widget: null, token: "", ready: true, reset: () => {} };
  return {
    widget: <TurnstileWidget key={round} onToken={setToken} />,
    token,
    ready: Boolean(token),
    reset: () => {
      setToken("");
      setRound((n) => n + 1);
    },
  };
}
