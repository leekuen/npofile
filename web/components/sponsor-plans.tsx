"use client";

import Image from "next/image";
import { useState, type ReactNode } from "react";
import { api } from "@/lib/client-api";

/** 贊助方案（LK-295）：按下去由後端向 Portaly 建結帳，再整頁導到 Portaly 結帳頁。
 * 代號與金額要跟 server/sponsor/plans.py 一致。2026-12-17 起跟 Portaly 傳送門贊助頁一致：
 * 一杯咖啡 100 → 資料守護者 200 → 年度夥伴 1,200（單次）→ 每月守護 100（推薦）。
 * 卡片上方的圖就是 Portaly 方案圖（brand/portaly-plans/v2，3:1、重點在正中間，裁兩側也不會切到）。 */
type PlanKey = "coffee" | "guardian" | "annual" | "monthly";

type PlanInfo = {
  key: PlanKey;
  title: string;
  amount: number;
  cadence: string;
  perks: string[];
  featured?: boolean;
};

const PLANS: PlanInfo[] = [
  { key: "coffee", title: "一杯咖啡", amount: 100, cadence: "單次", perks: ["支持一次資料更新", "可選擇列名致謝名單或匿名"] },
  { key: "guardian", title: "資料守護者", amount: 200, cadence: "單次", perks: ["支持一個月的主機與網域費用", "列名致謝名單", "收到一封新功能與新資料來源的更新信"] },
  { key: "annual", title: "年度夥伴", amount: 1200, cadence: "單次", perks: ["支持一整年的營運", "列名致謝名單、收到每季更新信", "可優先建議新增的資料來源"] },
  { key: "monthly", title: "每月守護", amount: 100, cadence: "每月", perks: ["支持每月的人工維運：核對資料、處理錯誤回報、補齊財報", "列名致謝名單", "隨時可以取消"], featured: true },
];

const IMAGES: Record<PlanKey, string> = {
  coffee: "/support/plan-coffee-100-wide.png",
  guardian: "/support/plan-guardian-200-wide.png",
  annual: "/support/plan-annual-1200-wide.png",
  monthly: "/support/plan-monthly-100-wide.png",
};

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
        <Image src={image} alt="" fill sizes="(min-width: 1280px) 25vw, (min-width: 768px) 50vw, 100vw" className="object-cover" />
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

function Price({ amount, cadence }: { amount: number; cadence: string }) {
  return (
    <p className="text-ink-900">
      <span className="font-display text-4xl font-extrabold tabular-nums">{amount.toLocaleString()}</span>
      <span className="ml-1 text-base font-semibold">元</span>
      <span className="ml-2 text-sm text-ink-600">{cadence}</span>
    </p>
  );
}

export function SponsorPlans() {
  const [busy, setBusy] = useState<PlanKey | null>(null);
  const [error, setError] = useState<{ plan: PlanKey; message: string } | null>(null);

  async function go(plan: PlanKey) {
    if (busy) return;
    setBusy(plan);
    setError(null);
    try {
      const { checkoutUrl } = await api<{ checkoutUrl: string }>("/api/sponsor/checkout", {
        method: "POST",
        body: { plan },
      });
      window.location.assign(checkoutUrl);
    } catch (err) {
      setError({ plan, message: (err as Error).message });
      setBusy(null);
    }
  }

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5 md:grid-cols-2 md:items-stretch xl:grid-cols-4">
      {PLANS.map((p) => (
        <PlanCard key={p.key} id={`plan-${p.key}`} image={IMAGES[p.key]} title={p.title} featured={p.featured}>
          <Price amount={p.amount} cadence={p.cadence} />
          <ul className="space-y-1.5 text-sm leading-relaxed text-ink-700">
            {p.perks.map((perk) => (
              <li key={perk} className="flex gap-2">
                <span aria-hidden="true" className="text-brand-600">✓</span>
                <span>{perk}</span>
              </li>
            ))}
          </ul>
          <div className="mt-auto space-y-2 pt-2">
            <button type="button" onClick={() => go(p.key)} disabled={busy !== null} className={p.featured ? PRIMARY : SECONDARY}>
              {busy === p.key ? "前往付款頁…" : p.cadence === "每月" ? `每月贊助 ${p.amount} 元` : `贊助 ${p.amount.toLocaleString()} 元`}
            </button>
            {error?.plan === p.key && (
              <p role="alert" className="text-sm text-red-800">
                {error.message}
              </p>
            )}
          </div>
        </PlanCard>
      ))}
    </div>
  );
}
