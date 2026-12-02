"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { api, ApiError } from "@/lib/client-api";

import { useAuth } from "./auth-provider";

const BUTTON =
  "inline-flex min-h-11 items-center gap-2 rounded-full px-4 py-1.5 text-sm font-semibold ring-1 ring-inset transition-colors active:scale-[0.98] disabled:opacity-60 sm:min-h-9";

function BellIcon({ filled }: { filled: boolean }) {
  return (
    <svg viewBox="0 0 24 24" className="h-4 w-4" aria-hidden fill={filled ? "currentColor" : "none"} stroke="currentColor" strokeWidth={2}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.94 1.94 0 0 0 3.4 0" />
    </svg>
  );
}

/** 組織頁的「關注」（LK-187）：有新裁罰、新清冊或報告、新勸募許可時寄信。沒登入按下去先去登入，登入完回這一頁。 */
export function FollowButton({ ubn }: { ubn: string }) {
  const { user, loading } = useAuth();
  const [following, setFollowing] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [justFollowed, setJustFollowed] = useState(false);

  useEffect(() => {
    if (!user) return;
    let alive = true;
    api<{ following: boolean }>(`/api/orgs/${ubn}/follow`)
      .then((r) => alive && setFollowing(r.following))
      .catch(() => alive && setFollowing(false));
    return () => {
      alive = false;
    };
  }, [user, ubn]);

  if (loading || (user && following === null)) {
    return <span className="skeleton-shine inline-block h-11 w-24 rounded-full bg-ink-100 sm:h-9" aria-hidden />;
  }

  if (!user) {
    return (
      <Link
        href={`/login?next=${encodeURIComponent(`/orgs/${ubn}`)}`}
        className={`${BUTTON} bg-white text-brand-900 ring-brand-300 hover:bg-brand-50`}
      >
        <BellIcon filled={false} />
        關注
      </Link>
    );
  }

  const toggle = async () => {
    setBusy(true);
    setError("");
    try {
      const r = await api<{ following: boolean }>(`/api/orgs/${ubn}/follow`, { method: following ? "DELETE" : "POST" });
      setJustFollowed(r.following);
      setFollowing(r.following);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "沒有成功，請再試一次");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="inline-flex flex-col items-start gap-1">
      <button
        type="button"
        onClick={toggle}
        disabled={busy}
        aria-pressed={!!following}
        className={
          following
            ? `${BUTTON} bg-brand-50 text-brand-900 ring-brand-300 hover:bg-white`
            : `${BUTTON} bg-white text-brand-900 ring-brand-300 hover:bg-brand-50`
        }
      >
        <BellIcon filled={!!following} />
        {following ? "已關注" : "關注"}
      </button>
      {justFollowed && (
        <p role="status" className="text-sm text-ink-700">
          有新裁罰或新資料時寄信到 {user.email}・<Link href="/watch" className="text-brand-800 underline underline-offset-2">我的關注</Link>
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
