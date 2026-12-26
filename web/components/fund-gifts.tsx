import { cloneElement, isValidElement, type ReactElement, type ReactNode } from "react";

import { formatMoney, formatRocDate } from "@/lib/format";
import { mergeSameGifts } from "@/lib/merge-gifts";
import type { OrgFundGift, PoliticianFundGift } from "@/lib/types";

import { PartyTag } from "./party-tag";
import { TextLink } from "./ui";

type Gift = OrgFundGift | PoliticianFundGift;

// 先列 10 筆，其餘收在「再看 N 筆」裡（同近期新聞的做法）
const SHOWN = 10;
// 手機先列 3 筆（LK-310）：同一位政治人物逐筆列下來，手機上一整屏都是同一個名字
const SHOWN_MOBILE = 3;

function GiftRow({ who, gift, count, note, className = "" }: { who: ReactNode; gift: Gift; count: number; note: string; className?: string }) {
  return (
    <li className={`py-2.5 first:pt-0 last:pb-0 md:flex md:items-baseline md:justify-between md:gap-4 ${className}`}>
      <p className="break-words text-ink-900">
        {who}
        <span className="ml-1.5 font-num whitespace-nowrap tabular-nums">{formatMoney(gift.amount)}</span>
        {count > 1 && <span className="ml-1.5 font-num whitespace-nowrap tabular-nums">× {count} 筆</span>}
      </p>
      <p className="mt-0.5 shrink-0 text-xs text-ink-600 md:mt-0">
        <span className="font-num tabular-nums">{formatRocDate(gift.gift_date)}</span>
        <span aria-hidden className="mx-1.5 text-ink-300">·</span>
        {note}
        {count > 1 && (
          <>
            <span aria-hidden className="mx-1.5 text-ink-300">·</span>
            <span className="whitespace-nowrap">原始申報即為 {count} 筆</span>
          </>
        )}
      </p>
    </li>
  );
}

function More({ rows, className }: { rows: ReactNode[]; className: string }) {
  if (rows.length === 0) return null;
  return (
    <details className={`group mt-2.5 border-t border-ink-100 pt-2.5 ${className}`}>
      <summary className="cursor-pointer list-none text-sm font-medium text-brand-800 hover:text-brand-950 group-open:mb-2.5">
        <span className="group-open:hidden">再看 {rows.length} 筆</span>
        <span className="hidden group-open:inline">收起</span>
      </summary>
      <ul className="divide-y divide-ink-100">{rows}</ul>
    </details>
  );
}

function Section({ gifts, title, rows }: { gifts: Gift[]; title: string; rows: ReactNode[] }) {
  return (
    <section aria-labelledby="fund-gifts-title" className="surface p-4 sm:p-5">
      <h2 id="fund-gifts-title" className="font-display text-lg font-bold text-ink-900">
        {title}
      </h2>
      <p className="mt-1 text-xs text-ink-600">選舉後用剩的政治獻金捐給公益團體，向監察院申報的紀錄；不算進捐款金額。</p>
      {/* 電腦版照舊列 10 筆；手機只列 3 筆，第 4～10 筆藏起來、改收進手機版的「再看」（兩份各只在自己的寬度出現） */}
      <ul className="mt-3 divide-y divide-ink-100">
        {rows.slice(0, SHOWN).map((row, i) => {
          // 手機上第 3 筆就是看得到的最後一筆：底部留白與分隔線比照最後一筆（last:pb-0、divide 不畫最後一條）
          const cls = i >= SHOWN_MOBILE ? "max-md:hidden" : i === SHOWN_MOBILE - 1 ? "max-md:border-b-0 max-md:pb-0" : "";
          return cls && isValidElement(row) ? cloneElement(row as ReactElement<{ className?: string }>, { className: cls }) : row;
        })}
      </ul>
      <More rows={rows.slice(SHOWN)} className="max-md:hidden" />
      <More rows={rows.slice(SHOWN_MOBILE)} className="md:hidden" />
      <p className="mt-3 text-xs text-ink-600">
        來源：<TextLink href={gifts[0].dataset_url}>{gifts[0].source}</TextLink>
      </p>
    </section>
  );
}

/** 組織頁「政治人物以政治獻金捐贈」（LK-226） */
export function OrgFundGifts({ gifts }: { gifts: OrgFundGift[] }) {
  return (
    <Section
      gifts={gifts}
      title="政治人物以政治獻金捐贈"
      rows={mergeSameGifts(gifts, (g) => `${g.politician_id ?? ""}|${g.title}|${g.declarant}`).map(({ gift: g, count }, i) => {
        const name = `${g.title} ${g.declarant}`;
        return (
          <GiftRow
            key={`${g.declarant}-${g.gift_date}-${i}`}
            who={
              <>
                {g.politician_id ? <TextLink href={`/politicians/${g.politician_id}`}>{name}</TextLink> : name}
                <PartyTag party={g.party} className="ml-1.5" />
              </>
            }
            gift={g}
            count={count}
            note={g.election}
          />
        );
      })}
    />
  );
}

/** 政治人物頁「政治獻金賸餘捐贈」（LK-226）：受贈方是站上組織就連組織頁 */
export function PoliticianFundGifts({ gifts }: { gifts: PoliticianFundGift[] }) {
  return (
    <Section
      gifts={gifts}
      title="政治獻金賸餘捐贈"
      // 只看受贈方名稱、不看統編：同一天同一筆的兩列，有的原始申報漏填其中一列的統編
      rows={mergeSameGifts(gifts, (g) => `${g.report}|${g.recipient_name}`).map(({ gift: g, count }, i) => (
        <GiftRow
          key={`${g.recipient_name}-${g.gift_date}-${i}`}
          who={
            <>
              捐給{" "}
              {g.recipient_org_ubn ? <TextLink href={`/orgs/${g.recipient_org_ubn}`}>{g.recipient_name}</TextLink> : g.recipient_name}
            </>
          }
          gift={g}
          count={count}
          note={g.election}
        />
      ))}
    />
  );
}
