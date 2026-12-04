"use client";

import Link from "next/link";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";

import { ApiError, api } from "@/lib/client-api";
import { androidChromeIntent, detectInApp, isMobileBrowser, lineExternalUrl, withoutExternalParam } from "@/lib/in-app-browser";
import type { InAppKind } from "@/lib/in-app-browser";
import type { Me } from "@/lib/types";

import { useAuth } from "./auth-provider";

// LK-163：Google 網頁應用程式的用戶端 ID（公開值）；跟後端 GOOGLE_CLIENT_ID 同一個。沒設＝登入暫停
export const GOOGLE_CLIENT_ID = process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID ?? "";
// LK-210：手機一般瀏覽器改用 redirect 模式（Google 把登入結果 POST 回 /api/auth/google/redirect）。
// 要先在 Google Cloud Console 的 OAuth 用戶端加「已授權的重新導向 URI」才能開，所以預設關、手機照舊用彈出視窗。
const REDIRECT_ENABLED = process.env.NEXT_PUBLIC_GOOGLE_LOGIN_REDIRECT === "1";
const LOGIN_URI_PATH = "/api/auth/google/redirect";
// 登入完回哪一頁：Google 送回來是跨站 POST、帶不了查詢參數，存在 cookie（後端只收站內路徑）
const LOGIN_NEXT_COOKIE = "npofile_login_next";
const GSI_SRC = "https://accounts.google.com/gsi/client?hl=zh-TW";

// redirect 模式失敗時後端轉回 /login?google_error=<代碼>
const GOOGLE_ERRORS: Record<string, string> = {
  csrf: "登入逾時或被瀏覽器擋下，請再按一次「用 Google 登入」",
  invalid_token: "Google 登入資料不正確或已過期，請再試一次",
  email_unverified: "這個 Google 帳號的 Email 還沒驗證，請改用其他帳號",
  staff_account: "管理員帳號請從後台登入",
  inactive: "這個帳號已停用",
  email_taken: "這個 Email 已經綁定另一個 Google 帳號",
  conflict: "登入時發生衝突，請再試一次",
  throttled: "登入太頻繁，請稍後再試",
  google_disabled: "登入功能暫停中",
};

interface GoogleCredentialResponse {
  credential: string;
}

interface GoogleIdApi {
  initialize(config: {
    client_id: string;
    callback?: (r: GoogleCredentialResponse) => void;
    ux_mode?: "popup" | "redirect";
    login_uri?: string;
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

// 這台裝置該怎麼登入：伺服器端一律 "ssr"（先畫骨架），瀏覽器端看 UA
type Mode = "ssr" | "popup" | "redirect" | InAppKind;

const noSubscribe = () => () => {};

function clientMode(): Mode {
  const ua = navigator.userAgent;
  const inApp = detectInApp(ua);
  if (inApp) return inApp;
  return REDIRECT_ENABLED && isMobileBrowser(ua, navigator.maxTouchPoints) ? "redirect" : "popup";
}

function urlError(): string {
  return new URLSearchParams(window.location.search).get("google_error") ?? "";
}

/** 目前這頁（拿掉 google_error、openExternalBrowser 這兩個一次性參數） */
function currentUrl(): URL {
  const url = new URL(window.location.href);
  url.searchParams.delete("google_error");
  url.searchParams.delete("openExternalBrowser");
  return url;
}

function rememberReturnPath() {
  const url = currentUrl();
  const secure = window.location.protocol === "https:";
  document.cookie =
    `${LOGIN_NEXT_COOKIE}=${encodeURIComponent(url.pathname + url.search)}; Path=/; Max-Age=600; ` +
    (secure ? "SameSite=None; Secure" : "SameSite=Lax");
}

/** Google 官方「用 Google 登入」按鈕（GIS，不自己畫）。登入成功後更新頁首狀態，再呼叫 onSignedIn。
 *  App 內建瀏覽器（IG、LINE…）Google 不讓登入，改顯示「用瀏覽器開啟」（LK-210）。 */
export function GoogleSignIn({ onSignedIn }: { onSignedIn?: (user: Me) => void }) {
  const mode = useSyncExternalStore(noSubscribe, clientMode, () => "ssr" as Mode);
  const redirectError = useSyncExternalStore(noSubscribe, urlError, () => "");

  // 從 LINE 用 openExternalBrowser=1 開到外部瀏覽器後，網址上的這個參數拿掉（分享、重新整理都乾淨）
  useEffect(() => {
    const clean = withoutExternalParam(window.location.href);
    if (clean) window.history.replaceState(window.history.state, "", clean);
  }, []);

  if (!GOOGLE_CLIENT_ID) {
    return <p className="text-sm text-ink-700">登入功能暫停中。</p>;
  }
  if (mode === "line" || mode === "android" || mode === "ios" || mode === "other") {
    return <OpenInBrowser kind={mode} />;
  }
  return <GoogleButton mode={mode} redirectError={redirectError} onSignedIn={onSignedIn} />;
}

function GoogleButton({
  mode,
  redirectError,
  onSignedIn,
}: {
  mode: "ssr" | "popup" | "redirect";
  redirectError: string;
  onSignedIn?: (user: Me) => void;
}) {
  const { setUser } = useAuth();
  const boxRef = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<"loading" | "ready" | "busy" | "load-failed">("loading");
  const [error, setError] = useState("");
  // 按了 Google 按鈕、視窗回到前景卻沒拿到登入結果（關掉彈出視窗、或手機開了新分頁回不來）
  const [abandoned, setAbandoned] = useState(false);
  const gotCredential = useRef(false);
  // 最新的 callback 放 ref：GIS 只 initialize 一次，不會拿到舊的 onSignedIn
  const onSignedInRef = useRef(onSignedIn);
  useEffect(() => {
    onSignedInRef.current = onSignedIn;
  }, [onSignedIn]);

  useEffect(() => {
    if (mode === "ssr") return;
    let cancelled = false;
    loadGsi()
      .then((gsi) => {
        if (cancelled || !boxRef.current) return;
        if (mode === "redirect") {
          rememberReturnPath();
          gsi.initialize({
            client_id: GOOGLE_CLIENT_ID,
            ux_mode: "redirect",
            login_uri: window.location.origin + LOGIN_URI_PATH,
          });
        } else {
          gsi.initialize({
            client_id: GOOGLE_CLIENT_ID,
            ux_mode: "popup",
            cancel_on_tap_outside: true,
            callback: async ({ credential }) => {
              gotCredential.current = true;
              setAbandoned(false);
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
        }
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
  }, [mode, setUser]);

  // 彈出視窗模式：按鈕是 Google 的 iframe，按下去時本頁失焦；回到本頁一陣子還沒收到登入結果，就提示再按一次
  useEffect(() => {
    if (mode !== "popup") return;
    let started = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const onBlur = () => {
      setTimeout(() => {
        if (boxRef.current?.contains(document.activeElement)) {
          started = true;
          gotCredential.current = false;
        }
      }, 0);
    };
    const onBack = () => {
      if (!started || document.visibilityState !== "visible") return;
      started = false;
      clearTimeout(timer);
      timer = setTimeout(() => {
        if (!gotCredential.current) setAbandoned(true);
      }, 2000);
    };
    window.addEventListener("blur", onBlur);
    window.addEventListener("focus", onBack);
    document.addEventListener("visibilitychange", onBack);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("blur", onBlur);
      window.removeEventListener("focus", onBack);
      document.removeEventListener("visibilitychange", onBack);
    };
  }, [mode]);

  const shownError = error || (redirectError ? (GOOGLE_ERRORS[redirectError] ?? "登入失敗，請再試一次") : "");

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
      {shownError && (
        <p role="alert" className="text-sm text-red-800">
          {shownError}
        </p>
      )}
      {abandoned && !shownError && state === "ready" && (
        <p role="status" className="text-sm text-ink-700">
          還沒完成 Google 登入。要登入請再按一次上面的按鈕。
        </p>
      )}
    </div>
  );
}

const PRIMARY_BTN =
  "inline-flex min-h-11 items-center rounded-xl bg-brand-400 px-4 py-2 text-sm font-semibold text-brand-900 hover:bg-brand-300";
const SECONDARY_BTN =
  "inline-flex min-h-11 items-center rounded-xl border border-ink-300 bg-white px-4 py-2 text-sm font-semibold text-ink-900 hover:bg-ink-50";

/** App 內建瀏覽器：Google 不讓在這裡登入，引導用外部瀏覽器開同一頁（LK-210） */
function OpenInBrowser({ kind }: { kind: InAppKind }) {
  const [copied, setCopied] = useState<"" | "ok" | "failed">("");
  const href = useSyncExternalStore(noSubscribe, () => currentUrl().toString(), () => "");

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(href);
      setCopied("ok");
      return;
    } catch {
      // App 內建瀏覽器常不給剪貼簿 API，退回舊做法
    }
    const box = document.createElement("textarea");
    box.value = href;
    box.setAttribute("readonly", "");
    box.style.position = "fixed";
    box.style.opacity = "0";
    document.body.appendChild(box);
    box.select();
    const ok = document.execCommand("copy");
    box.remove();
    setCopied(ok ? "ok" : "failed");
  };

  return (
    <div className="space-y-3">
      <div className="space-y-1">
        <p className="text-sm font-semibold text-ink-900">Google 不允許在 App 內登入</p>
        <p className="text-sm text-ink-700">請用瀏覽器開啟這一頁再登入。</p>
      </div>
      <div className="flex flex-wrap gap-2">
        {kind === "line" && (
          <a href={href ? lineExternalUrl(href) : undefined} className={PRIMARY_BTN}>
            用瀏覽器開啟
          </a>
        )}
        {kind === "android" && (
          <a href={href ? androidChromeIntent(href) : undefined} className={PRIMARY_BTN}>
            用 Chrome 開啟
          </a>
        )}
        {kind !== "line" && (
          <button type="button" onClick={copy} className={kind === "android" ? SECONDARY_BTN : PRIMARY_BTN}>
            複製連結
          </button>
        )}
      </div>
      {copied === "ok" && (
        <p role="status" className="text-sm text-ink-700">
          已複製，貼到 Safari 或 Chrome 的網址列開啟。
        </p>
      )}
      {copied === "failed" && (
        <p role="status" className="break-all text-sm text-ink-700">
          無法自動複製，請長按複製這個網址：{href}
        </p>
      )}
      {(kind === "ios" || kind === "other") && (
        <p className="text-sm text-ink-700">或點右上角「⋯」，選「用外部瀏覽器開啟」。</p>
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
