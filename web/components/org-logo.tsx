/** 組織標誌（LK-68）：官網首頁抓的縮圖，放在名稱旁邊幫忙認出是哪個組織。名稱就在旁邊，圖本身不另外念（alt 空白）。 */
export function OrgLogoImage({ src, size }: { src: string; size: "lg" | "sm" }) {
  const box = size === "lg" ? "size-14 rounded-xl p-1" : "size-8 rounded-lg p-0.5";
  const px = size === "lg" ? 56 : 32;
  return (
    // eslint-disable-next-line @next/next/no-img-element -- 後端給的小縮圖（最長邊 256px），不走 next/image
    <img
      src={src}
      alt=""
      width={px}
      height={px}
      loading="lazy"
      decoding="async"
      className={`${box} shrink-0 border border-ink-200 bg-white object-contain`}
    />
  );
}
