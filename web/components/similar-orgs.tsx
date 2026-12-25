import Link from "next/link";
import { Suspense } from "react";

import { formatCompact, formatMoney } from "@/lib/format";
import { getSimilarOrgs } from "@/lib/server-api";
import type { OrgSummary } from "@/lib/types";

import { CategoryChip } from "./categories";
import { BackToListLink, ListOriginChain } from "./list-origin";
import { OrgAvatar } from "./org-avatar";
import { revenueScale } from "./org-search";
import { Phrase } from "./phrase";
import { order, SectionHeading, Skeleton, TextLink } from "./ui";

/** 查資料庫的領域篩選：小類代號是「大類.小類」 */
function moreHref(code: string) {
  const [field] = code.split(".");
  return field === code ? `/?field=${code}` : `/?field=${field}&sub=${code}`;
}

async function SimilarOrgsBody({ ubn }: { ubn: string }) {
  // 延伸區塊：讀不到或沒有就整段不出，組織頁本身不受影響
  const data = await getSimilarOrgs(ubn).catch(() => null);
  if (!data || data.orgs.length === 0) return null;
  return (
    <section aria-labelledby="similar-title" className="space-y-3">
      <SectionHeading id="similar-title">同樣做「{data.label}」的組織</SectionHeading>
      <ListOriginChain ubn={ubn}>
        <SimilarCards orgs={data.orgs} />
      </ListOriginChain>
      <p className="flex flex-wrap gap-x-5 gap-y-2 text-sm">
        <TextLink href={moreHref(data.code)} className="inline-flex min-h-11 items-center md:min-h-0">
          看更多「{data.label}」的組織
        </TextLink>
        <BackToListLink ubn={ubn} />
      </p>
    </section>
  );
}

/** 三張組織卡（LK-279）：後端只挑金級以上、沒有重大裁罰的，所以卡上不放層級徽章與裁罰（那是查資料庫列表的事）；
 * 放標誌、名稱、所在地、規模、近 5 年公開募款（LK-318：有數字才有點進去的理由，沒有就不出）與分類。標誌在上（官網標誌多半是橫的）；手機一張一列、md 以上三欄。整張卡是連結。 */
function SimilarCards({ orgs }: { orgs: OrgSummary[] }) {
  return (
    <ul className="grid grid-cols-1 gap-3 md:grid-cols-3 md:gap-4">
      {orgs.map((org, i) => {
        const scale = revenueScale(org.latest_revenue);
        // 字母章底色看領域；服務對象（target.*）不是領域
        const field = org.tags.find((t) => !t.code.startsWith("target"))?.code.split(".")[0] ?? null;
        return (
          <li key={org.ubn} style={order(i)} className="stagger animate-rise">
            <Link
              href={`/orgs/${org.ubn}`}
              className="group surface flex h-full flex-col items-start gap-3 p-4 transition-colors hover:bg-brand-50/40 md:p-5"
            >
              <OrgAvatar name={org.name} field={field} logoUrl={org.logo_url} variant="tile" />
              <div className="w-full min-w-0 space-y-1.5">
                <p className="font-display text-base leading-snug font-bold break-keep break-words text-brand-900 underline-offset-2 group-hover:underline md:text-lg">
                  <Phrase text={org.name} />
                </p>
                <p className="text-sm text-ink-700">{[org.city, scale].filter(Boolean).join("・")}</p>
                {org.public_raised_5y > 0 && (
                  <p className="text-sm text-ink-700">
                    近 5 年公開募款{" "}
                    <span className="font-num font-bold whitespace-nowrap text-ink-900 tabular-nums">
                      {org.public_raised_5y >= 1e4 ? `${formatCompact(org.public_raised_5y)}元` : formatMoney(org.public_raised_5y)}
                    </span>
                  </p>
                )}
                {org.tags.length > 0 && (
                  <p className="flex flex-wrap gap-1.5 pt-1">
                    {org.tags.slice(0, 2).map((t) => (
                      <CategoryChip key={t.code} tag={t} link={false} />
                    ))}
                  </p>
                )}
              </div>
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

/** 組織頁「同樣做 XX 的組織」（LK-205）：看完一個組織不是死路。跟組織資料分開讀，不拖慢上面的內容 */
export function SimilarOrgs({ ubn }: { ubn: string }) {
  return (
    <Suspense
      fallback={
        <div className="space-y-3" aria-busy="true">
          <Skeleton className="h-6 w-56" />
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3 md:gap-4">
            {[0, 1, 2].map((i) => (
              <Skeleton key={i} className="h-36 w-full rounded-2xl md:h-44" />
            ))}
          </div>
        </div>
      }
    >
      <SimilarOrgsBody ubn={ubn} />
    </Suspense>
  );
}
