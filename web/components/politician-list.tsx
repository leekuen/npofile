import Link from "next/link";

import { formatMoney, formatNumber } from "@/lib/format";
import { inPartyGroup, type PartyGroup, partyGroups } from "@/lib/party";
import { readRound, roundOf } from "@/lib/rounds";
import { ApiUnavailableError, listPoliticianOrgs, listPoliticians } from "@/lib/server-api";
import type { PoliticianListRow } from "@/lib/types";

import { HeroSearch } from "./page-hero";
import { pickOrgs, PoliticianOrgs } from "./politician-orgs";
import { PartyTag } from "./party-tag";
import { EmptyState, ErrorBox, Skeleton, TextLink } from "./ui";

type Search = Record<string, string | string[] | undefined>;

export function readQ(sp: Search): string {
  const v = sp.q;
  return (Array.isArray(v) ? v[0] : (v ?? "")).trim().slice(0, 50);
}

function readParty(sp: Search): string {
  const v = sp.party;
  return (Array.isArray(v) ? v[0] : (v ?? "")).trim().slice(0, 30);
}

function listHref(q: string, party: string, round = 0): string {
  const sp = new URLSearchParams();
  if (q) sp.set("q", q);
  if (party) sp.set("party", party);
  // LK-239：跟著政治人物一起捐的第幾輪（0 不寫）；換政黨的連結不帶，回第 1 輪
  if (round > 0) sp.set("orgs_round", String(round));
  const s = sp.toString();
  return s ? `/politicians?${s}` : "/politicians";
}

/** 依政黨切換（LK-233）：全部＋人數夠多的政黨（色點＋簡稱＋人數）＋「其他」。保留名字篩選；選中的那顆深底白字 */
function PartySwitch({ groups, total, q, current }: { groups: PartyGroup[]; total: number; q: string; current: string }) {
  const items = [{ key: "", label: "全部", color: null as string | null, count: total }, ...groups.map((g) => ({ ...g, label: g.key }))];
  return (
    <nav aria-label="依政黨切換">
      <ul className="flex flex-wrap gap-2 text-sm">
        {items.map((g) => {
          const active = g.key === current;
          return (
            <li key={g.key || "all"}>
              <Link
                href={listHref(q, g.key)}
                aria-current={active ? "page" : undefined}
                className={`inline-flex min-h-11 items-center gap-1.5 rounded-full border px-3.5 py-1 transition-colors md:min-h-0 ${
                  active ? "border-brand-900 bg-brand-900 font-bold text-white" : "border-ink-200 bg-white text-ink-800 hover:border-ink-400"
                }`}
              >
                {g.color && <span aria-hidden className="size-2.5 shrink-0 rounded-full ring-1 ring-white/70" style={{ backgroundColor: g.color }} />}
                {g.label}
                <span className={`tabular-nums ${active ? "text-white/80" : "text-ink-500"}`}>{formatNumber(g.count)}</span>
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

/** 色帶裡的名字篩選（LK-229） */
export async function PoliticianSearchForm({ searchParams }: { searchParams: Promise<Search> }) {
  const sp = await searchParams;
  const q = readQ(sp);
  const party = readParty(sp);
  return (
    <form key={q} action="/politicians" method="get" role="search" className="max-w-2xl">
      {/* LK-233：換名字時留在同一個政黨 */}
      {party && <input type="hidden" name="party" value={party} />}
      <HeroSearch id="politician-q" label="政治人物姓名" defaultValue={q} placeholder="例：王小明" submit="查詢" />
    </form>
  );
}

/** 收錄範圍（LK-253）：列表最前面反黃說明只收哪兩種紀錄、對外宣布的捐款（例：捐一個月薪水）不收 */
export function PoliticianScopeNote() {
  return (
    <aside aria-label="收錄範圍" className="rounded-lg border-l-4 border-yellow-500 bg-yellow-100 p-4 text-ink-950 sm:p-5">
      <p className="font-bold">這裡只收錄兩種有公開出處、對得到受贈單位與金額的紀錄：</p>
      <ul className="mt-2 list-disc space-y-1 pl-5 text-sm font-semibold">
        <li>
          <mark className="bg-yellow-300 px-0.5 text-ink-950">政治獻金賸餘捐贈</mark>
          ：選後用剩的政治獻金捐給公益團體，向監察院申報的紀錄（每月從政府資料開放平臺同步）
        </li>
        <li>新聞報導提到、以公職或參選人身分捐給本站組織的款項</li>
      </ul>
      <p className="mt-3 text-sm font-semibold">
        <mark className="bg-yellow-300 px-0.5 text-ink-950">沒有收錄：</mark>
        政治人物自己對外說明的捐款，例如「捐出一個月薪水」：這類說法沒有受贈單位與金額的公開紀錄，沒辦法完整對應。列表上沒有的人，不代表沒捐過。
      </p>
    </aside>
  );
}

/** 一列：名字（連政治人物頁）、稱呼、政黨標籤（LK-230）、各來源（0 筆不寫）。LK-253 起政治獻金寫賸餘捐出總額；不排名次 */
function Row({ p }: { p: PoliticianListRow }) {
  const counts = [
    p.fund_count > 0 && `政治獻金賸餘捐出 ${formatMoney(p.fund_total)}（${formatNumber(p.fund_count)} 筆）`,
    p.news_count > 0 && `新聞 ${formatNumber(p.news_count)} 筆`,
  ].filter(Boolean);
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
  const sp = await searchParams;
  const q = readQ(sp);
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
  // LK-233：有哪幾個政黨按鈕看全部名單（名字篩選後人少，也不會全被併進「其他」）；按鈕上的人數算名字篩選後的
  const all = q ? await listPoliticians({}).catch(() => rows) : rows;
  const groups = partyGroups(all.map((p) => p.party));
  const asked = readParty(sp);
  const party = groups.some((g) => g.key === asked) ? asked : "";
  const counted = groups
    .map((g) => ({ ...g, count: rows.filter((p) => inPartyGroup(p.party, g.key, groups)).length }))
    .filter((g) => g.count > 0 || g.key === party);
  const shown = party ? rows.filter((p) => inPartyGroup(p.party, party, groups)) : rows;
  // LK-235：跟著政治人物一起捐——查名字時不出現（那時是在找某個人）；讀不到就整段不出現，不擋列表
  const orgs = roundOf(q ? [] : pickOrgs(await listPoliticianOrgs().catch(() => []), party, groups), readRound(sp.orgs_round));
  return (
    <section aria-label="政治人物列表" className="space-y-4">
      {groups.length > 1 && <PartySwitch groups={counted} total={rows.length} q={q} current={party} />}
      <PoliticianOrgs pick={orgs} party={party} href={(round) => listHref(q, party, round)} />
      <p className="text-sm text-ink-700">
        {party ? `${party}共` : "共"} <strong className="tabular-nums">{formatNumber(shown.length)}</strong> 位
      </p>
      {shown.length === 0 ? (
        <EmptyState title={`${party}沒有名字有「${q}」的政治人物`}>
          <TextLink href={listHref(q, "")}>看全部政黨</TextLink>
        </EmptyState>
      ) : (
        <ul className="surface divide-y divide-ink-100 p-4 sm:p-5">
          {shown.map((p) => (
            <Row key={p.id} p={p} />
          ))}
        </ul>
      )}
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
