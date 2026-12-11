"use client";

import { useState, type FormEvent } from "react";
import { api } from "@/lib/client-api";

/** 贊助方案（LK-295）：按下去由後端向 Portaly 建結帳，再整頁導到 Portaly 結帳頁。
 * 代號與金額要跟 server/sponsor/plans.py 一致；順序是使用者定的「定錨」：單次 100 → 每月 100 → 自訂金額。 */
const CUSTOM_MIN = 50;
const CUSTOM_MAX = 100_000;

const PLANS = [
  {
    key: "server",
    title: "贊助伺服器營運",
    price: "100 元",
    cadence: "單次",
    what: "伺服器、網域與資料爬取的費用。",
    cta: "贊助 100 元",
  },
  {
    key: "monthly",
    title: "贊助每月人工維運",
    price: "100 元",
    cadence: "每月",
    what: "核對資料、處理錯誤回報、補齊組織的財報與年報。隨時可以取消。",
    cta: "每月贊助 100 元",
  },
] as const;

type PlanKey = "server" | "monthly" | "custom";

const BUTTON =
  "inline-flex min-h-11 w-full items-center justify-center rounded-xl bg-brand-400 px-4 text-sm font-semibold text-brand-900 hover:bg-brand-300 disabled:cursor-not-allowed disabled:bg-ink-300 disabled:text-ink-600";

export function SponsorPlans() {
  const [busy, setBusy] = useState<PlanKey | null>(null);
  const [error, setError] = useState<{ plan: PlanKey; message: string } | null>(null);
  const [amount, setAmount] = useState("");
  const value = Number(amount);
  const amountOk = /^\d+$/.test(amount) && value >= CUSTOM_MIN && value <= CUSTOM_MAX;

  async function go(plan: PlanKey, custom?: number) {
    if (busy) return;
    setBusy(plan);
    setError(null);
    try {
      const { checkoutUrl } = await api<{ checkoutUrl: string }>("/api/sponsor/checkout", {
        method: "POST",
        body: custom === undefined ? { plan } : { plan, amount: custom },
      });
      window.location.assign(checkoutUrl);
    } catch (err) {
      setError({ plan, message: (err as Error).message });
      setBusy(null);
    }
  }

  function submitCustom(e: FormEvent) {
    e.preventDefault();
    if (amountOk) go("custom", value);
  }

  const errorFor = (plan: PlanKey) =>
    error?.plan === plan && (
      <p role="alert" className="text-sm text-red-800">
        {error.message}
      </p>
    );

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 md:grid-cols-3">
      {PLANS.map((p) => (
        <section key={p.key} aria-labelledby={`plan-${p.key}`} className="surface flex flex-col gap-3 p-5">
          <h2 id={`plan-${p.key}`} className="font-display text-lg font-extrabold text-ink-900">
            {p.title}
          </h2>
          <p className="text-ink-900">
            <span className="font-display text-3xl font-extrabold tabular-nums">{p.price}</span>
            <span className="ml-1.5 text-sm text-ink-600">{p.cadence}</span>
          </p>
          <p className="flex-1 text-sm leading-relaxed text-ink-700">{p.what}</p>
          <button type="button" onClick={() => go(p.key)} disabled={busy !== null} className={BUTTON}>
            {busy === p.key ? "前往付款頁…" : p.cta}
          </button>
          {errorFor(p.key)}
        </section>
      ))}
      <section aria-labelledby="plan-custom" className="surface flex flex-col gap-3 p-5">
        <h2 id="plan-custom" className="font-display text-lg font-extrabold text-ink-900">
          單次贊助
        </h2>
        <form onSubmit={submitCustom} className="flex flex-1 flex-col gap-3">
          <label className="block text-sm">
            <span className="mb-1 block font-medium text-ink-700">金額（元）</span>
            <input
              inputMode="numeric"
              pattern="[0-9]*"
              value={amount}
              onChange={(e) => setAmount(e.target.value.replace(/[^\d]/g, ""))}
              placeholder="例：500"
              aria-describedby="custom-range"
              aria-invalid={amount !== "" && !amountOk ? true : undefined}
              className="w-0 min-w-full rounded-xl border border-ink-300 bg-white px-3 py-2 text-base tabular-nums focus:border-brand-600 focus:outline-none"
            />
          </label>
          <p id="custom-range" className={`flex-1 text-sm ${amount !== "" && !amountOk ? "text-red-800" : "text-ink-600"}`}>
            {CUSTOM_MIN}～{CUSTOM_MAX.toLocaleString()} 元
          </p>
          <button type="submit" disabled={busy !== null || !amountOk} className={BUTTON}>
            {busy === "custom" ? "前往付款頁…" : amountOk ? `贊助 ${value.toLocaleString()} 元` : "贊助"}
          </button>
          {errorFor("custom")}
        </form>
      </section>
    </div>
  );
}
