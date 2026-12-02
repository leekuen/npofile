"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { ApiError, api } from "@/lib/client-api";
import type { Me } from "@/lib/types";

import { useAuth } from "./auth-provider";

// LK-163：Google 網頁應用程式的用戶端 ID（公開值）；跟後端 GOOGLE_CLIENT_ID 同一個。沒設＝登入暫停
export const GOOGLE_CLIENT_ID = process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID ?? "";
const GSI_SRC = "https://accounts.google.com/gsi/client?hl=zh-TW";

interface GoogleCredentialResponse {
  credential: string;
}

interface GoogleIdApi {
  initialize(config: {
    client_id: string;
    callback: (r: GoogleCredentialResponse) => void;
    ux_mode?: "popup" | "redirect";
    auto_select?: boolean;
    cancel_on_tap_outside?: boolean;
  }): void;
  renderButton(
    el: HTMLElement,
    options: { type?: string; theme?: string; size?: string; text?: string; shape?: string; locale?: string; width?: number; logo_alignment?: string },
  ): void;
}

declare global {
  interface Window {
    google?: { accounts: { id: GoogleIdApi } };
  }
}

let gsiLoading: Promise<GoogleIdApi> | null = null;

function loadGsi(): Promise<GoogleIdApi> {
  if (window.google?.accounts?.id) return Promise.resolve(window.google.accounts.id);
  gsiLoading ??= new Promise<GoogleIdApi>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = GSI_SRC;
    script.async = true;
    script.onload = () => (window.google?.accounts?.id ? resolve(window.google.accounts.id) : reject(new Error("gsi")));
    script.onerror = () => {
      gsiLoading = null;
      script.remove();
      reject(new Error("gsi"));
    };
    document.head.appendChild(script);
  });
  return gsiLoading;
}

/** Google 官方「用 Google 登入」按鈕（GIS，不自己畫）。登入成功後更新頁首狀態，再呼叫 onSignedIn。 */
export function GoogleSignIn({ onSignedIn }: { onSignedIn?: (user: Me) => void }) {
  const { setUser } = useAuth();
  const boxRef = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<"loading" | "ready" | "busy" | "load-failed">("loading");
  const [error, setError] = useState("");
  // 最新的 callback 放 ref：GIS 只 initialize 一次，不會拿到舊的 onSignedIn
  const onSignedInRef = useRef(onSignedIn);
  useEffect(() => {
    onSignedInRef.current = onSignedIn;
  }, [onSignedIn]);

  useEffect(() => {
    if (!GOOGLE_CLIENT_ID) return;
    let cancelled = false;
    loadGsi()
      .then((gsi) => {
        if (cancelled || !boxRef.current) return;
        gsi.initialize({
          client_id: GOOGLE_CLIENT_ID,
          ux_mode: "popup",
          cancel_on_tap_outside: true,
          callback: async ({ credential }) => {
            setState("busy");
            setError("");
            try {
              const r = await api<{ user: Me }>("/api/auth/google", { method: "POST", body: { credential } });
              setUser(r.user);
              onSignedInRef.current?.(r.user);
            } catch (err) {
              setError(err instanceof ApiError ? err.message : "登入失敗，請再試一次");
            } finally {
              setState("ready");
            }
          },
        });
        const width = Math.min(Math.max(boxRef.current.clientWidth, 200), 400);
        gsi.renderButton(boxRef.current, {
          type: "standard",
          theme: "outline",
          size: "large",
          text: "signin_with",
          shape: "pill",
          locale: "zh-TW",
          logo_alignment: "left",
          width,
        });
        setState("ready");
      })
      .catch(() => {
        if (!cancelled) setState("load-failed");
      });
    return () => {
      cancelled = true;
    };
  }, [setUser]);

  if (!GOOGLE_CLIENT_ID) {
    return <p className="text-sm text-ink-700">登入功能暫停中。</p>;
  }

  return (
    <div className="space-y-2">
      <div
        className={`relative min-h-10 w-full max-w-[400px] ${state === "busy" ? "pointer-events-none opacity-50" : ""}`}
        aria-busy={state === "loading" || state === "busy"}
      >
        {/* GIS 會改寫這個 div 的內容，React 不放任何子節點進去，否則卸載時會互搶節點 */}
        <div ref={boxRef} className="w-full" />
        {state === "loading" && (
          <span className="skeleton-shine absolute inset-0 block h-10 w-full rounded-full bg-ink-100" aria-hidden />
        )}
      </div>
      {state === "busy" && (
        <p role="status" className="text-sm text-ink-700">
          登入中…
        </p>
      )}
      {state === "load-failed" && (
        <p role="alert" className="text-sm text-red-800">
          Google 登入按鈕載入失敗，請確認網路或關掉擋廣告外掛後重新整理。
        </p>
      )}
      {error && (
        <p role="alert" className="text-sm text-red-800">
          {error}
        </p>
      )}
    </div>
  );
}

/** 登入即同意條款（LK-157：告知，不是勾選框） */
export function LegalNotice() {
  return (
    <p className="text-xs leading-relaxed text-ink-600">
      登入即表示同意
      <Link href="/terms" className="mx-0.5 text-brand-800 underline underline-offset-2">
        服務條款
      </Link>
      與
      <Link href="/privacy" className="mx-0.5 text-brand-800 underline underline-offset-2">
        隱私權政策
      </Link>
    </p>
  );
}
