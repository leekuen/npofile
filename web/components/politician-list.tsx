import Link from "next/link";

import { formatNumber } from "@/lib/format";
import { ApiUnavailableError, listPoliticians } from "@/lib/server-api";
import type { PoliticianListRow } from "@/lib/types";

import { HeroSearch } from "./page-hero";
import { PartyTag } from "./party-tag";
import { EmptyState, ErrorBox, Skeleton, TextLink } from "./ui";

type Search = Record<string, string | string[] | undefined>;

export function readQ(sp: Search): string {
  const v = sp.q;
  return (Array.isArray(v) ? v[0] : (v ?? "")).trim().slice(0, 50);
}

/** 色帶裡的名字篩選（LK-229） */
export async function PoliticianSearchForm({ searchParams }: { searchParams: Promise<Search> }) {
  const q = readQ(await searchParams);
  return (
    <form key={q} action="/politicians" method="get" role="search" className="max-w-2xl">
      <HeroSearch id="politician-q" label="政治人物姓名" defaultValue={q} placeholder="例：王小明" submit="查詢" />
    </form>
  );
}

/** 一列：名字（連政治人物頁）、稱呼、政黨標籤（LK-230）、各來源筆數（0 筆不寫）。不寫金額、不排名次 */
function Row({ p }: { p: PoliticianListRow }) {
  const counts = [p.fund_count > 0 && `政治獻金 ${formatNumber(p.fund_count)} 筆`, p.news_count > 0 && `新聞 ${formatNumber(p.news_count)} 筆`].filter(Boolean);
  return (
    <li className="py-3 first:pt-0 last:pb-0 md:flex md:items-baseline md:justify-between md:gap-4">
      <p className="min-w-0">
        <Link href={`/politicians/${p.id}`} className="font-semibold text-brand-800 underline-offset-2 hover:text-brand-950 hover:underline">
          {p.name}
        </Link>
        {p.title && <span className="ml-2 text-sm text-ink-700">{p.title}</span>}
        <PartyTag party={p.party} className="ml-2" />
      </p>
      <p className="mt-0.5 shrink-0 text-sm text-ink-600 tabular-nums md:mt-0">{counts.join("、")}</p>
    </li>
  );
}

/** 政治人物列表（LK-229）：只列有公開捐款紀錄的人，排序照後端（在任名冊在前、由申報建檔的參選人在後） */
export async function PoliticianList({ searchParams }: { searchParams: Promise<Search> }) {
  const q = readQ(await searchParams);
  let rows: PoliticianListRow[];
  try {
    rows = await listPoliticians({ q });
  } catch (e) {
    if (e instanceof ApiUnavailableError) {
      return <ErrorBox title="目前讀不到政治人物資料">資料服務暫時沒有回應，請稍後重新整理。</ErrorBox>;
    }
    throw e;
  }
  if (rows.length === 0) {
    return q ? (
      <EmptyState title={`找不到名字有「${q}」的政治人物`}>
        只列出有公開捐款紀錄的人。<TextLink href="/politicians">看全部</TextLink>
      </EmptyState>
    ) : (
      <EmptyState title="還沒有政治人物的捐款紀錄" />
    );
  }
  return (
    <section aria-label="政治人物列表" className="space-y-4">
      <p className="text-sm text-ink-700">
        共 <strong className="tabular-nums">{formatNumber(rows.length)}</strong> 位
      </p>
      <ul className="surface divide-y divide-ink-100 p-4 sm:p-5">
        {rows.map((p) => (
          <Row key={p.id} p={p} />
        ))}
      </ul>
    </section>
  );
}

export function PoliticianListSkeleton() {
  return (
    <div className="surface space-y-3 p-4 sm:p-5" aria-hidden>
      {Array.from({ length: 6 }, (_, i) => (
        <Skeleton key={i} className="h-5 w-2/3" />
      ))}
    </div>
  );
}
