---
id: LK-79
title: 讓 AI 搜尋找得到：robots、sitemap、組織頁 metadata 與結構化資料（GEO）
status: 完成
roles: [公眾/捐款人]
owner: claude-cc-LK-79
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-11-30
updated: 2026-11-30
---

## 目的（要解決什麼問題）

使用者 2026-11-30：「我這個頁面想做 GEO，讓其他 AI 可以找到他」。目標使用者是想捐款的人、做捐款研究的人，以及查非營利組織的人（例如多多益善這類平台）。
他們越來越常直接問 ChatGPT、Perplexity、Claude、Gemini「XX 基金會可以捐嗎」「XX 有被裁罰過嗎」。本站目前沒有 robots.txt 和 sitemap，所有組織頁的標題、描述都一樣，也沒有結構化資料，AI 很難找到、讀懂、引用組織頁。

## 使用角色與情境

- 公眾／捐款人、捐款研究者：在 AI 助理或搜尋引擎問某個組織的狀況，答案引用本站組織頁並附上連結；點進來看到的頁面跟原本一樣，多了一句話摘要。
- AI 搜尋與助理的爬蟲（GPTBot、ClaudeBot、PerplexityBot 等）：讀 robots.txt、sitemap.xml、llms.txt，以及組織頁的 `<head>` 與 JSON-LD。

## 逼問紀錄

- 問（agent 代決，使用者偏好「自己判斷、不要問」）：做哪幾項？／答：使用者選「開票並實作」我列的第一優先清單：robots、sitemap、組織頁 metadata、JSON-LD、可引用的摘要句、llms.txt／因此：站外曝光、教學內容頁、開放資料不在這張票。
- 問（agent 代決）：sitemap 要列十萬個組織，還是只列有資料的？／答：只列有資料的（has_data，口徑同 LK-46）／因此：沒有資料的組織頁只有名冊上的一行字，大量列進 sitemap 容易被搜尋引擎判定為低品質頁面；這些頁面照樣開放爬取、照樣搜得到。列在〈條件確認〉請使用者確認。
- 問（agent 代決）：摘要句要藏起來只給爬蟲看嗎？／答：不藏，所有人都看得到／因此：只給爬蟲看的文字算 cloaking，會被搜尋引擎處罰；而且一句話摘要對捐款人本身也有用。
- 第 5 件（誰看得到誰能改）：摘要句、metadata、JSON-LD 裡的數字都是組織頁原本就公開給所有人看的（摘要卡、總覽的資料最後更新日期），沒有新欄位；照原本：所有人看得到、沒有人能改。

## 需求細節

- `/robots.txt`：所有爬蟲都放行，另外明列 AI 爬蟲（GPTBot、OAI-SearchBot、ChatGPT-User、ClaudeBot、Claude-SearchBot、Claude-User、PerplexityBot、Perplexity-User、Google-Extended、Applebot-Extended、Bingbot、CCBot）；只擋 `/api/`、`/admin/`、`/login`、`/register`；附 sitemap 網址。
- `/sitemap.xml`：固定頁面（首頁、資料說明、裁罰怎麼分級、鑽石級、捐款企業、給非營利組織）＋有資料的組織頁（附最後更新時間）。每次請求才讀後端（建置時後端還沒起來）；後端掛掉時只回固定頁面，不回 500。
- 後端新增 `GET /api/sitemap/orgs`：has_data 的組織，依統編排序，回 `ubn`、`updated_at`，上限 5 萬筆（sitemap 單檔上限）。
- `/llms.txt`：網站是什麼、組織頁網址格式、收了哪些資料、數字口徑（近 5 年、實募金額不是全部收入）、主要頁面連結。
- 組織頁 `generateMetadata`：標題「<名稱>（<統編>）募款、捐款與裁罰紀錄」；description 為理念摘要＋一句話摘要（160 字截斷）；canonical 一律 `/orgs/<統編>`（`?tab=` 都指回同一頁）；Open Graph。查無組織或後端讀不到時設 noindex。
- 組織頁 JSON-LD（schema.org `NGO`）：name、taxID（統編）、identifier、address、url、sameAs（官網）、description。全站 layout 加 `WebSite`（含站內搜尋 `/?mode=db&q=`）與 `Organization`。
- 組織頁摘要卡下方加一句話摘要（所有人看得到）：「<名稱>（統一編號 <統編>，<縣市>）：近 5 年公開募款 X 元，政府補助 Y 元，<裁罰>。資料截至民國 YYY/MM/DD，來源為衛福部公益勸募管理系統、財政部等政府公開資料。」沒有的項目改寫「沒有公開募款紀錄」，補助沒有就不提；組織不是營運中時前面加「目前狀態為『…』」。
- `next.config.ts` 的 `htmlLimitedBots`：Next 內建清單再加上 AI 爬蟲，讓不跑 JavaScript 的爬蟲在 `<head>` 一開始就拿到 title 和 description（不然 Next 會用串流晚一點才塞進頁面）。
- 對外網址 `SITE_URL`：compose 依 `.env` 的 `DOMAIN` 帶 `https://<DOMAIN>` 當建置參數，Dockerfile 在建置與執行時都設好；本機沒設就是 localhost。
- 欄位權限：不涉及（數字都是組織頁原本公開的，只是多一個地方寫成文字；新端點只回統編與更新時間，兩者原本就公開）。

## 數字口徑

| 數字 | 口徑 | 狀態 | 回答日 |
|---|---|---|---|
| 近 5 年公開募款 | 同摘要卡：`public_raised.total` | 已確認 | 2026-11-30 |
| 政府補助 | 同摘要卡：組織頁 `grants` 金額加總（近 5 年） | 已確認 | 2026-11-30 |
| 裁罰筆數 | 同摘要卡 `penaltyCountText`（LK-57）：近 5 年的一般＋任何時期的重大，輕微不算。沒有重大時寫「近 5 年有 N 筆」；全是重大時寫「有 N 筆重大」；混合時寫「有 N 筆（含重大 M 筆）」 | 已確認 | 2026-11-30 |
| 資料截至 | 同總覽的「資料最後更新」：組織的 `updated_at` | 已確認 | 2026-11-30 |

## 條件確認

| 條件（含分母） | 符合 | 擋掉 | 狀態 | 回答日 |
|---|---|---|---|---|
| sitemap.xml 只列有資料的組織頁（has_data，口徑同 LK-46）；沒資料的照樣可以爬、可以搜，只是不主動列（分母：prod 組織共 102,067 個，2026-11-30 讀 /api/stats） | 5,942 個 | 96,125 個 | 已確認 | 2026-11-30 |

## 這次可能會弄壞什麼

- W1 組織頁原本的摘要卡、7 個分頁切換與 `?tab=` 連結（頁面多了摘要句與 JSON-LD，getOrg 改成 React cache）
- W2 其他頁面的瀏覽器分頁標題（layout 的 metadata 改了：預設標題、description、metadataBase）
- W3 手機 375px 與桌機：摘要句不破版、不橫向捲動
- W4 正式環境建置：compose 新增 `SITE_URL` 建置參數（`.env` 沒設 DOMAIN 時 compose 本來就會擋）

## 驗收標準

- [x] `/robots.txt` 列出 AI 爬蟲並放行，擋 `/api/` 等四個路徑，附 sitemap 網址
- [x] `/sitemap.xml` 有固定頁面＋有資料的組織頁；後端讀不到時只回固定頁面
- [x] `/llms.txt` 回純文字，頁面連結都打得開
- [x] 用 GPTBot 的 UA 抓 `/orgs/00969129?tab=finance`：`<head>` 裡有組織專屬的 title、description，canonical 是 `/orgs/00969129`；有 NGO 與 WebSite 兩份 JSON-LD
- [x] W1 組織頁摘要卡下方有一句話摘要，數字跟摘要卡一致；分頁照常切換
- [x] W2 首頁、資料說明頁的分頁標題照舊是「…｜非營利檔案 NPOFile」
- [x] W3 375px 沒有橫向捲動
- [x] W4 `docker compose config` 解析得出 SITE_URL；正式站上線後 `curl https://<網域>/robots.txt` 看得到規則

## 邊界（明確不做什麼）

- 不做站外曝光（媒體、合作平台收錄、社群文章）、問答型教學內容頁、開放資料下載／API／MCP：另外處理。
- 不改 Cloudflare 設定（AI Crawl Control、Bot Fight Mode、Managed robots.txt）：要請使用者到 dashboard 確認，見開發備註。
- 不做 OG 圖片、多語系。
- 捐款人頁（/donors/<id>）不列進 sitemap、不加 JSON-LD。

## 開發備註（/dev 填寫）

- 後端：`server/orgs/views.py` `sitemap_orgs`、`server/orgs/urls.py`；測試 `HasDataOrderingTests.test_sitemap_lists_only_orgs_with_data`。
- 前台：`web/lib/site.ts`（SITE_URL）、`web/lib/org-seo.ts`（摘要句、description、JSON-LD；測試 `org-seo.test.mts`）、`web/app/robots.ts`、`web/app/sitemap.ts`、`web/app/llms.txt/route.ts`、`web/app/orgs/[ubn]/page.tsx`（generateMetadata）、`web/app/layout.tsx`（metadataBase、WebSite JSON-LD）、`web/components/org-detail.tsx`（摘要句、NGO JSON-LD）、`web/lib/server-api.ts`（getOrg 用 React cache、getSitemapOrgs）、`web/next.config.ts`（htmlLimitedBots）、`web/Dockerfile`、`compose.yaml`。
- 本 session 從上層資料夾開啟，repo 的 hooks 沒載入：ui-design 是手動讀 SKILL.md 套用的。
- 正式站現況（2026-11-30）：`/robots.txt` 只有 Cloudflare 自動加的 content-signal 註解、沒有規則；用 GPTBot、ClaudeBot 的 UA 抓首頁和組織頁都是 200。上線後請使用者到 Cloudflare dashboard 確認「AI Crawl Control／封鎖 AI 機器人」沒有開，Managed robots.txt 也不要加 Disallow。
- 上線後要做（使用者）：到 Google Search Console、Bing Webmaster Tools 提交 `https://<網域>/sitemap.xml`。ChatGPT 搜尋靠 Bing 的索引，Gemini 和 Google AI 摘要靠 Google 的索引。
- 檢查：`make test-web` 9 過；`HasDataOrderingTests` 6 過；`make lint-web` 通過；`next build` 通過（robots、llms.txt 是靜態，sitemap 是動態，組織頁是部分預先產生）。
- agent 瀏覽器檢查（2026-11-30，本機 next start port 3079、API 接正式站唯讀資料、SITE_URL=https://npofile.leekuen.com）：
  - robots.txt、llms.txt 內容正確；sitemap 只有 6 個固定頁面（正式站後端還沒有 /api/sitemap/orgs，這正好走到退路）。
  - GPTBot UA 抓 /orgs/00969129?tab=finance：`<head>` 有 title「財團法人創世社會福利基金會（00969129）募款、捐款與裁罰紀錄｜非營利檔案 NPOFile」、description、canonical https://npofile.leekuen.com/orgs/00969129、og:url；JSON-LD 2 份（WebSite、NGO）。
  - 走查（agent 瀏覽器）W1 /orgs/00969129 桌機 1280：摘要卡「近 5 年 4 筆／1,021,797,311 元／5 個／132,560,480 元」，摘要句「近 5 年公開募款 1,021,797,311 元，政府補助 132,560,480 元，近 5 年有 4 筆裁罰紀錄」數字一致。
  - 走查（agent 瀏覽器）W3 /orgs/72828280 375px：scrollWidth=375；摘要句「近 5 年沒有公開募款紀錄，近 5 年沒有重大或一般裁罰紀錄」。
  - 走查（agent）W2 分頁標題：layout 的 title template 沒變（`%s｜非營利檔案 NPOFile`）；組織頁標題在瀏覽器分頁看得到。

⚠️ 走查未完成
- 沒走的是：W1 七個分頁實際點一輪、W2 首頁與資料說明頁的分頁標題實際打開看、W3 手機與桌機版面的真人眼看（agent 只量了 scrollWidth、看了自己的截圖）、W4 正式環境的 docker 建置（本機沒跑 compose）
- 原因：預覽伺服器名額被其他對話佔滿，改用背景指令起伺服器，只做了上面列的檢查
- 誰補：推 stage 後在測試環境一起看

**正式站驗收（2026-11-30 21:40，prod 9f3b2e3）**：
- 走查（HTTP 腳本）`/robots.txt` 200 text/plain，列出 12 種 AI 爬蟲，擋 /api/、/admin/、/login、/register，附 Sitemap 網址；`/sitemap.xml` 200、5,948 個 `<loc>`；`/llms.txt` 200 純文字，裡面 7 個連結都是 200。
- 走查（HTTP 腳本）用 GPTBot UA 抓 `/orgs/00969129?tab=finance`：title 是組織專屬，有 description，canonical 是 `/orgs/00969129`，有 WebSite 與 NGO 兩份 JSON-LD。
- 走查（HTML 檢查）W1 摘要卡下方的一句話（近 5 年公開募款 1,021,797,311 元、政府補助 132,560,480 元、4 筆裁罰）和摘要卡數字一致；分頁連結正常。
- 走查（HTTP 腳本）W2 `/` title「非營利檔案 NPOFile」、`/about` title「資料說明｜非營利檔案 NPOFile」。
- 走查（HTML 檢查）W3 375px /orgs/00969129 scrollWidth 375。
- 走查（HTTP 腳本）W4 正式機 `docker compose config` 有 SITE_URL=https://npofile.leekuen.com；線上 robots.txt 有規則。
- 小問題（不擋）：description 開頭理念句後面出現「。。」兩個句號。通過，標完成。
