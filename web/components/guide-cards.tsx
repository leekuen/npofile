import { Suspense } from "react";

import { FIELD_ABOUT } from "@/lib/field-about";
import { formatNumber } from "@/lib/format";
import type { GuideOrgGroup } from "@/lib/guide-orgs";
import { ApiUnavailableError, getGuide as getHomeGuide, getListCards } from "@/lib/server-api";
import type { FieldPickOrg } from "@/lib/types";

import { DocSection } from "./doc-page";
import { LevelPenaltyNote } from "./disclaimer-note";
import { PickCard } from "./pick-card";
import { TextLink } from "./ui";

// LK-259：捐款指南文章裡的資料卡（〈捐款機構推薦〉〈各議題捐款推薦〉）。卡片沿用首頁的 PickCard。
// 文章欄只有 48rem 寬：手機橫滑、平板以上兩欄（首頁的三欄在這裡太擠）。

const row =
  "-mx-4 flex snap-x snap-mandatory scroll-px-4 gap-4 overflow-x-auto px-4 pt-1 pb-3 md:mx-0 md:grid md:grid-cols-2 md:overflow-visible md:px-0 md:pb-0";
const item = "w-[85%] max-w-80 shrink-0 snap-start md:w-auto md:max-w-none";

function CardRow({ label, orgs, field, sources }: { label: string; orgs: FieldPickOrg[]; field: string; sources: string[] }) {
  return (
    <ul aria-label={label} className={row}>
      {orgs.map((o) => (
        <li key={o.ubn} className={item}>
          <PickCard o={o} field={field} penaltySources={sources} />
        </li>
      ))}
    </ul>
  );
}

/** 卡片還沒到或讀不到時：照樣列出名稱連到組織頁，文章不會缺內容 */
function NameList({ orgs, note }: { orgs: GuideOrgGroup["orgs"]; note?: string }) {
  return (
    <div className="space-y-2">
      {note && <p className="text-sm text-ink-600">{note}</p>}
      <ul className="list-disc space-y-1.5 pl-5">
        {orgs.map(([ubn, name]) => (
          <li key={ubn}>
            <TextLink href={`/orgs/${ubn}`}>{name}</TextLink>
          </li>
        ))}
      </ul>
    </div>
  );
}

async function GroupCards({ group }: { group: GuideOrgGroup }) {
  let data;
  try {
    data = await getListCards(
      group.orgs.map(([ubn]) => ubn),
      group.field,
    );
  } catch (e) {
    if (e instanceof ApiUnavailableError) return <NameList orgs={group.orgs} note="資料卡暫時讀不到，可以直接點名稱看組織資料。" />;
    throw e;
  }
  // 揭露層級高的先；同層照名單順序
  const orgs = [...data.orgs].sort((a, b) => b.level - a.level);
  return <CardRow label={`${group.title}的組織`} orgs={orgs} field={group.field} sources={data.penalty_sources} />;
}

/** 〈捐款機構推薦〉的一類：說明＋資料卡 */
export function GuideGroup({ group }: { group: GuideOrgGroup }) {
  return (
    <DocSection id={group.id} title={group.title}>
      <p>{group.intro}</p>
      <Suspense fallback={<NameList orgs={group.orgs} />}>
        <GroupCards group={group} />
      </Suspense>
    </DocSection>
  );
}

async function CausePicksBody() {
  let guide;
  try {
    guide = await getHomeGuide();
  } catch (e) {
    if (e instanceof ApiUnavailableError) {
      return (
        <p className="surface p-5 text-sm text-ink-700">
          推薦暫時讀不到，請稍後重新整理，或到<TextLink href="/?mode=db">查資料庫</TextLink>直接搜尋。
        </p>
      );
    }
    throw e;
  }
  return (
    <>
      {guide.fields.map((f) => (
        <DocSection key={f.code} id={`field-${f.code}`} title={`${f.label}捐款推薦`}>
          {FIELD_ABOUT[f.code] && <p>{FIELD_ABOUT[f.code]}</p>}
          <CardRow label={`${f.label}推薦組織`} orgs={f.orgs} field={f.code} sources={guide.penalty_sources} />
          <p>
            <TextLink href={`/categories/${f.code}`}>看{f.label}全部 {formatNumber(f.count)} 個組織</TextLink>
          </p>
        </DocSection>
      ))}
      {/* 今天沒有符合條件的領域：照樣留一節，目錄的連結才不會落空 */}
      {guide.empty.map((f) => (
        <DocSection key={f.code} id={`field-${f.code}`} title={`${f.label}捐款推薦`}>
          <p>
            目前沒有符合條件的組織，可以看<TextLink href={`/categories/${f.code}`}>{f.label}全部組織</TextLink>。
          </p>
        </DocSection>
      ))}
      <LevelPenaltyNote />
    </>
  );
}

/** 〈各議題捐款推薦〉：首頁「幫我挑」同一份，每個領域三家 */
export function GuideCausePicks() {
  return (
    <Suspense fallback={<p className="text-sm text-ink-600">推薦載入中…</p>}>
      <CausePicksBody />
    </Suspense>
  );
}
