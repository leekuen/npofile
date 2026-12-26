import Image from "next/image";
import type { ReactNode } from "react";

/** 贊助方案（LK-295 起；LK-312 改成導到 Portaly 傳送門贊助頁）。
 * 2026-12-22 使用者決定不升級 Portaly 頂級（網站串接只有頂級能用），按鈕改連傳送門贊助頁、另開新分頁；
 * 傳送門頁沒有各方案的獨立網址，三顆都連同一頁，到那裡再選金額。傳送門也沒有每月方案，所以只剩三個單次。
 * 金額、權益要跟傳送門頁一致：一杯咖啡 100 → 資料守護者 200 → 年度夥伴 1,200。
 * 卡片上方的圖就是 Portaly 方案圖（brand/portaly-plans/v2，3:1、重點在正中間，裁兩側也不會切到）。 */
export const PORTAL_SUPPORT_URL = "https://portaly.cc/npofile/support";

type PlanInfo = {
  key: "coffee" | "guardian" | "annual";
  title: string;
  amount: number;
  perks: string[];
  image: string;
};

const PLANS: PlanInfo[] = [
  { key: "coffee", title: "一杯咖啡", amount: 100, perks: ["支持一次資料更新", "可選擇列名致謝名單或匿名"], image: "/support/plan-coffee-100-wide.png" },
  {
    key: "guardian",
    title: "資料守護者",
    amount: 200,
    perks: ["支持一個月的主機與網域費用", "列名致謝名單", "收到一封新功能與新資料來源的更新信"],
    image: "/support/plan-guardian-200-wide.png",
  },
  {
    key: "annual",
    title: "年度夥伴",
    amount: 1200,
    perks: ["支持一整年的營運", "列名致謝名單、收到每季更新信", "可優先建議新增的資料來源"],
    image: "/support/plan-annual-1200-wide.png",
  },
];

const BUTTON =
  "inline-flex min-h-11 w-full items-center justify-center rounded-xl border border-brand-400 bg-white px-4 text-sm font-semibold text-brand-900 hover:bg-brand-50";

function PlanCard({ id, image, title, children }: { id: string; image: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="relative flex flex-col overflow-hidden rounded-2xl border border-ink-200 bg-white">
      <div className="relative aspect-[3/1] bg-brand-900 md:aspect-[2/1]">
        <Image src={image} alt="" fill sizes="(min-width: 768px) 33vw, 100vw" className="object-cover" />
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

export function SponsorPlans() {
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5 md:grid-cols-3 md:items-stretch">
      {PLANS.map((p) => (
        <PlanCard key={p.key} id={`plan-${p.key}`} image={p.image} title={p.title}>
          <p className="text-ink-900">
            <span className="font-display text-4xl font-extrabold tabular-nums">{p.amount.toLocaleString()}</span>
            <span className="ml-1 text-base font-semibold">元</span>
            <span className="ml-2 text-sm text-ink-600">單次</span>
          </p>
          <ul className="space-y-1.5 text-sm leading-relaxed text-ink-700">
            {p.perks.map((perk) => (
              <li key={perk} className="flex gap-2">
                <span aria-hidden="true" className="text-brand-600">✓</span>
                <span>{perk}</span>
              </li>
            ))}
          </ul>
          <div className="mt-auto pt-2">
            <a
              href={PORTAL_SUPPORT_URL}
              target="_blank"
              rel="noopener noreferrer"
              aria-label={`到 Portaly 贊助 ${p.amount.toLocaleString()} 元（在新分頁開啟）`}
              className={BUTTON}
            >
              到 Portaly 贊助 {p.amount.toLocaleString()} 元
              <span aria-hidden="true" className="ml-1">↗</span>
            </a>
          </div>
        </PlanCard>
      ))}
    </div>
  );
}
