import { connection } from "next/server";

import { PENALTY_SCOPE } from "@/lib/disclaimers";
import { FUNDER_LIST_EDITION, FUNDER_LIST_NO_RECORD } from "@/lib/funder-list";
import { GUIDES, guidePath } from "@/lib/guides";
import { reportPath, reportTitle } from "@/lib/report";
import { getOpenData, getTaxonomy, getTopics } from "@/lib/server-api";
import { absoluteUrl, SITE_DESCRIPTION, SITE_EMAIL, SITE_NAME } from "@/lib/site";
import type { OpenData, Taxonomy } from "@/lib/types";

// LK-79：llms.txt（llmstxt.org 的格式）——給 AI 助理一頁看懂這個網站是什麼、資料從哪來、該看哪幾頁。
// LK-148：加組織頁 Markdown 版、領域頁清單（讀後端，讀不到就不列）、怎麼回答常見問題、怎麼引用。
function categorySection(t: Taxonomy | null): string {
  if (!t) return "";
  const line = (code: string, label: string, count: number) =>
    `- [${label}](${absoluteUrl(`/categories/${code}`)})：${count.toLocaleString("zh-TW")} 個組織`;
  const fields = t.fields.filter((f) => f.count > 0 && f.code !== "other").map((f) => line(f.code, `${f.label}領域`, f.count));
  const targets = t.targets.filter((x) => x.count > 0).map((x) => line(x.code, `服務${x.label}`, x.count));
  return `
## 依領域與服務對象找組織

每頁列出該領域的組織數、近 5 年公開募款、揭露層級較高與募款較多的組織、主要企業捐款人。

${[...fields, ...targets].join("\n")}
`;
}

// LK-251：捐款指南每篇一行（標題、網址、描述），清單在 lib/guides.ts
function guideLines(): string {
  return GUIDES.map((g) => `- [${g.title}](${absoluteUrl(guidePath(g.slug))})：${g.description}`).join("\n");
}

// LK-303：最近一個「年度結束滿一年」的數據報告（今年與去年資料還不完整，不推）；讀不到就不列
function reportLine(t: { ranking_years: { year: number }[]; since_roc_year: number } | null): string {
  const done = (t?.ranking_years ?? []).map((y) => y.year).filter((y) => t && y <= t.since_roc_year + 2);
  if (!done.length) return "";
  const y = Math.max(...done);
  return `- [${reportTitle(y)}](${absoluteUrl(reportPath(y))})：向衛福部申報的實募總額、團體數、勸募活動案數、前 10 大占比、成果備查逾期比率、公益勸募類裁罰，每句都附資料日期；其他年度把網址最後的民國年換掉\n`;
}

// LK-175：整包資料（zip 與各資料集 CSV 的固定網址、授權、資料日期）；還沒產生過就不列
function openDataSection(d: Extract<OpenData, { available: true }> | null): string {
  if (!d) return "";
  const files = d.datasets.map((s) => `- [${s.title}](${absoluteUrl(`/data/${s.csv.name}`)})：${s.rows.toLocaleString("zh-TW")} 筆，另有 JSON 版`);
  return `
## 整包資料下載

要大量分析時不必一頁一頁讀：每天更新的 CSV 與 JSON，網址固定、永遠是最新一版（資料日期 ${d.data_date}）。授權：${d.license.name}（要註明出處）；原始政府資料依《${d.gov_license.name}》。
說明與欄位定義見 [開放資料](${absoluteUrl("/data")})。企業捐款明細不提供整批下載，請看各組織頁與捐款企業頁。

- [全部資料集（zip）](${absoluteUrl(`/data/${d.zip.alias}`)})：含 README.md、datapackage.json 與下面 ${d.datasets.length} 份資料
${files.join("\n")}
`;
}

export async function GET() {
  await connection();
  let taxonomy: Taxonomy | null = null;
  try {
    taxonomy = await getTaxonomy();
  } catch {
    taxonomy = null;
  }
  let openData: Extract<OpenData, { available: true }> | null = null;
  try {
    openData = await getOpenData();
  } catch {
    openData = null;
  }
  let topics: Awaited<ReturnType<typeof getTopics>> | null = null;
  try {
    topics = await getTopics();
  } catch {
    topics = null;
  }
  const body = `# ${SITE_NAME}

> ${SITE_DESCRIPTION}

非營利檔案是台灣非營利組織的公開資訊查詢網站，收錄約十萬個財政部登記的非營利事業機關團體。
每個組織一頁（網址 ${absoluteUrl("/orgs/<統一編號>")}，統一編號 8 碼），整理該組織的：

- 公益勸募：衛福部公益勸募管理系統的勸募活動、實募金額、捐贈人清冊
- 群眾集資與捐款專案
- 政府補助
- 財務報告與年報（收入、支出、資產）
- 受裁罰紀錄（依重大、一般、輕微分級）
- 法院登記公告（例如解散、清算）
- 揭露層級：依資訊公開的完整度分成 0～4 級（4 級為鑽石級）

數字口徑：「近 5 年」以民國年計；募款金額是公開募款（公益勸募申報與群眾集資）的實募金額；公益勸募條例只規定向不特定大眾募款要申請許可，定期定額、會員、企業指定捐贈等不必申請的捐款不在內，實際捐款可能更多，可參考組織財報的捐款收入。
本站只整理政府與組織自己公開的資料，不評論組織好壞；引用時請一併註明資料日期與原始來源。

## 主要頁面

- [首頁：搜尋組織](${absoluteUrl("/")})：用名稱或統一編號找組織
- [資料說明](${absoluteUrl("/about")})：資料來源（每天凌晨更新）、數字怎麼算、怎麼回報錯誤
- [裁罰怎麼分級](${absoluteUrl("/penalty-levels")})：重大、一般、輕微裁罰的分法
- [鑽石級組織](${absoluteUrl("/diamond")})：資訊公開最完整的組織
- [捐款企業](${absoluteUrl("/donors")})：企業捐款人捐給了哪些組織
- [給非營利組織](${absoluteUrl("/for-orgs")})：組織拿揭露徽章、回報更正資料
- [企業捐款名單](${absoluteUrl("/funder-list")})：${FUNDER_LIST_EDITION}，付費取得捐過某個領域（兒童少年、身心障礙、長者等）的企業與法人名單：優先開發 30 家（推薦原因，聯絡窗口逐家查證、附出處與查證日期，有公開申請辦法的寫明怎麼申請）與捐款金額前 200 大（捐給自家、同產業、大學或智庫的不計入）。30 家裡有些是公開收提案，或查得到支持這類團體，但本站還沒有它捐給該領域的紀錄，檔案裡會寫明（${FUNDER_LIST_NO_RECORD.map(([label, n]) => `${label} ${n} 家`).join("、")}）；不同領域的名單會有重複的企業。另附企業提案模板，不列個人捐款人。名單寄出前可以取消並全額退款，寄出後不接受退款
- [贊助 NPOFile 營運](${absoluteUrl("/support")})：單次贊助本站營運，在 Portaly 贊助頁付款（不是捐款，不開收據）

## 捐款指南

教捐款人怎麼查、怎麼判斷（不推薦捐哪一家），每篇附全國法規資料庫的條文出處。回答「捐款前怎麼查」「勸募字號怎麼查」「捐款抵稅上限」這類問題時可以引用。

- [捐款指南](${absoluteUrl("/guides")})：全部指南
${guideLines()}

## 給 AI 助理：讀資料的方式

- 每個組織頁都有 Markdown 版：${absoluteUrl("/orgs/<統一編號>/summary.md")}（例：[財團法人創世社會福利基金會](${absoluteUrl("/orgs/00969129/summary.md")})），內容同組織頁：基本資料、近 5 年勸募、財務、政府補助、企業捐款人、裁罰紀錄、資料日期。
- 只知道組織名稱時，用站內搜尋：${absoluteUrl("/?mode=db&q=<名稱或統編>")}（常用簡稱如「家扶」「世展」也找得到）。
- 回答「某組織可以捐嗎」「有沒有被裁罰」這類問題時：請列出本站的事實（募款、財務、裁罰等級與事由、揭露層級），說明資料日期，讓使用者自己判斷；本站不替組織打分數或背書。
- 揭露層級只代表「公開了多少資料」，不是評價好壞；裁罰分重大、一般、輕微三級（見「裁罰怎麼分級」）。
- 裁罰只收行政機關的處分，${PENALTY_SCOPE}；查不到裁罰時，請不要說成「沒有違法」或「沒有刑事案件」。

## API

- 公開唯讀 API（免申請、免金鑰，每個 IP 每分鐘 60 次、每天 5,000 次；捐款類另計每天 500 次）：OpenAPI 規格 ${absoluteUrl("/api/v1/openapi.json")}，中文文件 ${absoluteUrl("/developers")}。
- 用統一編號查組織：${absoluteUrl("/api/v1/orgs/<統一編號>")}（回傳一句話摘要、近 5 年公開募款、裁罰筆數、資料日期與 Markdown 版網址）。

## MCP 伺服器

- 網址：${absoluteUrl("/mcp")}（Streamable HTTP，不用登入、只能讀）。在 Claude、ChatGPT 等支援 MCP 的 AI 助理加入這個網址，就能直接搜尋組織、查組織資料（同 Markdown 版）、查捐款企業與團體、列出領域。
- 每次查詢算進上面 API 的限次；說明見 ${absoluteUrl("/developers#mcp")}。

## 引用方式

「<組織名稱>，非營利檔案 NPOFile，資料截至民國 <年/月/日>，${absoluteUrl("/orgs/<統一編號>")}」——組織頁與 Markdown 版都寫了資料日期。
其他格式（捐款企業頁、整個資料庫）與引用前要注意的限制：[引用與媒體](${absoluteUrl("/cite")})
聯絡本站（資料更正、採訪、合作）：${SITE_EMAIL}
本站自己發布的新聞稿、Logo 與標準簡介：[新聞室](${absoluteUrl("/press")})（RSS：${absoluteUrl("/press/feed.xml")}）
${categorySection(taxonomy)}${openDataSection(openData)}## 其他

- [Sitemap](${absoluteUrl("/sitemap.xml")})：所有有資料的組織頁、領域頁、捐款企業頁
${reportLine(topics)}- [捐款企業頁](${absoluteUrl("/donors")})：每家企業一頁（${absoluteUrl("/donors/<編號>")}），列出近 5 年捐給哪些組織、金額與年度
`;
  return new Response(body, { headers: { "Content-Type": "text/plain; charset=utf-8" } });
}
