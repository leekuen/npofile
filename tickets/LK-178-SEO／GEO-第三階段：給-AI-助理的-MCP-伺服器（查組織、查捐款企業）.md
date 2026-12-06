---
id: LK-178
title: SEO／GEO 第三階段：給 AI 助理的 MCP 伺服器（查組織、查捐款企業）
status: 完成
roles: [AI 助理, 公眾/捐款人]
owner: claude-cc-LK-178
depends: [LK-176]
spec: docs/SPEC.md#3-功能細節
created: 2026-12-02
updated: 2026-12-05
---

## 目的（要解決什麼問題）

SEO／GEO 第三階段。越來越多人在 Claude、ChatGPT 等 AI 助理裡直接問「這個基金會可以捐嗎」。MCP（Model Context Protocol）伺服器讓 AI 助理「接上」NPOFile，直接查到即時資料並附上組織頁連結，而不是靠網路搜尋的舊資料。

## 使用角色與情境

- 一般人：在 Claude（網頁版「連接器」或 Claude Desktop）、ChatGPT（開發者模式連接器）等加入 `https://npofile.leekuen.com/mcp`，問「台北市兒少領域近 5 年募最多的是誰」「均一基金會有沒有被裁罰」，AI 回答時引用本站資料並附連結。
- 記者、研究者：在 AI 助理裡快速比對多家組織。

## 逼問紀錄

- 使用者 2026-12-02 回覆「全部同意」（本票〈條件確認〉〈數字口徑〉與下列 agent 代決事項）。

- 問（agent 代決）：做成本機安裝的程式還是遠端網址？／答：遠端網址（Streamable HTTP），不用登入／因此：使用者貼網址就能用，不用裝 Node 或 Python。
- 問（agent 代決）：MCP 直接讀資料庫還是走 API v1？／答：走 API v1（LK-176）／因此：口徑、限次、個人捐款人排除都跟 v1 一致，只維護一套規則；所以 depends LK-176。
- 問（agent 代決）：工具要回「可以捐嗎」的判斷嗎？／答：不回判斷，只回事實與連結，工具說明裡寫明「列事實、不背書」（同 llms.txt）／因此：避免 AI 把本站講成評等機構。
- 問（agent 代決）：要不要登到 MCP 目錄（官方 MCP Registry 等）？／答：這張不登，做好後列給使用者決定／因此：登錄是對外動作。
- 第 5 件（誰看得到誰能改）：任何人的 AI 助理都能讀，沒人能寫；內容同 API v1。

## 需求細節

- 端點 `https://npofile.leekuen.com/mcp`：MCP Streamable HTTP（無狀態，每個請求獨立）；用官方 MCP SDK 實作；伺服器名稱「NPOFile 非營利檔案」，說明一句話講本站是什麼、資料來源、列事實不背書。
- 工具（全部唯讀，標 `readOnlyHint`）：
  - `search_organizations`（關鍵字、縣市、領域、揭露層級）→ 前 10 筆：名稱、統編、縣市、領域、揭露層級、近 5 年實募、組織頁網址。
  - `get_organization`（統編）→ 一句話摘要、基本資料、近 5 年勸募、裁罰（LK-57 口徑）、政府補助前 10、企業與團體捐款前 10、資料日期、組織頁網址；內容就是 Markdown 版（LK-148 summary.md）同一份。
  - `search_donors`（關鍵字、類型）、`get_donor`（編號）→ 企業與團體：近 5 年合計、捐給哪些組織、捐款企業頁網址。
  - `list_categories` → 領域與服務對象清單（給 AI 知道能篩什麼）。
- 每個工具結果最後都附：資料日期、來源連結、「資料整理自政府公開資訊，以原機關公告為準；公開募款不是組織全部收入」。
- 錯誤：查無統編回清楚的中文訊息（不是丟例外）；API v1 限次時回「請稍後再試」。
- 限次跟 API v1 共用（同一個 IP）。
- `/developers`（LK-176）加「給 AI 助理（MCP）」段落：網址、在 Claude、ChatGPT 加入的步驟（純文字說明，不放對方商標圖）、可以問的例句。llms.txt 加 MCP 網址。
- 部署：放在現有前台或後台容器內，不新增對外服務；Cloudflare 那段不需要改設定（若需要，列給使用者）。
- 欄位權限：不涉及新欄位，同 API v1。

## 數字口徑

| 數字 | 口徑 | 狀態 | 回答日 |
|---|---|---|---|
| MCP 回的所有金額與筆數 | 直接取 API v1（LK-176），沒有新口徑 | 已確認 | 2026-12-02 |

## 條件確認

| 條件（含分母） | 符合 | 擋掉 | 狀態 | 回答日 |
|---|---|---|---|---|
| 搜尋工具一次最多回 10 筆（分母：每次搜尋的結果數，視關鍵字而定） | 不適用：每次查詢不同 | 第 11 筆以後不回，結果附「還有 N 筆，請縮小條件或到網站看」 | 已確認 | 2026-12-02 |

## 這次可能會弄壞什麼

- W1 API v1 限次（MCP 的請求要算進去、但不能被算兩次）
- W2 `/developers` 頁與 llms.txt
- W3 正式站前台／後台容器（多一個路由，不能影響原本頁面）

## 驗收標準

- [x] 用 MCP Inspector 連 stage 的 `/mcp`：列得出 5 個工具，每個都能呼叫成功
- [x] `get_organization 72818419` 的內容跟 summary.md 一致、附組織頁網址
- [x] 查無統編回中文訊息；連續呼叫超過限次回「請稍後再試」
- [x] 用 Claude（自訂連接器）加入 stage 網址，問「均一平台教育基金會有被裁罰嗎」，回答有引用本站連結（agent 走查或使用者實測）（2026-12-05 agent 在使用者的 claude.ai 加入正式站 https://npofile.leekuen.com/mcp：自動偵測名稱「NPOFile 非營利檔案」、免登入、連線成功；新對話提問後 Claude 呼叫 NPOFile 工具，回答近 5 年 6 個裁罰來源無重大或一般紀錄、資料截至 115/11/28，並附 /orgs/72818419 連結）
- [x] W2 `/developers` 有 MCP 段落、llms.txt 有 MCP 網址；W3 其他頁照常

## 邊界（明確不做什麼）

- 不做寫入工具、不做登入、不做個人化。
- 不登到任何 MCP 目錄或市集（對外動作，做好後問使用者）。
- 不做本機安裝版（npm／pip 套件）。

## 開發備註（/dev 填寫）

- 走查級別：HTTP 腳本＋真人眼看（W1、W3 走 HTTP 腳本打真的 Next＋Django；W2 /developers 段落眼看電腦 1280、手機 375）。
- 放哪裡：Next 的 route handler `web/app/mcp/route.ts`（前台容器，不新增對外服務）。nginx 的 `location /` 已把 /mcp 轉給 Next、訪客標頭原樣帶過去（含 CF-Connecting-IP），nginx 與 Cloudflare 都不用改設定。工具本體在 `web/lib/mcp-server.ts`（讀資料的方式由呼叫端注入，測試接假的後端）。
- 新增套件：`@modelcontextprotocol/sdk` 1.32.2（官方 TypeScript SDK；用它的 WebStandardStreamableHTTPServerTransport，直接吃 Next 的 Request／Response，不用 express）、`zod` 4.6.7（SDK 的 peer 依賴，工具參數定義用）。兩個都鎖死版本（不加 ^），原因：MCP 規格與 SDK 改版快，自動升級可能改掉握手或工具格式；要升級時手動升並重跑 mcp-server 測試。
- 無狀態：每個 POST 建一組新的伺服器與傳輸層，回 JSON（enableJsonResponse，不開 SSE）；GET／DELETE 回 405（無狀態不開伺服器端串流、沒有 session）。開放跨網域（同 v1 的 CORS，給瀏覽器版的 MCP Inspector 這類工具用）。
- 限次（讀過 LK-151 `server/npofile/ratelimit.py` 後決定）：MCP 打 v1 時帶這個 MCP 請求的 `CF-Connecting-IP`、**不帶** `X-Internal-Token`。正式站設了 INTERNAL_API_TOKEN → 沒密鑰就不是站內 → 依真實 IP 算 v1 限次；沒設密鑰的機器靠「有 CF-Connecting-IP 就不是站內」也一樣。MCP 請求本身沒有 CF-Connecting-IP（站內直連）時帶 `mcp-unknown`，寧可共用一桶也不免限次。每次工具呼叫只打 v1 **一次**（get_organization 也是），initialize／tools/list 不打 v1、不算次。
- get_organization 的內容：先打 v1 `/api/v1/orgs/{統編}`（算一次限次、查無就回中文訊息、拿資料日期），通過後用跟 `/orgs/{統編}/summary.md` 同一支 `orgMarkdown(getOrg())` 產生內容（走站內密鑰，跟 summary.md 一樣不算限次），所以兩份一字不差；最後附資料日期、來源、提醒。
- 查無與錯誤：統編不是 8 碼、查無統編、查無捐款人、合併過的捐款人都回中文（isError，不丟例外）；v1 429 回「查詢太頻繁，請稍後再試（每個 IP 每分鐘 60 次、每天 5,000 次）。」；後端連不上回「資料服務暫時沒有回應，請稍後再試。」
- 搜尋超過 10 筆：只列前 10 筆，附「還有 N 筆，請縮小條件或到網站看：<網站搜尋網址>」（組織 → /?mode=db&q=&city=&field=&level=，捐款人 → /donors?q=）。
- /developers 加「給 AI 助理（MCP）」段落（#mcp）：網址、Claude／ChatGPT 純文字步驟、3 句例句；llms.txt 加「MCP 伺服器」一節；/cite 的 MCP 那列打開（href /developers#mcp，cite 測試照過）。ChatGPT、Claude 的選單名稱照官方說明寫，對方改版時要跟著改。
- 已併入 origin/stage（0f49518，無衝突）；stage 的 orgMarkdown 多了 has_data 欄位，測試資料已補。
- 待使用者決定：要不要登到 MCP 目錄（官方 MCP Registry 等）——本票不登。
- 測試：`web/lib/mcp-server.test.mts` 12 條（initialize、tools/list 5 個且全 readOnly、get_organization 等於 summary.md 且只打 v1 一次、查無統編中文、5 個工具遇 429 都回請稍後再試、超過 10 筆提示、帶真實 IP 不帶密鑰）。破壞版驗證：拿掉 readOnlyHint、拿掉 10 筆上限、改成帶站內密鑰，對應 3 條轉紅。
- 走查（HTTP 腳本）W1 v1 限次：本機 next start＋runserver，同一個 IP 連打 get_organization，第 61 次回「請稍後再試」（60 次／分，一次呼叫剛好算一次，沒有算兩次）；換一個 IP 照常回資料。
- 走查（真人眼看）W2 /developers（電腦 1280、手機 375）：MCP 段落在「整批資料」之後、目錄有「給 AI 助理（MCP）」；手機版沒有橫向捲動（scrollWidth 375）；其他段落沒動。llms.txt 讀頁面文字有「## MCP 伺服器」與 /mcp 網址；/cite 有 MCP 連到 /developers#mcp。
- 走查（HTTP 腳本）W3 其他頁照常：/、/developers、/cite、/llms.txt、/orgs/72818419、/donors、/about 都 200；/mcp GET 405、OPTIONS 204；initialize 回「NPOFile 非營利檔案」，5 個工具都呼叫成功（get_organization 72818419 開頭等於 summary.md）；next build 成功、/mcp 是動態路由。
- ⚠️ 走查未完成
  · 沒走的是：驗收「用 Claude 自訂連接器加入網址實問」（W1～W3 本機都走過；Inspector 那條已在正式站用 JSON-RPC 腳本補走，見下方正式站驗收）
  · 為什麼：Claude 與 Inspector 要連公開網址，本機做不到；本機改用 JSON-RPC 腳本打 initialize、tools/list、tools/call 驗過
  · 誰該補走：主 session 合 stage、上 prod 後，在 Claude 加自訂連接器 https://npofile.leekuen.com/mcp 問「均一平台教育基金會有被裁罰嗎」
- 正式站驗收（HTTP 腳本，2026-12-03，prod 3991939）：POST https://npofile.leekuen.com/mcp initialize 回「NPOFile 非營利檔案」；tools/list 5 個工具全部 readOnlyHint；get_organization 72818419 開頭等於 /orgs/72818419/summary.md、附組織頁網址；查無統編 12345678 回中文訊息（isError）；search_organizations「基金會」10 筆＋「還有 N 筆」；search_donors「中國信託」7 筆、get_donor 68、list_categories 正常；GET /mcp 405；llms.txt 有 MCP 段落；/、/developers 200。限次在 stage 驗過，正式站沒有再連打 61 次（避免占用真實限次）。
