"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { useAuth } from "./auth-provider";

export function AuthStatus() {
  const { user, loading, logout } = useAuth();
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  // 登入完回到原本那一頁。頁首在 layout、不在 Suspense 裡，不能用 usePathname（cacheComponents 預先產頁會失敗），點的當下才讀網址
  const goLogin = (e: React.MouseEvent) => {
    const here = window.location.pathname + window.location.search;
    if (here === "/" || here.startsWith("/login")) return;
    e.preventDefault();
    router.push(`/login?next=${encodeURIComponent(here)}`);
  };

  if (loading) return <span className="skeleton-shine h-5 w-20 rounded bg-ink-100" aria-hidden />;

  if (!user) {
    // LK-163：只剩 Google 登入，登入與註冊同一顆
    return (
      <Link href="/login" onClick={goLogin} className="rounded-full border border-ink-300 px-2.5 py-2 text-sm font-medium whitespace-nowrap text-ink-800 hover:bg-ink-50 sm:px-3">
        登入
      </Link>
    );
  }

  return (
    <div className="flex items-center gap-2 text-sm">
      {user.needs_display_name ? (
        <Link href="/login" onClick={goLogin} className="text-brand-800 underline underline-offset-2 whitespace-nowrap">
          設定名稱
        </Link>
      ) : (
        // 手機頁首放不下名字＋「我的申請」＋登出：有申請時手機先藏名字，頁首維持一列（LK-223）
        <span
          className={`max-w-[6rem] truncate text-ink-700 md:inline md:max-w-[10rem] ${user.has_org_applications ? "hidden" : ""}`}
          title={user.display_name}
        >
          {user.display_name}
        </span>
      )}
      {/* LK-223：送過申請收錄才出現；沒申請過的帳號頁首跟以前一樣 */}
      {user.has_org_applications && (
        <Link href="/orgs/apply/mine" className="rounded-full px-2 py-2 whitespace-nowrap text-ink-700 hover:bg-ink-100 md:px-3">
          我的申請
        </Link>
      )}
      <button
        type="button"
        disabled={busy}
        onClick={async () => {
          setBusy(true);
          try {
            await logout();
          } finally {
            setBusy(false);
          }
        }}
        className="rounded-full px-3 py-2 text-ink-700 hover:bg-ink-100 disabled:opacity-50"
      >
        登出
      </button>
    </div>
  );
}
