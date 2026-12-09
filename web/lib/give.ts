// 組織頁「現在合法募款中」與去官網捐款的出口（LK-186）：make test-web
// 「合法募款中」只看政府的勸募許可（channel=permit），群眾集資不算。
import { isSafeHref } from "./safe-url.ts";
import type { OrgDetail, Project } from "./types.ts";

/** 頁面下方捐款區的錨點（LK-200）：首屏「現在合法募款中」徽章連到這裡 */
export const GIVE_ID = "give";

/** 台灣今天的日期（YYYY-MM-DD）：許可期間是台灣日期，凌晨 0～8 點用 UTC 會差一天 */
export function taipeiTodayIso(now: Date = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Taipei", year: "numeric", month: "2-digit", day: "2-digit" }).format(now);
}

/** 今天在許可期間內的勸募許可案：結束日 ≥ 今天、而且已經開始（沒寫開始日的算已開始）；先到期的排前面 */
export function activePermits(projects: Project[], today: string): Project[] {
  return projects
    .filter((p) => p.channel === "permit" && p.end_date !== null && p.end_date.slice(0, 10) >= today)
    .filter((p) => !p.start_date || p.start_date.slice(0, 10) <= today)
    .sort((a, b) => (a.end_date as string).localeCompare(b.end_date as string));
}

type GiveOrg = Pick<OrgDetail, "projects" | "website" | "donate_url" | "status" | "court_dissolution">;

const linkable = (url: string | undefined): url is string => !!url && /^https?:\/\//i.test(url) && isSafeHref(url);

/** 這塊要放什麼：permits 空＝不寫「合法募款中」；website null＝不放按鈕；兩者都沒有回 null（整塊不出現）。
 * website 是「去官網捐款」要連的網址：有合格的捐款頁（LK-268）就用捐款頁，否則退回官網。
 * 已解散、廢止或向法院辦理解散的組織不放官網捐款按鈕（還在期間內的許可照列，那是政府資料）。 */
export function giveBlock(org: GiveOrg, today: string): { permits: Project[]; website: string | null } | null {
  const permits = activePermits(org.projects, today);
  const canGive = org.status === "active" && !org.court_dissolution;
  const target = linkable(org.donate_url) ? org.donate_url : linkable(org.website) ? org.website : null;
  const website = canGive ? target : null;
  if (!permits.length && !website) return null;
  return { permits, website };
}
