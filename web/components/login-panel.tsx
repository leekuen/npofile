"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect } from "react";

import { safeNext } from "@/lib/safe-url";

import { useAuth } from "./auth-provider";
import { DisplayNameForm } from "./display-name-form";
import { GoogleSignIn, LegalNotice } from "./google-sign-in";

/** /login（LK-163）：只有「用 Google 登入」；第一次登入先設顯示名稱，好了就回原本那一頁。 */
export function LoginPanel() {
  const router = useRouter();
  const next = safeNext(useSearchParams().get("next"));
  const { user, loading } = useAuth();
  const done = !!user && !user.needs_display_name;

  useEffect(() => {
    if (done) router.replace(next);
  }, [done, next, router]);

  if (loading || done) return <span className="skeleton-shine block h-10 w-full rounded-full bg-ink-100" aria-hidden />;

  if (user?.needs_display_name) {
    return (
      <div className="space-y-3">
        <h2 className="font-semibold text-ink-900">設定顯示名稱</h2>
        <DisplayNameForm />
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <GoogleSignIn />
      <LegalNotice />
    </div>
  );
}
