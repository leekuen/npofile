/**
 * 分享按鈕（LK-262）：各社群「傳給朋友」的分享網址。
 * 只組網址、不碰瀏覽器，方便單元測試；Messenger 用 App 的網址，只有手機開得起來（電腦版要 Facebook App ID，沒有）。
 */

export type ShareChannel = "line" | "facebook" | "messenger" | "threads" | "x";

export const SHARE_CHANNELS: { key: ShareChannel; label: string; mobileOnly?: boolean }[] = [
  { key: "line", label: "LINE" },
  { key: "facebook", label: "Facebook" },
  { key: "messenger", label: "Messenger", mobileOnly: true },
  { key: "threads", label: "Threads" },
  { key: "x", label: "X" },
];

export function shareHref(channel: ShareChannel, url: string, title: string): string {
  const u = encodeURIComponent(url);
  switch (channel) {
    case "line":
      return `https://social-plugins.line.me/lineit/share?url=${u}`;
    case "facebook":
      return `https://www.facebook.com/sharer/sharer.php?u=${u}`;
    case "messenger":
      return `fb-messenger://share/?link=${u}`;
    case "threads":
      return `https://www.threads.net/intent/post?text=${encodeURIComponent(`${title} ${url}`)}`;
    case "x":
      return `https://x.com/intent/tweet?text=${encodeURIComponent(title)}&url=${u}`;
  }
}

/** 分享出去的網址：本站網域＋頁面路徑（不帶 ?tab、?q 這類參數與錨點） */
export function sharePageUrl(origin: string, path: string): string {
  const clean = path.split(/[?#]/)[0] || "/";
  return `${origin.replace(/\/$/, "")}${clean.startsWith("/") ? clean : `/${clean}`}`;
}
