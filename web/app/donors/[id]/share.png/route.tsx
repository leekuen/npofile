// 捐款企業分享預覽圖（LK-209）：/donors/<編號>/share.png，1200×630。
// 只有近 5 年有公開捐款的企業／團體由捐款企業頁的 metadata 指到這裡；其他情況（不公開、只有政策性捐助、
// 產圖失敗）一律回全站共用圖，不出破圖。數字口徑同頁面的 meta description（donorMetaDescription）。
import { cacheLife } from "next/cache";
import { unstable_rethrow } from "next/navigation";

import { shareImageFooter } from "@/lib/disclaimers";
import { formatNumber } from "@/lib/format";
import { raisedText } from "@/lib/og-card";
import { getDonor } from "@/lib/server-api";
import { renderShareCard, shareImageResponse } from "@/lib/share-card";
import { SITE_URL } from "@/lib/site";

async function renderDonorShareImage(id: string): Promise<Uint8Array | null> {
  "use cache";
  cacheLife("hours");

  const donor = await getDonor(id);
  if (!donor || !("donation_count" in donor) || donor.donation_count <= 0) return null;
  return renderShareCard({
    eyebrow: donor.kind_label,
    name: donor.name,
    stats: [
      { label: "近 5 年公開捐款", value: raisedText(donor.total) },
      { label: "捐給", value: `${formatNumber(donor.org_count)} 個組織` },
    ],
    url: `${new URL(SITE_URL).host}/donors/${donor.id}`,
    footer: shareImageFooter(false),
  });
}

export async function GET(_req: Request, ctx: RouteContext<"/donors/[id]/share.png">) {
  const { id } = await ctx.params;
  let png: Uint8Array | null = null;
  try {
    png = await renderDonorShareImage(id);
  } catch (e) {
    unstable_rethrow(e); // 合併掉的舊編號（LK-144）要轉到保留的那筆
    console.error(`[donors share.png] ${id} 產圖失敗，改回全站共用圖：${(e as Error).message}`);
  }
  return shareImageResponse(png);
}
