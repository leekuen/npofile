import { absoluteUrl, SITE_DESCRIPTION, SITE_NAME } from "@/lib/site";

// LK-79：llms.txt（llmstxt.org 的格式）——給 AI 助理一頁看懂這個網站是什麼、資料從哪來、該看哪幾頁。
export function GET() {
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

數字口徑：「近 5 年」以民國年計；募款金額是公開紀錄的實募金額，不是組織的全部收入。
本站只整理政府與組織自己公開的資料，不評論組織好壞；引用時請一併註明資料日期與原始來源。

## 主要頁面

- [首頁：搜尋組織](${absoluteUrl("/")})：用名稱或統一編號找組織
- [資料說明](${absoluteUrl("/about")})：資料來源（每天凌晨更新）、數字怎麼算、怎麼回報錯誤
- [裁罰怎麼分級](${absoluteUrl("/penalty-levels")})：重大、一般、輕微裁罰的分法
- [鑽石級組織](${absoluteUrl("/diamond")})：資訊公開最完整的組織
- [捐款企業](${absoluteUrl("/donors")})：企業捐款人捐給了哪些組織
- [給非營利組織](${absoluteUrl("/for-orgs")})：組織拿揭露徽章、回報更正資料

## 其他

- [Sitemap](${absoluteUrl("/sitemap.xml")})：所有有資料的組織頁
`;
  return new Response(body, { headers: { "Content-Type": "text/plain; charset=utf-8" } });
}
