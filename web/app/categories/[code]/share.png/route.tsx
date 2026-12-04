// 領域分享預覽圖（LK-209）：/categories/<代碼>/share.png，1200×630。
// 數字口徑同領域頁的 meta description（categoryMetaDescription）：組織數、近 5 年公開募款。
// 查無領域、後端讀不到、產圖失敗一律回全站共用圖。
import { cacheLife } from "next/cache";

import { shareImageFooter } from "@/lib/disclaimers";
import { formatNumber } from "@/lib/format";
import { raisedText } from "@/lib/og-card";
import { getCategory } from "@/lib/server-api";
import { renderShareCard, shareImageResponse } from "@/lib/share-card";
import { SITE_URL } from "@/lib/site";

async function renderCategoryShareImage(code: string): Promise<Uint8Array | null> {
  "use cache";
  cacheLife("hours");

  const c = await getCategory(code);
  if (!c || c.org_count <= 0) return null;
  const isTarget = c.dimension === "target";
  return renderShareCard({
    eyebrow: isTarget ? "依服務對象找組織" : "依領域找組織",
    name: isTarget ? `服務對象：${c.label}` : c.parent ? `${c.parent.label} › ${c.label}` : c.label,
    stats: [
      { label: "非營利組織", value: `${formatNumber(c.org_count)} 個` },
      { label: `近 5 年公開募款（民國 ${c.since_roc_year} 年起）`, value: raisedText(c.raised_5y) },
    ],
    url: `${new URL(SITE_URL).host}/categories/${c.code}`,
    footer: shareImageFooter(false),
  });
}

export async function GET(_req: Request, ctx: RouteContext<"/categories/[code]/share.png">) {
  const { code } = await ctx.params;
  let png: Uint8Array | null = null;
  try {
    png = await renderCategoryShareImage(decodeURIComponent(code));
  } catch (e) {
    console.error(`[categories share.png] ${code} 產圖失敗，改回全站共用圖：${(e as Error).message}`);
  }
  return shareImageResponse(png);
}
