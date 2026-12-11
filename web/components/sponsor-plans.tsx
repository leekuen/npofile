"use client";

import Image from "next/image";
import { useState, type FormEvent, type ReactNode } from "react";
import { api } from "@/lib/client-api";

/** 贊助方案（LK-295）：按下去由後端向 Portaly 建結帳，再整頁導到 Portaly 結帳頁。
 * 代號與金額要跟 server/sponsor/plans.py 一致；順序是使用者定的「定錨」：單次 100 → 每月 100（推薦、放中間）→ 自訂金額。
 * 卡片上方的圖就是 Portaly 方案圖（brand/portaly-plans/），只裁插圖、不露圖上的字。 */
const CUSTOM_MIN = 50;
const CUSTOM_MAX = 100_000;
const QUICK = [200, 500, 1000] as const;

type PlanKey = "server" | "monthly" | "custom";

const BUTTON =
  "inline-flex min-h-11 w-full items-center justify-center rounded-xl px-4 text-sm font-semibold disabled:cursor-not-allowed disabled:bg-ink-300 disabled:text-ink-600";
const PRIMARY = `${BUTTON} bg-brand-400 text-brand-900 hover:bg-brand-300`;
const SECONDARY = `${BUTTON} border border-brand-400 bg-white text-brand-900 hover:bg-brand-50 disabled:border-ink-300`;

function PlanCard({
  id,
  image,
  title,
  featured = false,
  children,
}: {
  id: string;
  image: string;
  title: string;
  featured?: boolean;
  children: ReactNode;
}) {
  return (
    <section
      aria-labelledby={id}
      className={`relative flex flex-col overflow-hidden rounded-2xl bg-white ${
        featured ? "shadow-lg ring-2 ring-brand-500" : "border border-ink-200"
      }`}
    >
      {featured && (
        <span className="absolute top-3 right-3 z-10 rounded-full bg-brand-400 px-3 py-1 text-xs font-bold text-brand-900">
          推薦
        </span>
      )}
      <div className="relative aspect-[3/1] bg-brand-900 md:aspect-[2/1]">
        <Image src={image} alt="" fill sizes="(min-width: 768px) 33vw, 100vw" className="object-cover object-[center_45%] md:object-[center_29%]" />
      </div>
      <div className="flex flex-1 flex-col gap-3 p-5">
        <h2 id={id} className="font-display text-lg font-extrabold text-ink-900">
          {title}
        </h2>
        {children}
      </div>
    </section>
  );
}

function Price({ amount, cadence }: { amount: string; cadence: string }) {
  return (
    <p className="text-ink-900">
      <span className="font-display text-4xl font-extrabold tabular-nums">{amount}</span>
      <span className="ml-1 text-base font-semibold">元</span>
      <span className="ml-2 text-sm text-ink-600">{cadence}</span>
    </p>
  );
}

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
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5 md:grid-cols-3 md:items-stretch">
      <PlanCard id="plan-server" image="/support/plan-server-100.png" title="贊助伺服器營運">
        <Price amount="100" cadence="單次" />
        <p className="text-sm leading-relaxed text-ink-700">伺服器、網域與資料爬取的費用。</p>
        <div className="mt-auto space-y-2 pt-2">
          <button type="button" onClick={() => go("server")} disabled={busy !== null} className={SECONDARY}>
            {busy === "server" ? "前往付款頁…" : "贊助 100 元"}
          </button>
          {errorFor("server")}
        </div>
      </PlanCard>

      <PlanCard id="plan-monthly" image="/support/plan-monthly-100.png" title="贊助每月人工維運" featured>
        <Price amount="100" cadence="每月" />
        <p className="text-sm leading-relaxed text-ink-700">核對資料、處理錯誤回報、補齊組織的財報與年報。隨時可以取消。</p>
        <div className="mt-auto space-y-2 pt-2">
          <button type="button" onClick={() => go("monthly")} disabled={busy !== null} className={PRIMARY}>
            {busy === "monthly" ? "前往付款頁…" : "每月贊助 100 元"}
          </button>
          {errorFor("monthly")}
        </div>
      </PlanCard>

      <PlanCard id="plan-custom" image="/support/plan-custom.png" title="自訂金額">
        <form onSubmit={submitCustom} className="flex flex-1 flex-col gap-3">
          <div className="flex gap-2" role="group" aria-label="常用金額">
            {QUICK.map((q) => (
              <button
                key={q}
                type="button"
                onClick={() => setAmount(String(q))}
                aria-pressed={amount === String(q)}
                className="min-h-11 flex-1 rounded-xl border border-ink-300 bg-white text-sm font-semibold text-ink-800 tabular-nums hover:border-brand-500 aria-pressed:border-brand-600 aria-pressed:bg-brand-100 aria-pressed:text-brand-900 aria-pressed:ring-1 aria-pressed:ring-brand-600"
              >
                {q.toLocaleString()}
              </button>
            ))}
          </div>
          <label className="block text-sm">
            <span className="mb-1 block font-medium text-ink-700">或輸入金額（元）</span>
            <input
              inputMode="numeric"
              pattern="[0-9]*"
              value={amount}
              onChange={(e) => setAmount(e.target.value.replace(/[^\d]/g, ""))}
              aria-describedby="custom-range"
              aria-invalid={amount !== "" && !amountOk ? true : undefined}
              className="w-0 min-w-full rounded-xl border border-ink-300 bg-white px-3 py-2 text-base tabular-nums focus:border-brand-600 focus:outline-none"
            />
          </label>
          <p id="custom-range" className={`text-xs ${amount !== "" && !amountOk ? "text-red-800" : "text-ink-600"}`}>
            {CUSTOM_MIN}～{CUSTOM_MAX.toLocaleString()} 元，單次
          </p>
          <div className="mt-auto space-y-2 pt-2">
            <button type="submit" disabled={busy !== null || !amountOk} className={SECONDARY}>
              {busy === "custom" ? "前往付款頁…" : amountOk ? `贊助 ${value.toLocaleString()} 元` : "贊助"}
            </button>
            {errorFor("custom")}
          </div>
        </form>
      </PlanCard>
    </div>
  );
}
