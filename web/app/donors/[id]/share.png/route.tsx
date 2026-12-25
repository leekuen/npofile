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

// 只快取「畫圖」：能不能公開每次都先問後端（LK-324），捐款人改成不公開時，不會再從快取拿出印著名稱的舊圖。
async function renderDonorShareImage(id: number, kind: string, name: string, total: number, orgCount: number): Promise<Uint8Array> {
  "use cache";
  cacheLife("hours");

  return renderShareCard({
    eyebrow: kind,
    name,
    stats: [
      { label: "近 5 年公開捐款", value: raisedText(total) },
      { label: "捐給", value: `${formatNumber(orgCount)} 個組織` },
    ],
    url: `${new URL(SITE_URL).host}/donors/${id}`,
    footer: shareImageFooter(false),
  });
}

export async function GET(_req: Request, ctx: RouteContext<"/donors/[id]/share.png">) {
  const { id } = await ctx.params;
  let png: Uint8Array | null = null;
  try {
    const donor = await getDonor(id);
    if (donor && "donation_count" in donor && donor.donation_count > 0) {
      png = await renderDonorShareImage(donor.id, donor.kind_label, donor.name, donor.total, donor.org_count);
    }
  } catch (e) {
    unstable_rethrow(e); // 合併掉的舊編號（LK-144）要轉到保留的那筆
    console.error(`[donors share.png] ${id} 產圖失敗，改回全站共用圖：${(e as Error).message}`);
  }
  return shareImageResponse(png);
}
