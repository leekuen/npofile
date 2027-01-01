/** 最近看過的組織（LK-318）：只存在訪客自己的瀏覽器（localStorage），不送給伺服器 */
export type RecentOrg = { ubn: string; name: string };

export const RECENT_KEY = "npofile:recent-orgs";
export const RECENT_MAX = 4;

/** 讀存檔：格式不對、統編不是 8 碼數字的丟掉（統編會拿去組網址） */
export function readRecent(raw: string | null): RecentOrg[] {
  let list: unknown;
  try {
    list = JSON.parse(raw ?? "[]");
  } catch {
    return [];
  }
  if (!Array.isArray(list)) return [];
  return list
    .filter((o): o is RecentOrg => typeof o?.name === "string" && o.name !== "" && typeof o.ubn === "string" && /^\d{8}$/.test(o.ubn))
    .map(({ ubn, name }) => ({ ubn, name }))
    .slice(0, RECENT_MAX);
}

/** 剛看的放最前面；同一個組織不重複列 */
export function addRecent(list: RecentOrg[], org: RecentOrg): RecentOrg[] {
  return [org, ...list.filter((o) => o.ubn !== org.ubn)].slice(0, RECENT_MAX);
}
