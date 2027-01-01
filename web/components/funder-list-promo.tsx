import Link from "next/link";
import { connection } from "next/server";
import { Suspense } from "react";

import { formatNumber } from "@/lib/format";
import { FUNDER_LIST_EDITION, FUNDER_LIST_REFUND_AFTER, FUNDER_LIST_REFUND_BEFORE, funderListOffer } from "@/lib/funder-list";
import { taipeiTodayIso } from "@/lib/give";
import { SITE_EMAIL } from "@/lib/site";

import { TextLink } from "./ui";

/** 企業捐款名單的價格（LK-383）：照台灣今天的日期算，所以要在請求時才算，用的地方包 Suspense */
export async function FunderListPriceTag({ dark, className = "" }: { dark?: boolean; className?: string }) {
  await connection();
  const { price, laterPrice } = funderListOffer(taipeiTodayIso());
  return (
    <span className={`flex flex-wrap items-center gap-x-2 gap-y-1 text-sm ${dark ? "text-white/85" : "text-ink-600"} ${className}`}>
      {laterPrice !== null && (
        <span className="rounded-full bg-amber-300 px-2 py-0.5 text-xs font-bold text-amber-950">新年優惠到 1/31</span>
      )}
      <span className={`font-bold ${dark ? "text-white" : "text-ink-900"}`}>{formatNumber(price)} 元</span>
      {laterPrice !== null && <span>2/1 起 {formatNumber(laterPrice)} 元</span>}
    </span>
  );
}

/** 退款規則全文：介紹頁的常見問題與服務條款共用，不要各寫各的 */
export function FunderListRefund() {
  return (
    <>
      {FUNDER_LIST_REFUND_BEFORE}請寫信到 <TextLink href={`mailto:${SITE_EMAIL}`}>{SITE_EMAIL}</TextLink>
      ，附上購買時的 Email，以我們寄出名單前收到信為準。{FUNDER_LIST_REFUND_AFTER}
    </>
  );
}

/** 名單＋提案模板的平面小圖：純裝飾 */
export function ListToProposalArt({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 320 220" aria-hidden className={className}>
      <path d="M18 46a10 10 0 0 1 10-10h46l12 14h86a10 10 0 0 1 10 10v128a10 10 0 0 1-10 10H28a10 10 0 0 1-10-10z" fill="var(--color-brand-400)" />
      <rect x="30" y="64" width="140" height="122" rx="8" fill="#fff" />
      {[0, 1, 2, 3].map((i) => (
        <g key={i}>
          <circle cx="46" cy={84 + i * 27} r="7" fill={i < 2 ? "var(--color-brand-500)" : "var(--color-ink-200)"} />
          {i < 2 && <path d={`M43 ${84 + i * 27}l2.500 2.500 4.500-5`} fill="none" stroke="#fff" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />}
          <rect x="60" y={77 + i * 27} width={[70, 58, 64, 48][i]} height="6" rx="3" fill="var(--color-ink-800)" opacity={i < 2 ? 1 : 0.35} />
          <rect x="60" y={87 + i * 27} width={[96, 72, 44, 28][i]} height="5" rx="2.500" fill="var(--color-brand-300)" opacity={i < 2 ? 1 : 0.5} />
        </g>
      ))}
      <path d="M180 118h28m-9-9 9 9-9 9" fill="none" stroke="#fcd34d" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" />
      <g transform="rotate(5 262 118)">
        <rect x="216" y="46" width="92" height="140" rx="8" fill="#fff" />
        <rect x="216" y="46" width="92" height="40" rx="8" fill="#fcd34d" />
        <rect x="228" y="58" width="46" height="7" rx="3.500" fill="var(--color-brand-900)" />
        <rect x="228" y="70" width="30" height="5" rx="2.500" fill="var(--color-brand-900)" opacity=".55" />
        {[100, 110, 120].map((y, i) => (
          <rect key={y} x="228" y={y} width={[68, 60, 40][i]} height="5" rx="2.500" fill="var(--color-ink-300)" />
        ))}
        <rect x="228" y="136" width="20" height="36" rx="4" fill="var(--color-brand-200)" />
        <rect x="252" y="146" width="20" height="26" rx="4" fill="var(--color-brand-400)" />
        <rect x="276" y="156" width="20" height="16" rx="4" fill="var(--color-brand-700)" />
      </g>
    </svg>
  );
}

/** 推廣卡（LK-383）：放在組織承辦人會來的頁面 */
export function FunderListPromo() {
  return (
    <Link
      href="/funder-list"
      className="group grid items-center gap-5 rounded-[1.25rem] bg-brand-900 p-5 text-white md:grid-cols-[minmax(0,1fr)_15rem] md:gap-8 md:p-7"
    >
      <span className="block">
        <span className="block font-display text-xl leading-snug font-extrabold md:text-2xl">找企業贊助，先看誰捐過你們這個領域</span>
        <span className="mt-2 block text-[0.9375rem] leading-relaxed text-white/85">
          {FUNDER_LIST_EDITION}：8 個領域，各挑好 50 家優先開發的對象，寫明推薦原因，聯絡窗口逐家查證。
        </span>
        <Suspense fallback={null}>
          <FunderListPriceTag dark className="mt-3" />
        </Suspense>
        <span className="mt-4 inline-flex min-h-11 items-center rounded-xl bg-brand-400 px-5 text-sm font-bold text-brand-900 group-hover:bg-brand-300">
          看企業捐款名單
        </span>
      </span>
      <ListToProposalArt className="w-full max-md:hidden" />
    </Link>
  );
}
