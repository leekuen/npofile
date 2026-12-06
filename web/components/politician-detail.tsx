import { notFound } from "next/navigation";

import { ApiUnavailableError, getPolitician } from "@/lib/server-api";
import type { PoliticianDetail } from "@/lib/types";

import { PoliticianFundGifts } from "./fund-gifts";
import { PartyTag } from "./party-tag";
import { RecipientNewsGifts } from "./news-gifts";
import { ErrorBox, PageHeader, PageLoader, SourceNote } from "./ui";

/** 政治人物頁標題列的一行：「臺北市議員・某黨」 */
export function politicianLine(p: Pick<PoliticianDetail, "title" | "party">): string {
  return [p.title, p.party].filter(Boolean).join("・");
}

/** 身分出處：立委名冊來自立法院；縣市長、議員與參選名單來自中選會；只在政治獻金申報上的連政府資料開放平臺（LK-226） */
function rosterSource(p: PoliticianDetail): string {
  if (p.source_url.includes("ly.gov.tw")) return "立法院委員名單";
  if (p.source_url.includes("cec.gov.tw")) return "中選會選舉資料庫";
  return "政治獻金會計報告書";
}

/** 政治人物頁（LK-227）：以公職或參選人身分做的公益捐款；官方申報的政治獻金捐贈在前、新聞在後（LK-226）。沒有任何紀錄的人後端回 404，不產生頁面 */
export async function PoliticianDetailView({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  let p: PoliticianDetail | null;
  try {
    p = await getPolitician(id);
  } catch (e) {
    if (e instanceof ApiUnavailableError) {
      return <ErrorBox title="目前讀不到這位政治人物的資料">資料服務暫時沒有回應，請稍後重新整理。</ErrorBox>;
    }
    throw e;
  }
  if (!p) notFound();

  return (
    <div className="space-y-8">
      <PageHeader crumbs={[{ href: "/politicians", label: "政治人物" }]} title={p.name}
        description={
          <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
            {p.title && <span>{p.title}</span>}
            <PartyTag party={p.party} />
          </p>
        }
      >
        <SourceNote name={rosterSource(p)} url={p.source_url} />
      </PageHeader>
      {p.fund_gifts.length > 0 && <PoliticianFundGifts gifts={p.fund_gifts} />}
      {p.news_gifts.length > 0 && <RecipientNewsGifts gifts={p.news_gifts} title="新聞提到的公益捐款" />}
    </div>
  );
}

export function PoliticianDetailSkeleton() {
  return <PageLoader />;
}
