"use client";

import { useState, type FormEvent } from "react";
import { api } from "@/lib/client-api";
import { useTurnstile } from "./turnstile";

/** 每月贊助者取消／換卡（LK-295）：輸入 Email，後端有找到每月贊助才寄 Portaly 管理連結；回應一律同一句。 */
const FIELD =
  "w-0 min-w-full rounded-xl border border-ink-300 bg-white px-3 py-2 text-base focus:border-brand-600 focus:outline-none";

export function SponsorManageForm() {
  const [email, setEmail] = useState("");
  const [website, setWebsite] = useState(""); // 給機器人填的陷阱，畫面上藏起來
  const human = useTurnstile();
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const trimmed = email.trim();
  const canSend = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmed) && !sending && human.ready;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!canSend) return;
    setSending(true);
    setError("");
    try {
      const res = await api<{ message: string }>("/api/sponsor/manage", {
        method: "POST",
        body: { email: trimmed, website, turnstile: human.token },
      });
      setDone(res.message);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSending(false);
      human.reset();
    }
  }

  if (done) {
    return (
      <p role="status" className="text-sm text-emerald-800">
        {done}
      </p>
    );
  }

  return (
    <form onSubmit={submit} className="max-w-md space-y-3">
      <label className="block text-sm">
        <span className="mb-1 block font-medium text-ink-700">贊助時用的 Email</span>
        <input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} maxLength={254} className={FIELD} />
      </label>
      <label aria-hidden className="hidden">
        網站
        <input tabIndex={-1} autoComplete="off" value={website} onChange={(e) => setWebsite(e.target.value)} />
      </label>
      {human.widget}
      <button
        type="submit"
        disabled={!canSend}
        className="inline-flex min-h-11 items-center rounded-xl border border-brand-400 bg-white px-4 text-sm font-semibold text-brand-900 hover:bg-brand-50 disabled:cursor-not-allowed disabled:border-ink-300 disabled:text-ink-500"
      >
        {sending ? "寄送中…" : "寄管理連結給我"}
      </button>
      {error && (
        <p role="alert" className="text-sm text-red-800">
          {error}
        </p>
      )}
    </form>
  );
}
