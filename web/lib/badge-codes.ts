// 揭露徽章的嵌入程式碼（LK-42、LK-180）。純函式，不碰 React，方便測試。

/** 徽章連結帶的來源標記（LK-180）：後台「徽章帶來」就是數落地網址有這個 utm_source 的瀏覽；
 *  後端 server/analytics/stats.py 的 BADGE_UTM 是同一串，改要兩邊一起改 */
export const BADGE_UTM_SOURCE = "npofile-badge";

export type BadgeCode = { key: "html" | "md" | "url"; label: string; hint: string; code: string };

/** 徽章點下去的網址：組織頁加 utm_source */
export function badgePageUrl(origin: string, ubn: string): string {
  return `${origin}/orgs/${ubn}?utm_source=${BADGE_UTM_SOURCE}`;
}

/** HTML、Markdown 兩種的連結帶 utm；只貼圖片網址那種要自己把圖片連到組織頁，提示裡直接給帶 utm 的網址 */
export function badgeCodes(origin: string, ubn: string, orgName: string): BadgeCode[] {
  const page = badgePageUrl(origin, ubn);
  const img = `${origin}/api/orgs/${ubn}/badge.svg`;
  const alt = `${orgName}在 NPOFile 的揭露層級`;
  return [
    { key: "html", label: "網頁（HTML）", hint: "貼進官網的 HTML 區塊", code: `<a href="${page}"><img src="${img}" alt="${alt}" height="20"></a>` },
    { key: "md", label: "Markdown", hint: "GitHub、Notion、部落格", code: `[![${alt}](${img})](${page})` },
    {
      key: "url",
      label: "圖片網址",
      hint: `Google 協作平台、電子報等只能貼圖片網址的地方，記得把圖片連到 ${page}`,
      code: img,
    },
  ];
}
