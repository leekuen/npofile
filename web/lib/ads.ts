// LK-289：營收設定。都是公開值，build 時寫進前台（compose 由 .env 的 ADSENSE_CLIENT／ADSENSE_SLOT_SEARCH帶入）。
// 沒設、或格式不對 ＝ 當作沒設：不載入任何 Google 廣告程式，網站跟沒接一樣。

/** 合格的 AdSense 發布商 ID，例 ca-pub-1234567890123456；不合格回空字串 */
export function normalizeAdClient(raw: string): string {
  const id = raw.trim().toLowerCase();
  return /^ca-pub-\d{16}$/.test(id) ? id : "";
}

/** 合格的廣告單元（版位）ID：純數字；不合格回空字串 */
export function normalizeAdSlot(raw: string): string {
  const id = raw.trim();
  return /^\d{6,20}$/.test(id) ? id : "";
}

export const ADSENSE_CLIENT = normalizeAdClient(process.env.NEXT_PUBLIC_ADSENSE_CLIENT ?? "");
// 搜尋／組織列表結果最下方的唯一版位；發布商 ID 也要有才算開
export const ADSENSE_SLOT_SEARCH = ADSENSE_CLIENT ? normalizeAdSlot(process.env.NEXT_PUBLIC_ADSENSE_SLOT_SEARCH ?? "") : "";

/** ads.txt 的內容：ca-pub-XXXX → google.com, pub-XXXX, DIRECT, f08c47fec0942fa0（Google 的 TAG ID 固定值）；沒設回空字串 */
export function adsTxt(client: string): string {
  if (!client) return "";
  return `google.com, ${client.replace(/^ca-/, "")}, DIRECT, f08c47fec0942fa0\n`;
}
