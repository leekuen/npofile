import type { ReactNode } from "react";

import { formatMoney, formatRocDate } from "@/lib/format";
import type { OrgFundGift, PoliticianFundGift } from "@/lib/types";

import { PartyTag } from "./party-tag";
import { TextLink } from "./ui";

type Gift = OrgFundGift | PoliticianFundGift;

// 先列 10 筆，其餘收在「再看 N 筆」裡（同近期新聞的做法）
const SHOWN = 10;

function GiftRow({ who, gift, note }: { who: ReactNode; gift: Gift; note: string }) {
  return (
    <li className="py-2.5 first:pt-0 last:pb-0 md:flex md:items-baseline md:justify-between md:gap-4">
      <p className="break-words text-ink-900">
        {who}
        <span className="ml-1.5 font-num tabular-nums">{formatMoney(gift.amount)}</span>
      </p>
      <p className="mt-0.5 shrink-0 text-xs text-ink-600 md:mt-0">
        <span className="font-num tabular-nums">{formatRocDate(gift.gift_date)}</span>
        <span aria-hidden className="mx-1.5 text-ink-300">·</span>
        {note}
      </p>
    </li>
  );
}

function Section({ gifts, title, rows }: { gifts: Gift[]; title: string; rows: ReactNode[] }) {
  const more = rows.slice(SHOWN);
  return (
    <section aria-labelledby="fund-gifts-title" className="surface p-4 sm:p-5">
      <h2 id="fund-gifts-title" className="font-display text-lg font-bold text-ink-900">
        {title}
      </h2>
      <p className="mt-1 text-xs text-ink-600">選舉後用剩的政治獻金捐給公益團體，向監察院申報的紀錄；不算進捐款金額。</p>
      <ul className="mt-3 divide-y divide-ink-100">{rows.slice(0, SHOWN)}</ul>
      {more.length > 0 && (
        <details className="group mt-2.5 border-t border-ink-100 pt-2.5">
          <summary className="cursor-pointer list-none text-sm font-medium text-brand-800 hover:text-brand-950 group-open:mb-2.5">
            <span className="group-open:hidden">再看 {more.length} 筆</span>
            <span className="hidden group-open:inline">收起</span>
          </summary>
          <ul className="divide-y divide-ink-100">{more}</ul>
        </details>
      )}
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
      rows={gifts.map((g, i) => {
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
      rows={gifts.map((g, i) => (
        <GiftRow
          key={`${g.recipient_name}-${g.gift_date}-${i}`}
          who={
            <>
              捐給{" "}
              {g.recipient_org_ubn ? <TextLink href={`/orgs/${g.recipient_org_ubn}`}>{g.recipient_name}</TextLink> : g.recipient_name}
            </>
          }
          gift={g}
          note={g.election}
        />
      ))}
    />
  );
}
