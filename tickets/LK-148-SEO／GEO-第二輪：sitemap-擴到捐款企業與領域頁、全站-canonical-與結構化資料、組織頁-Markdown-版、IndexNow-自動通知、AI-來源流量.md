---
id: LK-148
title: SEO／GEO 第二輪：sitemap 擴到捐款企業與領域頁、全站 canonical 與結構化資料、組織頁 Markdown 版、IndexNow 自動通知、AI 來源流量
status: 完成
roles: [公眾/捐款人]
owner: claude-cc-LK-148
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-01
updated: 2026-12-01
---

## 目的（要解決什麼問題）

使用者 2026-12-01：「擴張這個頁面的 GEO、SEO 做法盡可能多做一點，可以安排階段，但盡可能都自動的」。LK-79 已有 robots、sitemap、llms.txt、組織頁 metadata 與 NGO 結構化資料；正式站實測還有這些缺口：sitemap 只有組織頁（沒有 1,464 個捐款企業頁、56 個領域頁）；首頁、資料說明、鑽石級、捐款企業、給非營利組織、裁罰分級六頁沒有 canonical 與自己的描述；捐款企業頁、領域頁沒有結構化資料；組織頁 description 出現「。。」；更新後只能等搜尋引擎自己來抓；後台看不出有多少人是從 ChatGPT 等 AI 助理點進來的。這張是 SEO／GEO 第二輪（第一階段：全自動、不改畫面的部分）。

## 使用角色與情境

- 公眾／捐款人、記者與研究者：在 Google、Bing、ChatGPT、Perplexity、Claude、Gemini 問「XX 基金會有被裁罰嗎」「哪些企業捐給 XX」「兒少領域有哪些組織」，答案引用並連到本站的組織頁、捐款企業頁、領域頁。
- AI 助理與搜尋引擎的爬蟲：讀 sitemap、llms.txt、各頁 JSON-LD、組織頁 Markdown 版；Bing 等收到 IndexNow 通知後回來重抓。
- 管理員：在後台「網站流量」看 AI 助理帶來多少瀏覽。

## 逼問紀錄

- 問（agent 代決，使用者偏好「自己判斷、不要問」）：這一輪做哪些？／答：只做不改畫面、上線後自動運作的（sitemap、canonical、結構化資料、Markdown 版、llms.txt、IndexNow、AI 來源流量）／因此：要動畫面的（組織頁常見問答區、主題落地頁）與要使用者自己操作的（Google Search Console、Bing Webmaster Tools、Cloudflare 設定）放到後面階段，另外開票或列給使用者。
- 問（agent 代決）：沒有資料的 9.6 萬個組織頁要不要加 noindex？／答：不動／因此：LK-79 已確認「沒資料的照樣可以爬、可以搜，只是不主動列」，這張不推翻。
- 問（agent 代決）：Markdown 版會不會被搜尋引擎當成重複內容？／答：HTTP 標頭帶 `Link: rel="canonical"` 指回 HTML 組織頁／因此：搜尋引擎只收 HTML 那頁，AI 助理照樣讀得到 Markdown。
- 問（agent 代決）：IndexNow 要送哪些網址？／答：每天只送最近 26 小時有更新、有資料的組織頁；第一次或改版後手動 `--all` 送全部／因此：不會每天把 6 千頁全送一遍被當成濫用。
- 第 5 件（誰看得到誰能改）：結構化資料、Markdown 版、llms.txt 的內容都是頁面上原本公開的欄位；新端點 `/api/sitemap/donors` 只回捐款企業頁編號與最近捐款日（捐款企業頁原本就公開）；AI 來源流量只在後台給有流量權限的管理員看。

## 需求細節

- 組織頁 description：理念句結尾已有句號（或其他標點）時不再補一個，不會出現「。。」。
- canonical＋描述：首頁 `/`、`/about`、`/diamond`、`/donors`、`/for-orgs`、`/penalty-levels` 各自有 canonical（帶 `?q=`、`?page=` 的都指回該頁）；後五頁各有一句自己的 meta description。
- sitemap.xml：固定頁面＋有組織的領域頁（大類、小類、服務對象）＋有資料的組織頁（lastmod）＋公開的捐款企業頁（lastmod＝最近一筆有日期的捐款日）。每一段讀不到後端就略過那一段，不回 500。
- 後端新增 `GET /api/sitemap/donors`：跟 `/donors` 排行同一個範圍（`donor_rules.public_donors()`：企業與團體、沒隱藏、近 5 年有捐款），回 `id`、`last_donated_on`。
- 結構化資料（JSON-LD）：
  - 組織頁：`ProfilePage`（dateModified＝資料更新時間、mainEntity 指向組織）＋`BreadcrumbList`（首頁 › 主要領域 › 組織）＋`NGO`（原本的，再加 logo）。
  - 捐款企業頁：`ProfilePage`＋`BreadcrumbList`（首頁 › 捐款企業 › 這家）＋企業是 `Corporation`、團體是 `Organization`（有統編才放 taxID、有登記名稱放 legalName、地址）。
  - 領域頁：`CollectionPage`（mainEntity 是近 5 年募款較多的組織清單 `ItemList`）＋`BreadcrumbList`。
  - 給非營利組織頁：畫面上 5 題常見問答的 `FAQPage`（有連結的那一題另外寫一份同內容的純文字）。
  - 資料說明頁：整個資料庫當成 `Dataset`（說明、涵蓋範圍台灣、免費、isBasedOn 列出頁面上全部政府來源），給 Google 資料集搜尋與 AI 看。
  - 全站 `Organization`（出版者）加 logo、description、publishingPrinciples（資料說明頁）。
- 組織頁 Markdown 版：`/orgs/<統編>/summary.md`，內容：標題、一句話摘要、基本資料（統編、類型、縣市、狀態、地址、官網、領域、服務對象、揭露層級、完整頁面網址、資料日期）、在做什麼（AI 整理過的理念，規則同 LK-97）、近 5 年勸募表、財務表（最近 5 年）、政府補助前 10 筆、企業與團體捐款人前 10 名、裁罰（只列直接顯示的，口徑同 LK-57）、資料說明與引用建議。標頭 `Content-Type: text/markdown`、`Link: rel="canonical"` 指回組織頁；組織頁 `<head>` 加 `<link rel="alternate" type="text/markdown">`。查無組織 404、後端讀不到 503。
- llms.txt：加「給 AI 助理：讀資料的方式」（Markdown 版網址、站內搜尋網址、回答「可以捐嗎」時列事實不背書）、「引用方式」、「依領域與服務對象找組織」（讀後端即時組織數，不列「非公益類」；讀不到就整段不列）、捐款企業頁網址格式。
- IndexNow：前台 `/indexnow-key.txt` 回金鑰（公開的、不是秘密，前後台各一份常數）；後端 `manage.py indexnow_ping`（預設送最近 26 小時有更新的有資料組織頁，`--all` 送固定頁面＋全部有資料組織頁＋捐款企業頁，`--dry-run` 只印數量）；SITE_URL 不是 https 正式網址就略過。排程每天 09:15（`docker/crontab`、`deploy/crontab` 兩份都加）。
- robots.txt：多放行 `/api/orgs/*/logo`、`/api/orgs/*/badge.svg`（圖片；NGO 結構化資料的 logo 在這裡），其他 `/api/` 照擋。
- AI 來源流量：前台流量紀錄在沒有 referrer 時改用網址的 `utm_source`（ChatGPT 的連結會帶 `?utm_source=chatgpt.com`）；後台「網站流量」多一格「AI 助理帶來」：合計與各家（ChatGPT、Perplexity、Claude、Gemini、Copilot、DeepSeek、Kimi、豆包、Grok 等，子網域也算）。
- Bing Webmaster Tools 驗證檔：`web/public/BingSiteAuth.xml`（使用者 2026-12-01 從 Bing 下載，網址 `/BingSiteAuth.xml`；內容只是 Bing 帳號的驗證碼，公開的）。
- 欄位權限：不涉及（全是原本公開的欄位換個格式；AI 來源流量只在後台、權限同原本的網站流量頁）。

## 數字口徑

| 數字 | 口徑 | 狀態 | 回答日 |
|---|---|---|---|
| Markdown 版與結構化資料裡的募款、補助、裁罰、資料日期 | 同 LK-79 的一句話摘要（`orgSummarySentence`），沒有新口徑 | 已確認 | 2026-11-30 |
| AI 助理帶來的瀏覽 | 期間內 `referrer_host` 是 AI 助理網域（含子網域）的瀏覽筆數；只算點連結進來的人，不算 AI 爬蟲 | 已確認 | 2026-12-01 |

## 條件確認

| 條件（含分母） | 符合 | 擋掉 | 狀態 | 回答日 |
|---|---|---|---|---|
| sitemap 列捐款企業頁：跟 /donors 排行同範圍（企業與團體、沒隱藏、近 5 年有捐款；個人不列）（分母：捐款人總數查不到：正式站只有公開 API，2026-12-01 讀 /api/donors） | 1,464 個 | 查不到：只有公開 API | 已確認 | 2026-12-01 |
| sitemap 與 llms.txt 列領域頁：有組織的才列；llms.txt 另外不列「非公益類」（分母：正式站領域節點 56 個，2026-12-01 讀 /api/taxonomy） | sitemap 56 個；llms.txt 16 個（大類 8＋服務對象 8，小類只在 sitemap） | sitemap 0 個；llms.txt 不列「非公益類」1 個 | 已確認 | 2026-12-01 |
| IndexNow 每天只送最近 26 小時有更新、有資料的組織頁（分母：有資料的組織 5,947 個，2026-12-01 讀 /api/stats） | 查不到：要看當天有幾家更新 | 查不到 | 已確認 | 2026-12-01 |

## 這次可能會弄壞什麼

- W1 組織頁（JSON-LD 改成三段、head 多 Markdown 連結、description 改標點）：畫面與 7 個分頁不變
- W2 捐款企業頁、領域頁（多一段 `<script>`）：畫面不變
- W3 首頁、資料說明、鑽石級、捐款企業、給非營利組織、裁罰分級的瀏覽器分頁標題（metadata 改了）
- W4 sitemap.xml 在後端讀不到時（正式站還沒有 /api/sitemap/donors 時也是）
- W5 網站流量紀錄（前台 tracker 多讀 utm_source）與後台網站流量頁

## 驗收標準

- [x] W1 `/orgs/72818419` description 沒有「。。」；JSON-LD 有 ProfilePage、BreadcrumbList（首頁 › 教育 › 均一）、NGO（含 logo）；head 有 text/markdown alternate
- [x] W2 `/donors/68` 有 Corporation＋麵包屑；`/categories/welfare.family` 有 CollectionPage（10 個組織）＋麵包屑
- [x] W3 六頁各有 canonical，標題照舊是「…｜非營利檔案 NPOFile」
- [x] W4 sitemap 在正式站還沒有捐款企業端點時照樣回 200（固定頁＋56 領域頁＋組織頁）
- [ ] W5 正式站上線後：開 `/?utm_source=chatgpt.com` 的新訪客，後台網站流量「AI 助理帶來」+1（不是管理員、沒開 notrack 的瀏覽器）
- [x] `/orgs/72818419/summary.md` 回 Markdown、canonical 標頭指回組織頁
- [x] `/indexnow-key.txt` 回金鑰；`indexnow_ping` 正式網址才送、localhost 略過（後端測試）
- [x] 正式站上線後：`indexnow_ping --all` 回 HTTP 200（7,412 個網址）
- [x] `/for-orgs` 有 FAQPage（5 題）；`/about` 有 Dataset（19 個來源）

## 邊界（明確不做什麼）

- 不改畫面：組織頁常見問答區、領域×縣市主題頁、排行榜頁、可引用的「引用本頁」按鈕另外開票（第二階段）。
- 不做開放資料下載、公開 API、MCP 伺服器（第三階段）。
- 不碰 Cloudflare、Google Search Console、Bing Webmaster Tools 設定（要使用者登入，列在開發備註）。
- 沒資料的組織頁不加 noindex（LK-79 已確認）。
- 不追蹤 AI 爬蟲的造訪次數（爬蟲不跑網頁程式，要看請用 Cloudflare AI Crawl Control）。

## 開發備註（/dev 填寫）

- 後端：`server/orgs/views.py` `sitemap_donors`、`server/orgs/urls.py`、`server/orgs/management/commands/indexnow_ping.py`、`server/npofile/settings.py`（INDEXNOW_KEY）、`server/analytics/stats.py`（AI_HOSTS、ai_referrals）與後台模板、`docker/crontab`＋`deploy/crontab`（每天 09:15 indexnow）。測試：`orgs.tests.test_indexnow`（3）、`test_donation_purpose.SitemapDonorsTests`、`analytics.tests.test_analytics.AiReferralTests`。
- 前台：`web/lib/structured-data.ts`（各頁 JSON-LD；測試 `structured-data.test.mts`）、`web/lib/org-markdown.ts`（Markdown 版；測試 `org-markdown.test.mts`）、`web/app/orgs/[ubn]/summary.md/route.ts`、`web/app/indexnow-key.txt/route.ts`、`web/app/sitemap.ts`、`web/app/llms.txt/route.ts`、`web/app/robots.ts`、六個靜態頁的 metadata、`web/app/layout.tsx`、`web/components/{org-detail,donor-detail,category-overview,page-view-tracker}.tsx`、`web/lib/org-seo.ts`（「。。」）。
- ui-design：本票只加 `<script type="application/ld+json">` 與 metadata，不改任何看得到的畫面；元件檔寫入時用 `cache/ui-design-override` 放行，事後已刪。
- 檢查：`make test-web` 45 過；後端 analytics＋orgs.tests.test_orgs＋test_indexnow＋test_donation_purpose 82 過；`tsc --noEmit`、eslint 通過；`next build` 通過。
- 走查（HTTP 腳本，本機 next start port 3148、API 接正式站唯讀資料、SITE_URL=https://npofile.leekuen.com，2026-12-01）：
  - 走查（HTTP 腳本）W1 GPTBot UA 抓 `/orgs/72818419`：description「以免費學習影片與練習題，…落實教育平權。財團法人均一平台教育基金會（統一編號 72818419，宜蘭縣）：…」沒有「。。」；JSON-LD WebSite｜Organization｜ProfilePage｜BreadcrumbList(首頁、教育、財團法人均一平台教育基金會)｜NGO(taxID=72818419, logo=/api/orgs/72818419/logo?v=…)；有 `<link rel="alternate" type="text/markdown">`。畫面元件只多 script 標籤。
  - 走查（HTTP 腳本）W2 `/donors/68` ProfilePage｜BreadcrumbList(首頁、捐款企業、中國信託商業銀行)｜Corporation；`/categories/welfare.family` CollectionPage(10 個)｜BreadcrumbList(首頁、社會福利、家庭支持領域的非營利組織)。
  - 走查（HTTP 腳本）W3 六頁 canonical 都是自己的網址（首頁 `https://npofile.leekuen.com`）。
  - 走查（HTTP 腳本）W4 sitemap 6,009 個 `<loc>`（固定 6＋領域 56＋組織 5,947）；正式站還沒有 `/api/sitemap/donors`，捐款企業段落空著、沒有 500。
  - `/orgs/72818419/summary.md` 200 `text/markdown`、`link: <https://npofile.leekuen.com/orgs/72818419>; rel="canonical"`；`/indexnow-key.txt` 200；`/apple-icon.png` 200；`/for-orgs` FAQPage 5 題；`/about` Dataset 19 個來源；llms.txt 新段落與領域清單正確。

⚠️ 走查未完成
- 沒走的是：W5 正式站的 AI 來源流量實際 +1、正式站 indexnow_ping 實送
- 原因：要正式站上線、正式網址才會送；本機 localhost 依設計略過
- 誰補：上 prod 後 agent 跑 `indexnow_ping --all` 並用 utm_source 網址看後台

## 之後的階段（給使用者看順序）

- 第 0 階段（使用者，約 15 分鐘，越早越好）：Google Search Console 用 Cloudflare DNS 驗證 `npofile.leekuen.com` 並提交 sitemap；Bing Webmaster Tools 從 Search Console 匯入；Cloudflare「AI Crawl Control／封鎖 AI 機器人」維持關閉。
- 第 1 階段（本票，全自動）：上線後 agent 跑一次 `indexnow_ping --all`，之後每天 09:15 自動送。
- 第 2 階段（另開票，動畫面）：組織頁「常見問答」區（有沒有被裁罰、近 5 年募多少、揭露幾級，同一份給 FAQPage）、「引用本頁」按鈕、領域×縣市主題頁、年度募款排行頁。
- 第 3 階段（另開票）：開放資料下載（CSV／JSON＋Dataset distribution）、給 AI 代理用的公開 API 或 MCP、Wikidata 補 NPOFile 識別碼、外部連結（g0v、媒體、合作平台）。

**正式站驗收（2026-12-01，prod 5718c70）**：
- 走查（HTTP 腳本）sitemap 7,468 個 `<loc>`（捐款企業 1,459、領域 56；捐款企業比開票時 1,464 少 5，是同日 LK-144 合併重複公司）；robots 有 `Allow: /api/orgs/*/logo`、`badge.svg`。
- 走查（HTTP 腳本）W1 GPTBot UA 抓 `/orgs/72818419`：WebSite｜Organization｜ProfilePage｜BreadcrumbList(首頁、教育、財團法人均一平台教育基金會)｜NGO(含 logo)；頁面沒有「。。」。
- `/orgs/72818419/summary.md`、`/indexnow-key.txt`、`/BingSiteAuth.xml` 都是 200；llms.txt 有 Markdown 版說明。
- 排程容器 crontab 有 `15 9 * * * … indexnow_ping`。
- `indexnow_ping --all`：第一次回 403 SiteVerificationNotCompleted（對方還沒讀金鑰檔），約 10 分鐘後重送 HTTP 200，已通知 7,412 個網址。
- 使用者完成 Google Search Console（驗證 leekuen.com 網域、提交 https://npofile.leekuen.com/sitemap.xml）；Cloudflare AI Crawl Control 沒有封鎖 AI 爬蟲（近 7 天 117 次、115 次放行）。
- W5（AI 來源流量 +1）沒有實測：要真的有人從 AI 助理點進來；邏輯有後端測試 `AiReferralTests`。通過，標完成。
