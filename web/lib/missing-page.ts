// LK-188：查無此統編／此捐款人的頁面要回真正的 HTTP 404。
// 組織頁、捐款企業頁一開始就串流（Cache Components 先送預先產好的外框），頁面裡的 notFound() 跑的時候 200 早就送出去了，
// 只能在 proxy.ts（送出第一個位元組前）先問後端有沒有這一筆，沒有就改送 /missing/<種類>：那頁一進來就 notFound()，
// 預先產生時就定成 404，畫面沿用組織頁、捐款企業頁原本的「找不到」說明。
// 已知取捨：這樣產出的 404 頁 HTML 本體是空的，畫面與標題要等瀏覽器跑 JS 才出現（Next 對「區段裡的 notFound」產生的是錯誤外框）。
// 試過讓全站找不到頁依請求標頭換字：那頁是預先產好的靜態頁，<Suspense> 裡的部分不會補送，行不通。
// 這支只放純邏輯（不 import next），給 node --test 測。

export type MissingKind = "org" | "donor" | "politician";

export interface PageTarget {
  kind: MissingKind;
  id: string;
  /** 網址格式就不對（例 /orgs/abc）：不必問後端，直接 404 */
  malformed: boolean;
}

/** /orgs/ 底下不是組織頁的固定頁面（LK-220 申請收錄須知）：照常交給頁面，不能當成格式錯的統編回 404 */
const ORG_FIXED_PAGES = new Set(["apply"]);

/** 看網址是不是要先查有沒有這一筆的頁面；其他網址回 null（照常處理） */
export function pageTarget(pathname: string): PageTarget | null {
  let m = /^\/orgs\/([^/]+)\/?$/.exec(pathname);
  if (m && ORG_FIXED_PAGES.has(m[1])) return null;
  if (m) {
    const id = safeDecode(m[1]);
    return { kind: "org", id, malformed: !/^\d{8}$/.test(id) };
  }
  // /donors/ 底下還有 /donors/submit 等固定頁面，只管數字編號（非數字的照舊交給頁面）
  m = /^\/donors\/(\d+)\/?$/.exec(pathname);
  if (m) return { kind: "donor", id: m[1], malformed: false };
  // 政治人物頁（LK-227）：沒有公開捐款紀錄、被隱藏的人後端也回 404
  m = /^\/politicians\/([^/]+)\/?$/.exec(pathname);
  if (m) {
    const id = safeDecode(m[1]);
    return { kind: "politician", id, malformed: !/^\d+$/.test(id) };
  }
  return null;
}

function safeDecode(s: string) {
  try {
    return decodeURIComponent(s);
  } catch {
    return s;
  }
}

/** 後端查詢網址：有 204、沒有 404 */
export function existsPath(t: PageTarget) {
  if (t.kind === "politician") return `/api/politicians/${t.id}`; // 頁面本身就小，不另開 exists
  return t.kind === "org" ? `/api/orgs/${t.id}/exists` : `/api/donors/${t.id}/exists`;
}

/** proxy 改送的 404 頁 */
export function missingPath(kind: MissingKind) {
  return `/missing/${kind}`;
}

/**
 * 後端回應怎麼解讀：404 才算查無；連不上、逾時、5xx 一律當「有」（照常交給頁面，頁面自己會顯示錯誤），
 * 不能因為後端一時不穩就把存在的組織回成 404、被搜尋引擎拿掉。
 */
export function isMissing(status: number | null) {
  return status === 404;
}

/** 查過的結果記一下，同一個組織頁被連續打開不必每次都問後端。有的記久一點，沒有的記短一點（剛匯入的組織很快就看得到）。 */
export class ExistsCache {
  private map = new Map<string, { missing: boolean; until: number }>();
  private readonly foundMs: number;
  private readonly missingMs: number;
  private readonly max: number;

  constructor(foundMs = 10 * 60_000, missingMs = 60_000, max = 20_000) {
    this.foundMs = foundMs;
    this.missingMs = missingMs;
    this.max = max;
  }

  get(key: string, now = Date.now()): boolean | undefined {
    const hit = this.map.get(key);
    if (!hit) return undefined;
    if (hit.until <= now) {
      this.map.delete(key);
      return undefined;
    }
    return hit.missing;
  }

  set(key: string, missing: boolean, now = Date.now()) {
    if (this.map.size >= this.max) this.map.clear();
    this.map.set(key, { missing, until: now + (missing ? this.missingMs : this.foundMs) });
  }
}
