import Link from "next/link";

import { formatNumber } from "@/lib/format";
import { inPartyGroup, OTHER_GROUP, type PartyGroup } from "@/lib/party";
import type { Round } from "@/lib/rounds";
import type { PoliticianOrg } from "@/lib/types";

import { PartyTag } from "./party-tag";
import { RerollButton } from "./reroll-button";
import { LevelBadge } from "./ui";

/** 每張卡最多列幾位政治人物（一輪幾張卡見 lib/rounds.ts，LK-239） */
const SHOWN_NAMES = 3;

/**
 * 選了政黨就只算那一黨（或「其他」）的人：人數多的在前，同人數看揭露層級、再看紀錄筆數（同後端）。
 * 沒選政黨就照後端的順序。回傳全部（LK-239「再推薦三個」依序切）。
 */
export function pickOrgs(orgs: PoliticianOrg[], party: string, groups: PartyGroup[]): PoliticianOrg[] {
  if (!party) return orgs;
  return orgs
    .map((o) => ({ ...o, politicians: o.politicians.filter((p) => inPartyGroup(p.party, party, groups)) }))
    .filter((o) => o.politicians.length > 0)
    .sort((a, b) => b.politicians.length - a.politicians.length || b.disclosure_level - a.disclosure_level || b.gift_count - a.gift_count);
}

function OrgCard({ org }: { org: PoliticianOrg }) {
  const names = org.politicians.slice(0, SHOWN_NAMES);
  const rest = org.politicians.length - names.length;
  return (
    <li>
      {/* 整張卡連到組織頁；裡面的政治人物名字不另外連，避免連結包連結 */}
      <Link
        href={`/orgs/${org.ubn}`}
        className="surface group flex h-full flex-col gap-3 p-4 transition-shadow hover:shadow-md sm:p-5"
      >
        <div className="space-y-1.5">
          <p className="font-display text-lg font-bold leading-snug text-ink-900 group-hover:text-brand-900">{org.name}</p>
          <p className="flex flex-wrap items-center gap-2 text-sm text-ink-600">
            <LevelBadge level={org.disclosure_level} />
            {org.city && <span>{org.city}</span>}
          </p>
        </div>
        <div className="flex-1 border-t border-ink-100 pt-3">
          <p className="text-sm font-medium text-ink-800">
            <strong className="tabular-nums">{formatNumber(org.politicians.length)}</strong> 位政治人物捐過
          </p>
          <ul className="mt-2 space-y-1.5 text-sm text-ink-800">
            {names.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
                <span className="font-medium">{p.name}</span>
                {p.title && <span className="text-ink-600">{p.title}</span>}
                <PartyTag party={p.party} />
              </li>
            ))}
          </ul>
          {rest > 0 && <p className="mt-1.5 text-sm text-ink-600">等 {formatNumber(rest)} 位</p>}
        </div>
        <p className="text-sm font-semibold text-brand-800 group-hover:underline">
          看這個組織的資料 <span aria-hidden>→</span>
        </p>
      </Link>
    </li>
  );
}

/** 跟著政治人物一起捐（LK-235）：政治人物列表最上面三張受贈組織卡；跟著政黨切換變。沒有就整段不出現 */
export function PoliticianOrgs({ pick, party, href }: { pick: Round<PoliticianOrg>; party: string; href: (round: number) => string }) {
  const orgs = pick.items;
  if (orgs.length === 0) return null;
  const who = !party ? "政治人物" : party === OTHER_GROUP ? "其他政黨與無政黨標示的政治人物" : `${party}的政治人物`;
  return (
    <section aria-labelledby="politician-orgs-title" className="space-y-3">
      <div className="space-y-1">
        <h2 id="politician-orgs-title" className="font-display text-xl font-bold text-ink-900">
          跟著政治人物一起捐
        </h2>
        <p className="max-w-3xl text-sm text-ink-700">
          {who}捐過、本站也有募款與裁罰資料的組織。依捐過的人數排序，不代表推薦；點進去先看它的紀錄再決定。
        </p>
      </div>
      {/* LK-239：再推薦三個（不到 4 個只有一輪就不出現） */}
      <RerollButton round={pick.round} rounds={pick.rounds} total={pick.total} href={href} />
      <ul className="grid gap-3 md:grid-cols-3">
        {orgs.map((o) => (
          <OrgCard key={o.ubn} org={o} />
        ))}
      </ul>
    </section>
  );
}
