---
id: LK-256
title: 捐款資料-收緊整批取用出口（開放資料、API、MCP）
status: 完成          # 待開發 | 開發中 | 完成 | 作廢
roles: [管理員, 記者／研究者]
owner: Claude（dev session，2026-12-08）
depends: []
spec: docs/SPEC.md#35-捐贈人清冊與捐款企業-
created: 2026-12-08
updated: 2026-12-09
---

<!-- roles 誰使用：填這個產品的角色，例 顧客 / 店員 / 管理員（清單見 docs/SPEC.md〈產品概述〉；可多個，未填 ticket-lint 會擋）；owner 動工時填；depends 填要用到哪幾張票的程式才做得出來／測得了（例：[AMY-03]，不是「主題相關」；做法見 tickets/README.md〈相依的票〉）；spec 換成這個功能在 SPEC 的章節錨點（SPEC 本身等合流 stage 那一次才寫，開票時不動它） -->

## 目的（要解決什麼問題）

使用者要把「同議題組織是誰資助的」做成認領組織才能用的工具（Candid 模式，LK-255），並保留未來擴張的空間。
但開放資料 `/data` 每天匯出完整的「誰捐給誰」表（`donations` 53,352 筆，19,102 個捐款人、1,774 個受捐組織），下載一次就能自己做出同議題資助者；v1 API 也能幾天內整批翻完。
這張票關掉「一次整批拿走」的出口，**單一組織頁、單一企業頁照舊公開**——擋的是整包下載與大量翻頁，不是看資料。

## 使用角色與情境

- 記者／研究者、開發者：照樣可以下載組織、勸募、裁罰、政府補助、分類等資料集；要查某家企業捐給誰，看企業頁或打單筆 API。
- 管理員：確認整批出口關掉、說明文字一致。

## 逼問紀錄

- 問：要鎖的是原始資料還是彙整工具？／答：（使用者 2026-12-08）同意鎖彙整工具，並說「我的確要往後鎖一點，未來才有機會擴張這個模式」／因此：關掉整批出口，單頁照舊公開。
- 問：已經被下載過的 CSV 怎麼辦？／答：（agent 說明，使用者 2026-12-08 回「好，開票」）收不回，只能停止之後的更新／因此：不做任何追回或下架通知。
- 問：政府補助（`grants`）要不要一起拿掉？／答：agent 預設不拿——政府補助是政府開放資料、各機關本來就整批公開／因此：寫進〈條件確認〉讓使用者確認。
- 問：這個東西在哪一頁、給誰用？／答：`/data`、v1 API、MCP，給開發者與研究者；不新增頁面／因此：只改既有出口與說明。
- 問：誰看得到、誰能改？／答：拿掉的資料集誰都下載不到；單頁資料照舊所有人看得到；沒有人能改。

- 問：〈條件確認〉四條（拿掉兩份捐款資料集、grants 照舊、捐款類每天 500 次、`/donors/<id>` 只回前 10）？／答：（使用者 2026-12-08）「LK-256 全部同意」／因此：四條標已確認。

## 需求細節

- **開放資料**：`export_open_data` 不再匯出 `donations`（企業與團體捐款）與 `donors`（捐款企業）兩個資料集；伺服器上既有的這兩個檔案刪掉，`/data` 列表與資料說明（README、`open_data.py` 裡提到 donations／donors 的註記）一起拿掉。`/data` 頁加一句「企業捐款明細請看各組織頁與捐款企業頁，不提供整批下載」。`organizations`、`fundraising`、`penalties`、`grants`、`taxonomy` 照舊。
- **v1 API**：`/orgs/<ubn>/donors`、`/donors`、`/donors/<id>` 三支另外計一個捐款類每日上限（每個 IP 每天 500 次，跟現有每分鐘 60、每天 5,000 並存，先到先擋）；`/donors/<id>` 的受贈組織只回前 10 名（同 MCP `get_donor`），附「完整名單看企業頁」網址與 `total_orgs`。`openapi.json` 與 API 說明頁照改。
- **MCP**：`search_donors`、`get_donor` 已經是最多 10 筆，行為不改；工具說明補一句「不提供整批資料」。
- **說明文字**：`/about` 資料來源段、`llms.txt`、`/terms` 引用方式段、頁尾開放資料標示，凡是說「捐款資料可整批下載」的改掉；`llms.txt` 捐款企業頁的介紹照舊。
- 欄位權限：`donations`／`donors` 資料集 → 原本所有人可整批下載 → 改為不提供（同樣內容在組織頁、企業頁照舊所有人看得到）；`/donors/<id>` 第 11 名以後的受贈組織 → 原本 API 回得到 → API 不回、企業頁照舊顯示；其他欄位不涉及。

## 條件確認

| 條件（含分母） | 符合 | 擋掉 | 狀態 | 回答日 |
|---|---|---|---|---|
| 開放資料拿掉 `donations`、`donors` 兩個資料集（分母：prod 開放資料 7 個資料集；`donations` 53,352 筆） | 留下 5 個資料集 | 2 個資料集不再提供（53,352 筆捐款明細、19,102 個捐款人、1,774 個受捐組織），已下載過的收不回 | 已確認 | 2026-12-08 |
| 政府補助 `grants` 資料集照舊整批提供（分母同上 7 個資料集） | `grants` 照舊 | 0 | 已確認 | 2026-12-08 |
| v1 捐款類三支 API 每個 IP 每天 500 次（分母：prod 捐款企業 19,098 個、有捐款資料的組織 1,774 個） | 一般查詢不受影響 | 想整批翻完：組織捐款人 1,774 次要 4 天、企業明細 19,098 次要 39 天（原本 5,000/天 分別不到 1 天、4 天）；過去 30 天有沒有人超過 500 次——查不到：v1 限次沒有逐日留存紀錄 | 已確認 | 2026-12-08 |
| v1 `/donors/<id>` 受贈組織只回前 10 名（分母：prod 捐款企業 19,098 個） | 19,035 個企業完全不受影響 | 63 個企業受贈組織超過 10 家，合計 1,416 筆受贈關係改看企業頁 | 已確認 | 2026-12-08 |

## 這次可能會弄壞什麼

- W1 `/data` 頁：剩下 5 個資料集的下載連結、檔案大小、更新日期正常；舊的 donations／donors 網址回 404 而不是 500。
- W2 每天 06:45 `export_open_data` 排程：少兩個資料集後照常跑完，scores.log 沒有錯誤。
- W3 v1 API 其他端點（orgs、fundraising、penalties、grants、taxonomy、stats）的每分鐘／每天限次與回應不變。
- W4 MCP `search_donors`、`get_donor` 照常回答（它們內部呼叫 v1，不能被新的每日上限誤擋：站內請求本來不計次，要確認）。
- W5 捐款企業頁 `/donors/<id>` 與組織頁捐款人排行照舊完整顯示（前台用 `/api/*`，不是 v1）。

## 驗收標準

- [x] W1 `/data` 只列 5 個資料集、有「企業捐款明細不提供整批下載」說明；`/data/donations.csv`、`/data/donors.csv` 回 404。
- [x] W2 本機跑一次 `export_open_data`：產出 5 個資料集、沒有 donations／donors 檔，README 不再提到它們。
- [x] W3 同一個 IP 打捐款類 v1 第 501 次回 429，回應標頭寫出捐款類上限；其他 v1 端點不受影響。
- [x] `/api/v1/donors/<受贈超過 10 家的企業>` 只回 10 個組織、帶 `total_orgs` 與企業頁網址；`openapi.json` 同步。
- [x] W4 MCP `get_donor`、`search_donors` 各問一次正常。
- [x] W5 企業頁與組織頁捐款人排行跟改之前一樣。
- [x] `/about`、`llms.txt`、`/terms`、頁尾沒有再說捐款資料可整批下載。

## 邊界（明確不做什麼）

- 不改組織頁、企業頁、`/donors` 排行看得到的內容（原始資料照舊公開）。
- 不做 API 金鑰、帳號、付費方案。
- 不追回已被下載的舊檔、不發通知。
- 擋不住有心人逐頁爬公開網頁（那是 Cloudflare 限次的事，另由使用者設定）；這張只關掉一鍵整包與快速翻頁。
- 同議題資助者 API 的鎖在 LK-255。

## 開發備註（/dev 填寫）

- 開票時的 prod 查詢：`cache/lk-open-data-q.py`、`cache/lk-256-q.py`（不進版控）。
- **開放資料**：`open_data.DATASETS` 拿掉 `donations`、`donors`（連同 `donations_rows`／`donors_rows` 與只給它用的 `donor_rules.open_data_donations`）；README「限制」改寫、datapackage 描述拿掉捐款。
  舊檔網址不用另寫 404：`open_data_file` 只給 manifest 上的檔名，新版本換上後 `donations.*`、`donors.*` 自然 404（測試鎖住）。
- **v1 限次**：`npofile.ratelimit.V1DonorDayThrottle`（scope `v1_donor_day`，`500/day`），掛在 `DonorV1View`（`OrgDonors`、`DonorList`、`DonorDetail` 繼承）；跟 `v1_min`、`v1_day` 並存，三道都檢查、任一擋就 429。
  站內 SSR（沒 CF-Connecting-IP／帶站內密鑰）照 `V1Throttle.is_internal` 不計；MCP 本來就帶訪客真實 IP、不帶站內密鑰（LK-178 刻意的），所以 MCP 查捐款照訪客算進 500——這是要的（不然 MCP 變成繞路），不算誤擋。
  回應標頭多 `X-RateLimit-Limit-Donors-Day`、`X-RateLimit-Remaining-Donors-Day`（CORS expose 一起加）。捐款類 429 的訊息改成「企業捐款明細請看各組織頁與捐款企業頁，不提供整批下載」，原本那句「整批資料請改用開放資料下載」只留給其他端點（走查時發現的）。
- **`/donors/<id>` 前 10**：`DONOR_ORGS_LIMIT = 10`，加 `total_orgs`（`donor_by_org` 全部筆數，含政策性捐助受贈單位）與 `organizations_url`（企業頁）；openapi `VERSION` 1.0.0 → 1.1.0、`LOCKED_FIELDS` 與 `web/lib/api-docs.json` 範例同步。
  「欄位只加不刪」沒破：`organizations` 還在，只是筆數上限，文件頁與 openapi 都寫明。
- **MCP**：`get_donor` 的「還有 N 個組織」改看 `total_orgs`（不改的話 v1 只回 10 筆後永遠算成 0，會漏掉這句）；兩支工具說明加「不提供整批資料」；429 訊息補「捐款企業類每天 500 次」。
- **文字**：`/data` 資料集清單下面一句「企業捐款明細請看各組織頁與捐款企業頁，不提供整批下載」（捐款企業連到 `/donors`）；`/data` metadata 描述、`/about#sources` 末句、`/developers` 限次與整批資料兩段、`llms.txt`（資料集份數改成照實際數、API 限次、整包段加一句）。
  `/terms` 與頁尾查過沒有說捐款可整批下載的字，沒改。`/about#donors`「企業與團體捐款人全部列出」講的是網頁上看得到，照舊。
- **部署時要做（上 prod 那次）**：部署後在主機跑一次 `export_open_data`，再把 `OPEN_DATA_DIR/releases/` 下 CURRENT 以外的舊版本資料夾刪掉——舊版本裡還有 `donations.*`、`donors.*`（`_prune` 會留 2 份，不刪的話舊檔在主機上多留一天，雖然網址已經 404）。
- **驗證**：`make test-server`（全套）、`make test-web` 158 個、`make lint-web`、`make build-web` 過。
- 走查（HTTP 腳本）W1 開放資料、W2 匯出排程、W3 其他 v1 端點、W5 企業頁與組織頁捐款人資料：本機 `npofile_lk_256`（從範本複製）跑 `export_open_data` 產出 organizations 102,164／fundraising 5,176／penalties 1,013／grants 18,630／taxonomy 56 五份、沒有 donations／donors 檔、README 不提；`/api/open-data/files/donations.csv`、`donors.csv`、`.json` 都 404，其餘 200；stats、orgs、grants、penalties、fundraising、taxonomy 回 200、標頭 60／5000、沒有捐款類標頭；捐款類三支標頭 500 遞減；同一 IP 第 501 次 `/api/v1/donors/34` 回 429（每分鐘那道暫時放寬才打得到 501），同 IP 打 stats 照 200；遠雄人壽（受贈 79 個）v1 回 10 個、`total_orgs` 79、前 10 跟前台 `/api/donors/34` 一致，前台 API 照舊 79 個；沒 CF 標頭（站內 SSR）不計次。腳本 `cache/lk256-walk.py`（不進版控）。

- 走查（真人眼看）W1 `/data` 頁、W4 MCP、W5 捐款企業頁（2026-12-08 使用者核准預覽後補走；本機前台 next start＋後端，資料庫同上）：`/data` 列 5 個資料集，資料集清單下方「也可以單獨下載 README.md…」下一行是「企業捐款明細請看各組織頁與捐款企業頁，不提供整批下載。」（「捐款企業」連到 `/donors`，字級與上一行相同、不擠）；經前台網址 `/data/donations.csv`、`donors.csv`、`.json` 回 404，`organizations.csv`、`grants.csv`、zip 回 200；`/llms.txt` 寫「下面 5 份資料」、整包段那句說明、API 限次含「捐款類另計每天 500 次」。
  MCP 對 `/mcp` 發 initialize／tools/list／tools/call：兩支捐款工具說明有「不提供整批資料」；`search_donors`「遠雄」回 1 筆；`get_donor` 34 列前 10 個組織，最後寫「還有 69 個組織，請到網站看：…/donors/34」（79−10，`total_orgs` 生效）。企業頁 `/donors/34` 照舊「捐給 79 個組織，共 334 筆」、頁上 79 個組織連結。
  走查時踩到的環境事：前台 rewrites 在 build 時就把 `API_BASE` 寫死，本機要指到別的後端埠得帶 `API_BASE` 重 build，不然 `/data/*`、`/api/*` 轉發全 500（跟本票無關）。

- 2026-12-08 合進 prod 上線，驗收與走查全部打勾，2026-12-09 標完成。部署後「主機跑 `export_open_data` 並刪舊版本資料夾」這步這次沒有在主機上核對，若當時沒跑，舊版本的捐款檔最多再留一天就會被清掉（網址早已 404）。
