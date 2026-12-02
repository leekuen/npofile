// 「引用與媒體」頁（LK-180）：引用範本與頁面用到的固定文字。純函式，不碰 React，方便測試。
import { PUBLIC_RAISED_HREF, PUBLIC_RAISED_NOTE } from "./site.ts";

export { PUBLIC_RAISED_HREF, PUBLIC_RAISED_NOTE };

/** 今天的日期，以台灣時間算（伺服器時區不同也一樣）。回傳 西元年、月、日 */
export function taipeiToday(now: Date = new Date()): { y: number; m: number; d: number } {
  const parts = new Intl.DateTimeFormat("en-US", { timeZone: "Asia/Taipei", year: "numeric", month: "numeric", day: "numeric" }).formatToParts(now);
  const pick = (t: string) => Number(parts.find((p) => p.type === t)?.value);
  return { y: pick("year"), m: pick("month"), d: pick("day") };
}

export function zhDate({ y, m, d }: { y: number; m: number; d: number }): string {
  return `${y} 年 ${m} 月 ${d} 日`;
}

export type CiteTemplate = {
  key: "org" | "donor" | "site" | "dataset";
  title: string;
  /** 範本裡 <尖括號> 的部分，引用的人自己換成實際的名稱與日期 */
  zh: string;
  apa: string;
};

/** 四種範本：組織頁、捐款企業頁、整個資料庫、開放資料集（LK-175）。siteUrl 不含結尾斜線；today 是擷取日期（引用的人按複製的那天）。
 *
 * 開放資料集範本與 CITE_DATA_LINKS 的開放資料在 LK-175 合流時接上。 */
export function citeTemplates(siteUrl: string, today: { y: number; m: number; d: number }): CiteTemplate[] {
  const got = zhDate(today);
  const org = `${siteUrl}/orgs/<統一編號>`;
  const donor = `${siteUrl}/donors/<編號>`;
  return [
    {
      key: "org",
      title: "組織頁",
      zh: `<組織名稱>，非營利檔案 NPOFile，資料截至民國 <年/月/日>，${org}（擷取日期：${got}）`,
      apa: `非營利檔案 NPOFile. (<西元年>, <月>月<日>日). <組織名稱>. 擷取日期：${got}，取自 ${org}`,
    },
    {
      key: "donor",
      title: "捐款企業頁",
      zh: `<企業名稱>的公開捐款紀錄，非營利檔案 NPOFile，${donor}（擷取日期：${got}）`,
      apa: `非營利檔案 NPOFile. (n.d.). <企業名稱>的公開捐款紀錄. 擷取日期：${got}，取自 ${donor}`,
    },
    {
      key: "site",
      title: "整個資料庫",
      zh: `非營利檔案 NPOFile：台灣非營利組織公開資訊彙整，${siteUrl}（擷取日期：${got}）`,
      apa: `非營利檔案 NPOFile. (n.d.). 台灣非營利組織公開資訊彙整. 擷取日期：${got}，取自 ${siteUrl}`,
    },
    {
      key: "dataset",
      title: "開放資料集",
      zh: `非營利檔案 NPOFile 開放資料集，資料日期 <年/月/日>，CC BY 4.0，${siteUrl}/data（擷取日期：${got}）`,
      apa: `非營利檔案 NPOFile. (<西元年>). 非營利檔案 NPOFile 開放資料集 [Data set]. 擷取日期：${got}，取自 ${siteUrl}/data`,
    },
  ];
}

/** 「引用前請知道」裡裁罰那一條：同 /terms 的說明（LK-158），不另寫一套 */
export const PENALTY_NOTE = "裁罰紀錄照主管機關公告的內容呈現。處分可能正在訴願或訴訟中，或之後被撤銷；處分的現況以原處分機關為準。";

/** 揭露層級那一條：同 /terms 的說明 */
export const LEVEL_NOTE = "揭露層級只代表組織在公開來源上留下多少看得到的資料，不是好壞評等，也不代表本站背書。";

/** 「拿資料」段落的連結。還沒上線的不放連結：live 為 false 的整列不顯示（現在三列都沒上線，所以只剩 Markdown 版那句）。
 *  LK-175（開放資料 /data）、LK-176（API /developers）、LK-178（MCP）合流後，把 href 與 what 填上、live 改 true。 */
export const CITE_DATA_LINKS: { key: "data" | "api" | "mcp"; label: string; what: string; href: string; live: boolean }[] = [
  { key: "data", label: "開放資料", what: "整包 CSV／JSON 下載，每天更新，CC BY 4.0", href: "/data", live: true },
  { key: "api", label: "API", what: "唯讀 API v1 與 OpenAPI 規格，不用申請金鑰", href: "/developers", live: true },
  { key: "mcp", label: "MCP", what: "", href: "", live: false },
];
