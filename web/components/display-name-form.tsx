"use client";

import { useState } from "react";

import { ApiError, api } from "@/lib/client-api";
import type { Me } from "@/lib/types";

import { useAuth } from "./auth-provider";
import { BusyLabel } from "./button-feedback";

const MAX = 30;

/** 第一次用 Google 登入後設定顯示名稱（LK-163）：預填 Google 名字、可改，1～30 字。 */
export function DisplayNameForm({ onSaved }: { onSaved?: (user: Me) => void }) {
  const { user, setUser } = useAuth();
  const [name, setName] = useState(user?.suggested_name || user?.display_name || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const trimmed = name.trim();
  const canSave = trimmed.length > 0 && trimmed.length <= MAX && !busy;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!canSave) return;
    setBusy(true);
    setError("");
    try {
      const r = await api<{ user: Me }>("/api/auth/profile", { method: "POST", body: { display_name: trimmed } });
      setUser(r.user);
      onSaved?.(r.user);
    } catch (err) {
      setError(err instanceof ApiError ? (err.fields.display_name?.[0] ?? err.message) : "儲存失敗，請再試一次");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-3" noValidate>
      <label className="block text-sm">
        <span className="mb-1 block font-medium text-ink-700">顯示名稱</span>
        <input
          type="text"
          autoComplete="nickname"
          maxLength={MAX}
          value={name}
          onChange={(e) => setName(e.target.value)}
          className="w-full rounded-xl border border-ink-300 bg-white px-3 py-2 text-sm text-ink-900 focus:border-brand-600 focus:outline-none aria-invalid:border-red-600"
          aria-invalid={error ? true : undefined}
          aria-describedby="display-name-hint"
        />
        <span id="display-name-hint" className="mt-1 block text-xs text-ink-500">
          這個名字會公開顯示在留言上，Email 不會公開。
        </span>
      </label>
      {error && (
        <p role="alert" className="text-sm text-red-800">
          {error}
        </p>
      )}
      <button
        type="submit"
        disabled={!canSave}
        className="rounded-xl bg-brand-400 px-4 py-2 text-sm font-semibold text-brand-900 hover:bg-brand-300 disabled:cursor-not-allowed disabled:bg-ink-300 disabled:text-ink-600"
      >
        {busy ? <BusyLabel>儲存中…</BusyLabel> : "儲存"}
      </button>
    </form>
  );
}
