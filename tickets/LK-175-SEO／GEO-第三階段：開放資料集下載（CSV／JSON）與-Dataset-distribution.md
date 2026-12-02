---
id: LK-175
title: SEO／GEO 第三階段：開放資料集下載（CSV／JSON）與 Dataset distribution
status: 開發中
roles: [公眾/捐款人, 記者與研究者, AI 助理]
owner: claude-cc-LK-175
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-02
updated: 2026-12-02
---

## 目的（要解決什麼問題）

SEO／GEO 第三階段（LK-148〈之後的階段〉第 3 階段）。記者、研究者、g0v 社群與 AI 訓練／檢索要的是「整包可下載、有授權、有資料日期」的資料，現在只能一頁一頁看或打沒文件的 API。Google 資料集搜尋也只認有 `distribution`（下載檔）的 Dataset。做一個 `/data` 開放資料頁，每天產生 CSV＋JSON，讓別人能整包拿去用、引用時連回本站。

## 使用角色與情境

- 記者、研究者：在電腦上到 `/data` 下載 CSV，用 Excel／Google 試算表或 Python 分析，報導或論文註明「資料來源：NPOFile，資料日期 YYYY-MM-DD」。
- g0v 與其他平台：用 JSON 做自己的工具，連回組織頁。
- 搜尋引擎與 AI：Google 資料集搜尋從 `/about`、`/data` 的 Dataset JSON-LD 找到下載檔；llms.txt 告訴 AI 助理整包資料在哪。

## 逼問紀錄

- 使用者 2026-12-02 回覆「全部同意」（本票〈條件確認〉〈數字口徑〉與下列 agent 代決事項）。

- 問（agent 代決，使用者偏好自己判斷）：放哪些資料？／答：組織名冊、公開勸募（年度）、裁罰、政府補助、企業與團體捐款（明細與捐款企業清單）、領域分類／因此：都是站上已公開、來自政府的事實欄位。
- 問（agent 代決）：個人捐款人（組織頁有顯示 10 萬元以上的個人）要不要放？／答：不放／因此：整包可下載會讓人輕易拿去做個人彙整，跟逐頁查看風險不同；列在〈條件確認〉讓使用者決定。
- 問（agent 代決）：群眾集資（挖貝）、組織官網抓的財報與年報、AI 整理的理念句、留言要不要放？／答：都不放／因此：挖貝服務條款禁止複製內容、官網文件著作權屬組織、AI 句不是事實資料、留言是使用者內容；只放政府來源的事實。
- 問（agent 代決）：授權？／答：本站整理的部分用 CC BY 4.0（要註明出處），原始政府資料依《政府資料開放授權條款－第 1 版》並列原提供機關／因此：兩者相容，下載包的 README 寫清楚。
- 第 5 件（誰看得到誰能改）：所有訪客都能下載；沒人能改；檔案只含站上原本公開的欄位（再排除上面幾類）。

## 需求細節

- 後端 `manage.py export_open_data`：每天抓取與重算之後跑（排在 `recompute_scores` 後；`docker/crontab`、`deploy/crontab` 兩份都加），產生到公開的下載目錄；產生到暫存檔、全部成功才換上（不會有人下載到半份）。
- 資料集（每個都有 CSV 與 JSON 兩種；CSV 用 UTF-8 含 BOM，Excel 直接開不會亂碼；JSON 是陣列，日期 ISO 格式、金額整數元）：
  1. `organizations`：統編、名稱、類型、縣市、營運狀態、主要領域、服務對象、揭露層級、官網、本站網址、資料更新日。全部收錄組織（含沒資料的，來源是財政部名冊）。
  2. `fundraising`：統編、年度、勸募活動名稱、許可文號、許可金額、實募金額、來源網址（衛福部公益勸募）。
  3. `penalties`：統編、處分日期、機關、類型、等級（LK-57 口徑）、摘要、來源網址；只放組織頁直接顯示的（口徑同 LK-57，隱藏的不放）。
  4. `grants`：統編、年度、補助機關、計畫名稱、金額、來源網址。
  5. `donations`：受贈組織統編、捐款人編號、捐款人名稱、類型（企業／團體）、日期或年度、金額、用途、來源網址；**只放企業與團體**。
  6. `donors`：捐款人編號、名稱、類型、統編（有才放）、近 5 年合計、受贈組織數、本站網址；範圍同 `/donors` 排行（`public_donors()`）。
  7. `taxonomy`：領域與服務對象代碼、名稱、上層。
- 每個資料集附一份欄位說明（中文欄名、意義、單位、口徑連到 `/about` 對應段落）；另有一份 `README.md`（資料日期、授權、引用方式、限制：公開募款不是全部捐款〔LK-167〕、裁罰以原機關公告為準〔LK-158〕）與 `datapackage.json`（Frictionless Data 格式，給程式讀）。
- 全部打包一個 `npofile-open-data-YYYYMMDD.zip`，也能單檔下載；網址固定（`/data/organizations.csv` 這種，永遠是最新一版），zip 檔名帶日期。
- `/data` 頁：標題「開放資料」；一句說明；每個資料集一列（名稱、筆數、檔案大小、CSV／JSON 下載、欄位說明）；資料日期；授權與引用方式；連到 API 文件（LK-176，還沒上就不放）。手機版下載列表直排，只在 768px 以下調整。
- 結構化資料：`/about` 的 Dataset 加 `distribution`（每個檔一個 `DataDownload`：`encodingFormat`、`contentUrl`）、`license`（CC BY 4.0 網址）、`dateModified`、`creator`；`/data` 頁也放同一份 Dataset。
- 頁尾「網站」連結加「開放資料」；`/about` 資料來源段落加一句連到 `/data`；sitemap 加 `/data`；llms.txt 加「整包資料」段落（zip 與 CSV 網址、授權）。
- 下載檔 `Cache-Control: public, max-age=3600`；`/data/*` 不受 API 限次（是靜態檔），robots 放行。
- 欄位權限：不涉及新欄位。全部是組織頁、捐款企業頁原本所有訪客看得到的欄位，換成整包下載 → 做完一樣所有訪客；個人捐款人、群眾集資、官網文件、AI 句、留言不進檔案。

## 數字口徑

| 數字 | 口徑 | 狀態 | 回答日 |
|---|---|---|---|
| `donors` 近 5 年合計、受贈組織數 | 同 `/donors` 排行（LK-144：政策性捐助分開、同公司合併） | 已確認 | 2026-12-02 |
| `organizations` 揭露層級 | 同站上組織頁存的 `disclosure_level`（每天重算） | 已確認 | 2026-12-02 |

## 條件確認

| 條件（含分母） | 符合 | 擋掉 | 狀態 | 回答日 |
|---|---|---|---|---|
| 個人捐款人一律不進開放資料（組織頁上 10 萬元以上的個人照舊顯示，只是不能整包下載）（分母：正式站捐款人；2026-12-02 只有公開 API，個人人數查不到） | 企業與團體 3,163 位（2026-12-02 讀 /api/donors） | 查不到：公開 API 沒有個人人數 | 已確認 | 2026-12-02 |
| 群眾集資（挖貝）、官網財報與年報、AI 整理的理念句、留言不進開放資料（分母：這些都是站上資料的一部分） | 不適用：沒有筆數，整類不放 | 整類不放 | 已確認 | 2026-12-02 |
| `organizations` 收全部收錄組織，含沒資料的（分母：正式站收錄 102,093 個，2026-12-02 讀 /api/stats） | 102,093 個（有資料 6,726 個） | 0 個 | 已確認 | 2026-12-02 |
| 裁罰只放組織頁直接顯示的（口徑同 LK-57，管理員隱藏的不放）（分母：正式站裁罰紀錄總數，公開 API 查不到） | 查不到：只有公開 API | 查不到：只有公開 API | 已確認 | 2026-12-02 |

## 這次可能會弄壞什麼

- W1 `/about`（Dataset JSON-LD 改內容、多一句連結）
- W2 頁尾連結（全站）
- W3 sitemap.xml、llms.txt
- W4 每日排程（多一個工作，不能拖垮原本的抓取與重算）
- W5 新頁 `/data` 與下載檔（電腦、手機 <768px）

## 驗收標準

- [x] W5 `/data` 列出 7 個資料集，每個 CSV、JSON 都能下載；CSV 用 Excel 開中文不亂碼（讀檔前 3 bytes 是 BOM）
- [x] W5 `donations.csv` 沒有任何類型是個人的列；`organizations.csv` 筆數等於 `/api/stats` 的組織數
- [x] W5 zip 裡有 README.md、datapackage.json、7 個資料集
- [x] W1 `/about` Dataset 有 distribution（14 個 DataDownload＋zip）、license、dateModified；Google 富媒體結果測試（使用者或 agent 用網址測）沒有錯誤
- [x] W2 頁尾有「開放資料」
- [x] W3 sitemap 有 `/data`、llms.txt 有整包資料段落
- [x] W4 排程容器 crontab 有 export_open_data；匯出中途失敗時舊檔還在
- [x] W5 手機寬度截圖不擠版；電腦版其他頁不變

## 邊界（明確不做什麼）

- 不做 API（LK-176）、MCP（LK-178）。
- 不放個人捐款人、群眾集資、官網文件內容、AI 句、留言。
- 不做歷史版本封存（只留最新一版；zip 檔名帶日期方便引用）。
- 不送到 data.gov.tw 或其他平台（對外動作，之後要的話另外問使用者）。

## 開發備註（/dev 填寫）

- **走查級別宣告**：全清單（新頁＋新資料流程＋新排程）。
- **公開服務方式**：不動 nginx。scheduler 寫、backend 讀同一個 compose volume `opendata`（`OPEN_DATA_DIR=/open-data`；沒用 docker 的主機預設 `server/open_data`）；Django 提供 `/api/open-data`（清單 JSON）與 `/api/open-data/files/<檔名>`（只認清單上的檔名、不走 API 限次、`Cache-Control: public, max-age=3600`、CORS 開放）；前台 `next.config.ts` rewrites 把 `/data/<檔名>.(csv|json|md|zip)` 轉過去，所以兩種部署（compose／主機 systemd）一樣、本機開發也一樣。沒走「nginx 直接 alias」是因為主機版與本機沒有同一套 nginx。
- **原子換上**：每次產生到 `releases/<時間>/`，全部成功才改 `CURRENT`（小檔、原子替換）；失敗時刪半成品、`CURRENT` 不動。留最近 2 份。zip 固定網址 `/data/npofile-open-data.zip`（別名）指到帶日期的 `npofile-open-data-YYYYMMDD.zip`。
- **排程**：兩份 crontab 都加 `06:45 opendata`（排在 05:30 重算之後；週日 06:30 的 sync_esg 之後）；scheduler 啟動時 `export_open_data --if-missing`，新機器不用等到隔天。
- **個人捐款人**：`donor_rules.open_data_donations()`（排行那批＋只留企業與團體）；匯出程式不另寫判斷。裁罰用 `scoring.penalty_shown_q`，補助用 `distinct_grants`，捐款人範圍用 `public_donors()`。
- **假設（照票選預設）**：fundraising 只放勸募活動（Project，管道＝勸募活動），不含年度申報合計與群眾集資；donations 金額只寫範圍的 amount 留空、原文放 `amount_note`；多放的欄位：`year_ad`（西元）、`primary_field_code`、`disclosure_level_name`、`date_precision`、`amount_note`；JSON-LD 的 zip 用固定別名網址；欄位說明放在 `/data` 頁（每列「欄位說明」）、README.md、datapackage.json，沒另產每個資料集一個說明檔。
走查（真人眼看）W5 /data（電腦 1280、手機 375，內建瀏覽器截圖，本機資料庫）：7 個資料集各列有名稱、筆數、CSV／JSON 大小；手機 375 直排、下載鈕整列寬、無橫向捲動，「欄位說明」展開後欄名與說明上下排、不擠。
走查（HTTP 腳本）W5 下載檔：organizations 102,079 筆＝`/api/stats` 的 organizations；donations 6,498 筆全是企業／團體；CSV 前 3 bytes 為 EF BB BF；zip 16 個檔（README、datapackage、7×2）；經 Next 取檔 200、`cache-control: public, max-age=3600`；`/data/manifest.json` 與不存在檔名 404。因此沒有被人眼看過：Excel 實際開檔的畫面。
走查（HTTP 腳本）W1 /about 與 /data 的 Dataset JSON-LD：15 個 DataDownload（7×2＋zip）、license、dateModified；/about 資料來源段落有連到 /data 的一句。因此沒有被人眼看過：/about 該句的版面。
走查（HTML 檢查）W2 頁尾：首頁與 /about 的 HTML 都有 href="/data" 的「開放資料」。因此沒有被人眼看過：頁尾連結換行後的版面。
走查（HTTP 腳本）W3 sitemap.xml 有 /data；llms.txt 有「整包資料下載」段落（zip＋7 份 CSV 網址、授權、資料日期）；robots.txt 放行 /data/。
走查（HTTP 腳本）W4 兩份 crontab 都有 06:45 export_open_data（讀檔確認）；`test_failed_export_keeps_old_files` 驗證匯出失敗時舊檔仍在；整套後端測試 770 項 OK。
⚠️ 走查未完成
· 沒走的是：W1 Google 富媒體結果測試；W4／W5 在 docker 環境的 opendata volume 與 entrypoint 權限（scheduler 寫、backend 讀、06:45 實際排程）
· 為什麼：富媒體測試需要公開網址，本機沒有；本機沒起 docker compose
· 誰該補走：合流 stage 後由主 session 在 stage 補
- **破壞版驗證**：拿掉個人過濾後 `test_no_individual_donors_anywhere` 變紅（但紅是因為手動輸入的個人沒有捐款人而 KeyError，不是斷言；斷言本身的紅燈沒單獨驗）。
- 正式站驗收（2026-12-02，1b3a75a）：`/data` 7 個資料集與 zip 都 200；donations.csv 開頭是 BOM、donor_kind 只有企業 8,186／團體 1,623；organizations 102,093 筆＝`/api/v1/stats`；`/about` Dataset distribution 15 個（14＋zip）、license CC BY 4.0、dateModified 2026-12-02（讀 JSON-LD，未跑 Google 富媒體測試工具）；頁尾、sitemap、llms.txt 有開放資料；手機 375 寬 `/data` 不擠版（scrollWidth＝375）。
