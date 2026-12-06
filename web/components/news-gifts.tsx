import type { ReactNode } from "react";

import { formatRocDate } from "@/lib/format";
import type { OrgNewsGift, RecipientNewsGift } from "@/lib/types";

import { newsDate } from "./org-news";
import { PartyTag } from "./party-tag";
import { TextLink } from "./ui";

type Gift = OrgNewsGift | RecipientNewsGift;

/** 新聞寫的金額或物資；兩樣都有就並列 */
function what(g: Gift): string {
  return [g.amount_text, g.goods].filter(Boolean).join("、");
}

/** 組織頁的捐款方：政治人物連到政治人物頁（前面帶稱呼），企業連到企業頁，組織連到組織頁，其他照新聞寫法 */
function donor(g: OrgNewsGift): ReactNode {
  if (g.politician) {
    return (
      <>
        <TextLink href={`/politicians/${g.politician.id}`}>
          {g.politician.title} {g.politician.name}
        </TextLink>
        <PartyTag party={g.politician.party} className="ml-1.5" />
      </>
    );
  }
  if (g.donor_id) return <TextLink href={`/donors/${g.donor_id}`}>{g.donor_name}</TextLink>;
  if (g.donor_ubn) return <TextLink href={`/orgs/${g.donor_ubn}`}>{g.donor_name}</TextLink>;
  return g.donor_name;
}

function GiftRow({ who, gift }: { who: ReactNode; gift: Gift }) {
  return (
    <li className="py-2.5 first:pt-0 last:pb-0 md:flex md:items-baseline md:justify-between md:gap-4">
      <p className="break-words text-ink-900">
        {who}
        {what(gift) && <span className="ml-1.5 font-num tabular-nums">{what(gift)}</span>}
      </p>
      <p className="mt-0.5 shrink-0 text-xs text-ink-600 md:mt-0">
        <span className="font-num tabular-nums">{gift.gift_date ? formatRocDate(gift.gift_date) : newsDate(gift.published_at)}</span>
        <span aria-hidden className="mx-1.5 text-ink-300">·</span>
        {gift.media}{" "}
        <TextLink href={gift.url}>原文</TextLink>
      </p>
    </li>
  );
}

function Section({ id, title, report, children }: { id: string; title: string; report: boolean; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="surface p-4 sm:p-5">
      <h2 id={id} className="font-display text-lg font-bold text-ink-900">
        {title}
      </h2>
      <p className="mt-1 text-xs text-ink-600">AI 從新聞標題與前言整理，可能有誤；不算進捐款金額。</p>
      <ul className="mt-3 divide-y divide-ink-100">{children}</ul>
      {report && (
        <p className="mt-3 text-xs text-ink-500">
          有誤可<TextLink href="#comments-title">留言回報</TextLink>。
        </p>
      )}
    </section>
  );
}

/** 組織頁「新聞提到的捐贈」（LK-116、LK-227）：誰捐了多少，連回原新聞 */
export function OrgNewsGifts({ gifts }: { gifts: OrgNewsGift[] }) {
  return (
    <Section id="news-gifts-title" title="新聞提到的捐贈" report>
      {gifts.map((g) => (
        <GiftRow key={`${g.url}-${g.donor_name}`} who={donor(g)} gift={g} />
      ))}
    </Section>
  );
}

/** 政治人物頁「新聞提到的公益捐款」（LK-227）：捐給哪個組織 */
export function RecipientNewsGifts({ gifts, title }: { gifts: RecipientNewsGift[]; title: string }) {
  return (
    <Section id="news-gifts-title" title={title} report={false}>
      {gifts.map((g) => (
        <GiftRow
          key={`${g.url}-${g.recipient_ubn}`}
          who={<>捐給 <TextLink href={`/orgs/${g.recipient_ubn}`}>{g.recipient_name}</TextLink></>}
          gift={g}
        />
      ))}
    </Section>
  );
}
