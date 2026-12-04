import { Suspense } from "react";

import { getSimilarOrgs } from "@/lib/server-api";

import { LevelPenaltyNote } from "./disclaimer-note";
import { BackToListLink, ListOriginChain } from "./list-origin";
import { OrgRows } from "./org-search";
import { SectionHeading, Skeleton, TextLink } from "./ui";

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
      <div className="space-y-1">
        <SectionHeading id="similar-title">同樣做「{data.label}」的組織</SectionHeading>
        <LevelPenaltyNote />
      </div>
      <ListOriginChain ubn={ubn}>
        <OrgRows orgs={data.orgs} />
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

/** 組織頁「同樣做 XX 的組織」（LK-205）：看完一個組織不是死路。跟組織資料分開讀，不拖慢上面的內容 */
export function SimilarOrgs({ ubn }: { ubn: string }) {
  return (
    <Suspense
      fallback={
        <div className="space-y-3" aria-busy="true">
          <Skeleton className="h-6 w-56" />
          <Skeleton className="h-28 w-full rounded-2xl" />
        </div>
      }
    >
      <SimilarOrgsBody ubn={ubn} />
    </Suspense>
  );
}
