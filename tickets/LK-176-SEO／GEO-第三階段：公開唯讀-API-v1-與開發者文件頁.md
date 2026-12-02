---
id: LK-176
title: SEO／GEO 第三階段：公開唯讀 API v1 與開發者文件頁
status: 開發中
roles: [記者與研究者, 開發者, AI 助理]
owner: claude-cc-LK-176
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-02
updated: 2026-12-02
---

## 目的（要解決什麼問題）

SEO／GEO 第三階段。現在 `/api/*` 是給本站前台用的，欄位隨改版變、沒有文件、robots 擋住，外部工具與 AI 代理不敢接。開一組「承諾不亂改」的唯讀 API `/api/v1/`，附 OpenAPI 規格與中文文件頁 `/developers`，讓別人能穩定查組織與捐款企業，也是 MCP 伺服器（LK-178）的底層。

## 使用角色與情境

- 開發者、g0v 社群：在自己的工具用統編查組織的勸募、裁罰、補助、企業捐款，結果連回組織頁。
- AI 代理（ChatGPT GPTs Actions、Claude 工具、自動化流程）：讀 `/api/v1/openapi.json` 自動知道怎麼呼叫。
- 記者、研究者：在 `/developers` 看範例，用瀏覽器或 curl 直接查。

## 逼問紀錄

- 使用者 2026-12-02 回覆「全部同意」（本票〈條件確認〉〈數字口徑〉與下列 agent 代決事項）。

- 問（agent 代決）：要不要 API 金鑰？／答：不用，依 IP 限次／因此：門檻最低；跟現有 LK-151 真實 IP 限次同一套。
- 問（agent 代決）：限次多少？／答：每個 IP 每分鐘 60 次、每天 5,000 次，超過回 429 並帶 `Retry-After`／因此：一般使用夠、整站爬請用開放資料（LK-175）。
- 問（agent 代決）：v1 回不回個人捐款人？／答：不回（同 LK-175 的決定）／因此：v1 的捐款人清單只有企業與團體，要看個人請到組織頁。
- 問（agent 代決）：v1 跟現在的 `/api/orgs` 共用程式嗎？／答：共用查詢邏輯，但 v1 有自己的輸出格式（serializer），欄位用測試鎖住；前台照舊用原本的 API／因此：前台改版不會弄壞外部使用者。
- 第 5 件（誰看得到誰能改）：所有人能讀、沒人能寫；只回站上原本公開的欄位（排除個人捐款人、留言、管理欄位）。

## 需求細節

- 端點（全部 GET、JSON、UTF-8；錯誤格式統一 `{"error": {"code", "message"}}`）：
  - `/api/v1/orgs?q=&county=&category=&level=&page=`：搜尋組織（名稱、簡稱、統編），每頁 20 筆，回統編、名稱、縣市、類型、狀態、主要領域、揭露層級、近 5 年實募、本站網址。
  - `/api/v1/orgs/{統編}`：基本資料＋一句話摘要（LK-79 `orgSummarySentence` 同口徑）＋資料日期＋本站網址＋Markdown 版網址。
  - `/api/v1/orgs/{統編}/fundraising`、`/penalties`（口徑同 LK-57，只回直接顯示的）、`/grants`、`/donors`（企業與團體，依金額排序）。
  - `/api/v1/donors?q=&kind=&page=`、`/api/v1/donors/{編號}`（基本資料、近 5 年合計、捐給哪些組織）：範圍同 `/donors` 排行。
  - `/api/v1/taxonomy`、`/api/v1/stats`。
  - `/api/v1/openapi.json`：OpenAPI 3.1 規格（每個端點、參數、欄位中文說明與範例）。
- 每個回應帶 `meta`：`data_date`（資料日期）、`source_url`（本站對應頁）、`license`（同 LK-175）、`attribution`（「資料來源：非營利檔案 NPOFile」）。
- 只回已存在的欄位，查無統編 404、參數錯 400；後端壞掉 503。
- 限次：v1 獨立一組，每 IP 每分鐘 60、每天 5,000；本站前台 SSR 不算（沿用 LK-151 判斷）。回應帶 `X-RateLimit-*` 標頭。
- CORS：只有 `/api/v1/*` 開 `Access-Control-Allow-Origin: *`（只允許 GET、不帶 cookie）。
- 快取：`Cache-Control: public, max-age=600`。
- robots.txt 放行 `/api/v1/openapi.json`（其他 `/api/` 照擋，避免爬蟲把 API 當網頁收）。
- `/developers` 文件頁：一句說明、不用申請、限次、授權與引用方式、每個端點一段（用途、參數、curl 範例、回應範例）、錯誤碼、版本承諾（v1 欄位只加不刪；要刪會開 v2 並提前 3 個月在此頁公告）、連到開放資料（LK-175）。手機版程式碼區可橫向捲動，只在 768px 以下調整。
- 頁尾「網站」連結加「API」；llms.txt 加「API」段落（openapi.json 網址）。
- 後台「網站流量」不動；API 用量看伺服器日誌（之後要統計另開票）。
- 欄位權限：不涉及新欄位。全部是組織頁、捐款企業頁原本所有訪客看得到的欄位 → 做完一樣所有人；個人捐款人、留言、管理欄位（隱藏原因、審核狀態）都不回。

## 數字口徑

| 數字 | 口徑 | 狀態 | 回答日 |
|---|---|---|---|
| v1 的近 5 年實募、捐款人合計、裁罰等級 | 跟站上同名數字同一個函式算（沒有新口徑），測試比對兩邊一致 | 已確認 | 2026-12-02 |

## 條件確認

| 條件（含分母） | 符合 | 擋掉 | 狀態 | 回答日 |
|---|---|---|---|---|
| v1 不回個人捐款人（分母：正式站捐款人；個人人數只有公開 API 查不到） | 企業與團體 3,163 位（2026-12-02 讀 /api/donors） | 查不到：公開 API 沒有個人人數 | 已確認 | 2026-12-02 |
| 每個 IP 每分鐘 60 次、每天 5,000 次，超過回 429（分母：正式站 API 實際用量，公開 API 查不到） | 查不到：要看伺服器日誌 | 查不到：要看伺服器日誌 | 已確認 | 2026-12-02 |

## 這次可能會弄壞什麼

- W1 前台原本用的 `/api/orgs`、`/api/donors` 等（不能被 v1 改到）：組織頁、捐款企業頁、查資料庫
- W2 原本的 API 限次（LK-151）：前台 SSR 不能被 v1 限次誤擋
- W3 robots.txt、頁尾、llms.txt
- W4 新頁 `/developers`（電腦、手機 <768px）

## 驗收標準

- [x] W4 `/developers` 每個端點的 curl 範例在正式網址照貼都回 200
- [x] `openapi.json` 用 OpenAPI 驗證工具驗過沒錯；端點與文件頁一致
- [x] `/api/v1/orgs/72818419` 的摘要、近 5 年實募跟組織頁一樣；`/donors` 端點沒有個人
- [x] 第 61 次請求回 429 並有 Retry-After（後端測試）
- [x] 別的網域的網頁 fetch `/api/v1/stats` 成功（CORS），fetch `/api/orgs` 照舊被擋
- [x] W1 組織頁、捐款企業頁、查資料庫照常；W2 前台連續瀏覽不被 429
- [x] 後端測試鎖住每個 v1 端點的欄位名稱

## 走查

- W1 組織頁、捐款企業頁、查資料庫：各開一頁看數字與摘要照常，打 /api/orgs 照常
- W2 前台連續瀏覽：同一個 IP 連續開頁不被 429（SSR 不算 v1 限次）
- W3 robots.txt、頁尾、llms.txt：robots 放行 openapi.json、頁尾有 API、llms.txt 有 API 段
- W4 /developers：電腦 1280、手機 375 各看一次，展開回應範例，照貼 curl 範例

## 邊界（明確不做什麼）

- 不做寫入、不做金鑰申請、不做付費方案。
- 不改前台原本用的 API。
- 不做 API 用量後台統計（另開票）。
- 不把 API 登到外部目錄（對外動作，要先問使用者）。

## 開發備註（/dev 填寫）

- 走查級別：**全清單**（新增對外端點＋新頁 `/developers`；跨介面：後端 API＋前台文件頁）。
- 實作（commit 71359c9、085e70f、見 git log）：
  - 後端 `server/orgs/api_v1/`：`views.py`（10 個端點＋openapi.json＋其他 /api/v1/* 回 JSON 404）、`openapi.py`（手寫 OpenAPI 3.1 dict，沒加套件）、`summary.py`（一句話摘要，逐字移植前台 `orgSummarySentence`）、`urls.py`。
    共用口徑：近 5 年實募 `scoring.public_raised`、裁罰 `scoring.penalty_shown_q`（LK-57）、補助 `distinct_grants`、捐款人 `donor_rules.public_donors()`／`corporate_ranking()`／`donor_by_org()`、統計 `views.stats_data()`、分類 `category_api.taxonomy_data()`（後兩支是把原 view 本體抽成函式，原 `/api/stats`、`/api/taxonomy` 輸出不變）。
  - 端點清單（給 LK-178 MCP）：`GET /api/v1/orgs?q=&county=&category=&level=&page=`、`/api/v1/orgs/{ubn}`（含 `summary`、`markdown_url`、`links`）、`/api/v1/orgs/{ubn}/fundraising`、`/penalties`、`/grants`、`/donors?page=`、`/api/v1/donors?q=&kind=&page=`、`/api/v1/donors/{id}`、`/api/v1/taxonomy`、`/api/v1/stats`、`/api/v1/openapi.json`。
  - 回應形狀：清單 `{meta, count, page, page_size, total_pages, next, previous, results}`；單筆 `{meta, data}`；組織子資料 `{meta, organization, …}`；錯誤 `{"error": {"code", "message"}}`（code：bad_request／not_found／method_not_allowed／rate_limited／unavailable；捐款人已合併時多 `moved_to`）。超過最後一頁回空 `results`（200）。
  - `meta`：`data_date`（組織端點＝組織 `updated_at` 台北日期，同組織頁「資料截至」；其他＝最近一次成功抓取日，快取 10 分鐘）、`source_url`、`license`（CC BY 4.0，同 LK-175）、`license_url`、`attribution`。
  - 限次 `npofile/ratelimit.py` 的 `V1MinuteThrottle`／`V1DayThrottle`（scope `v1_min` 60/min、`v1_day` 5000/day），站內 SSR 不算（同 LK-151 `is_internal`）；跟前台 `api` 那組各算各的。回應帶 `X-RateLimit-Limit/Remaining/Reset`（每分鐘）與 `X-RateLimit-Limit-Day/Remaining-Day`。
  - CORS 只在 v1 的 view 加（`Access-Control-Allow-Origin: *`、GET/HEAD/OPTIONS、不帶 Allow-Credentials、不認 session cookie）；200 回 `Cache-Control: public, max-age=600`，錯誤回 `no-store`；後端例外一律 503（細節進日誌）＋`Retry-After: 60`。
  - 前台：`/developers`（`DocPage` 版型；端點、參數、回應範例在 `web/lib/api-docs.json`，回應範例是本機正式資料副本的真實回應裁成一筆），頁尾加「API」、`llms.txt` 加「## API」段、robots 放行 `/api/v1/openapi.json`、sitemap 加 `/developers`。
- 決定與假設：
  - 組織基本資料只回登記地址、官網、勸募用途；**負責人姓名、電話、聯絡地址不回**（站上有，但 v1 只加不刪，先保守；要加隨時能加）。
  - 群眾集資專案不逐筆列（同 LK-175 挖貝條款的考量），只算進 `summary`／`public_raised`。
  - 詳情頁的揭露層級用組織頁同一個即時算法（`scoring.levels`），列表用存的 `disclosure_level`（同查資料庫）。
  - curl 範例的中文查詢字先網址編碼：Windows 的 curl 會把指令裡的中文轉成 Big5，`--data-urlencode "q=家扶"` 實測查到 0 筆。
  - 文件頁「整批資料」連 `/data`（LK-175）。**合流時若 LK-175 還沒上，先拿掉那一段**，不然是死連結。
  - openapi 範例網域寫 `https://npofile.leekuen.com`；`servers` 跟文件頁網址照 `SITE_URL`。
- 測試：`server/orgs/tests/test_api_v1.py`（28 條）：每個端點欄位跟 openapi 一致＋欄位清單寫死、v1 數字跟 `/api/orgs/{ubn}`／`/api/stats`／`/api/donors/{id}` 一致、沒有個人捐款人（含 kind=individual 400、個人與隱藏捐款人 404）、第 61 次 429＋Retry-After、每天上限、SSR 不限、CORS 只在 v1、錯誤格式與 503、文件頁 JSON 跟 openapi 一致。摘要寫法兩邊共用案例檔 `server/orgs/tests/fixtures/org_summary_cases.json`（後端與 `web/lib/org-seo.test.mts` 都讀）。破壞版：拿掉 CORS、改欄位名、限次改 61 → 5 條紅。
- openapi.json 用 openapi-spec-validator（暫存 venv）驗過：`VALID 3.1.0 10`。
- 走查（2026-12-02，本機：後端 runserver 8176＋前台 next dev 3176，資料是本機正式資料副本）：
  - 走查（HTTP 腳本）W4 `/developers` 的 curl 範例：從頁面 抓出 10 個 curl 範例照跑，全部 200；`q=家扶` 回 8 筆、第一筆 52628812。
  - 走查（真人眼看）W4 `/developers` 版面（內建瀏覽器）：電腦 1280 版面正常、「回應範例」可展開；手機 375 原本被程式碼區撐寬到 639px（頁首只剩半邊）→ 改 `contain:inline-size` 後整頁 375、程式碼區與錯誤碼表在框內左右捲。
  - 驗收第 3 條（HTTP 腳本＋HTML 檢查）：72818419、52628812 的 v1 `summary` 逐字出現在本機組織頁 HTML；近 5 年實募、揭露層級、裁罰筆數與 `/api/orgs/{ubn}` 相同；52628812 的 v1 捐款人 4 位都是企業，等於組織頁企業捐款人數。
  - 驗收第 5 條（真人眼看，內建瀏覽器 fetch）：從 `http://127.0.0.1:8176` 這個網域 fetch `http://localhost:3176/api/v1/stats` 成功（200），fetch `/api/orgs` 被擋（Failed to fetch）。經 Next 轉發後 `access-control-allow-origin: *`、`cache-control: public, max-age=600` 都在。
  - 走查（HTTP 腳本）W1 組織頁、捐款企業頁、查資料庫，W3 robots.txt、頁尾、llms.txt：組織頁、捐款企業頁、查資料庫、/donors、/about、llms.txt、robots.txt、sitemap.xml 都 200；llms.txt 有 API 段、robots 有 `Allow: /api/v1/openapi.json`、sitemap 有 /developers、頁尾有「API」連到 /developers。
  - 走查（HTTP 腳本）W2 原本的 API 限次：本機連打 `/api/orgs` 30 次全 200；SSR 不限次由後端測試鎖（`test_site_ssr_not_limited`、`test_v1_does_not_use_up_site_api_quota`）。
  - 因此沒有被人眼看過的項目：組織頁、捐款企業頁、查資料庫的版面（只確認 200 與摘要文字）；頁尾「API」連結的位置；正式網址上的 curl（要上 stage／prod 後照貼一次）；Cloudflare 後的真實 IP 限次。
- 正式站驗收（2026-12-02，1b3a75a）：`/developers` 每個範例網址照打都 200；`openapi.json` 用 openapi-spec-validator 驗過（3.1.0，10 個端點與文件頁一致）；72818419 近 5 年公開募款 161,303,200 元與組織頁相同；`/donors` 只有 company／group；連打 65 次第 61 次起回 429、帶 Retry-After；別網域 Origin 打 `/api/v1/stats` 有 `Access-Control-Allow-Origin: *`、`/api/orgs` 沒有；手機 375 寬 `/developers` 不擠版。
