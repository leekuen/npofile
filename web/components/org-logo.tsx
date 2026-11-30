/** 組織標誌（LK-68）：官網首頁抓的縮圖，放在名稱旁邊幫忙認出是哪個組織。名稱就在旁邊，圖本身不另外念（alt 空白）。
 * 官網的標誌多半是橫的（圖案＋名稱）：固定高度、寬度隨圖。
 * lg（組織頁）：高 56px、最寬 168px。sm（列表名稱那一行）：手機 48×24、sm 以上 64×32 的格子靠左放，有圖的每一列名稱起點一樣。 */
export function OrgLogoImage({ src, size, width, height }: { src: string; size: "lg" | "sm"; width?: number; height?: number }) {
  const box =
    size === "lg"
      ? "h-14 w-auto max-w-[10.5rem] rounded-xl p-1"
      : "h-6 w-12 rounded-md p-0.5 object-left sm:-my-1 sm:h-8 sm:w-16";
  return (
    // eslint-disable-next-line @next/next/no-img-element -- 後端給的小縮圖（最長邊 256px），不走 next/image
    <img
      src={src}
      alt=""
      width={width}
      height={height}
      loading="lazy"
      decoding="async"
      className={`${box} shrink-0 border border-ink-200 bg-white object-contain`}
    />
  );
}
