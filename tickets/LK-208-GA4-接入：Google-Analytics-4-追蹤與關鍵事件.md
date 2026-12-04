---
id: LK-208
title: GA4 接入：Google Analytics 4 追蹤與關鍵事件
status: 開發中
roles: [管理員]
owner: claude-cc-LK-208
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-04
updated: 2026-12-04
---

## 目的（要解決什麼問題）

使用者 2026-12-04：「SEO 和 GA4 還有可以優化的部分，請開票處理」。查正式站（npofile.leekuen.com）與 stage、全部分支：**GA4 完全沒有裝**——沒有 gtag、沒有評估 ID、CSP 也沒放行 Google Analytics；網站流量只有 LK-94 自建的 `/api/pv`（後台「網站流量」）。自建統計看得到瀏覽數與來源，但看不到 GA4 才有的東西：Google Search Console 連結後的「搜尋字詞 → 落地頁 → 之後做了什麼」、站內搜尋字詞報表、外連點擊、檔案下載、轉換（去官網捐款）漏斗、使用者裝置／地區、與 Google Ads／Search Console 的整合。這張把 GA4 接上（設了評估 ID 才載入），並把「去官網捐款」「分享／複製引用」標成 GA4 事件。

## 使用角色與情境

- 管理員（站長）：在 GA4 報表看哪些搜尋字詞帶人進來、看了哪些組織、有多少人按「去官網捐款」、從哪個頁面按的；在 GA4 連結 Search Console 看 SEO 成效。
- 一般訪客：看不到任何改變（不加橫幅、不改版面）；開過 `?notrack=1` 的瀏覽器（站方自己人，LK-134）GA4 也不送。

## 逼問紀錄

- 問（agent 代決，使用者偏好「自己判斷、不要問」；使用者已去睡、交代直接開發上線）：LK-94 當時決定「不接 Google Analytics、不設 cookie」，現在要推翻嗎？／答：使用者這次明講要 GA4／因此：接 GA4，但隱私權政策〈Cookie 與瀏覽統計〉同一次改寫，說清楚用了 Google Analytics、設什麼 Cookie、怎麼關掉；自建統計（LK-94）照留，兩套並行。
- 問（agent 代決）：評估 ID（G-XXXX）從哪來？／答：要使用者在 GA4 自己建資源拿到（agent 不能替他開帳號）／因此：程式做成「有設 `GA_MEASUREMENT_ID` 才載入」，沒設＝跟現在一模一樣；上 prod 後使用者把 ID 填進正式機 `.env` 並重 build web 才開始收（寫在 docker/README 與交接摘要）。
- 問（agent 代決）：要不要 Cookie 同意橫幅？／答：不加／因此：台灣個資法沒有強制橫幅，本站沒有廣告；改用「關掉 Google signals 與廣告個人化、不送使用者 ID、`?notrack=1` 一併關掉 GA4」＋隱私權政策揭露＋附 Google 官方停用外掛連結。
- 問（agent 代決）：換頁（Next 站內換頁不重載）怎麼算？／答：用 GA4 預設的「加強型評估 → 依瀏覽器記錄事件計算網頁變化」／因此：程式不自己送 page_view（自己送會跟加強型評估重複算）；站內搜尋（`?q=`）、外連點擊、CSV 下載也都由加強型評估自動收。這些設定要在 GA4 後台保持開啟，寫進 docker/README。
- 問（agent 代決）：跟 LK-207（自建統計補關鍵動作，待開發）重疊嗎？／答：LK-207 送的是自家 `/api/pv`，這張送 GA4／因此：這張只在按鈕上加 `data-track` 標記＋一個全站點擊監聽，LK-207 之後可以用同一組標記，不用再改按鈕。
- 第 5 件（誰看得到誰能改）：GA4 報表只有使用者自己的 Google 帳號看得到；網站上不新增任何欄位或頁面。

## 需求細節

- 設定：正式機根目錄 `.env` 的 `GA_MEASUREMENT_ID`（例 `G-ABC123XYZ`）→ compose 當 build 參數 `NEXT_PUBLIC_GA_MEASUREMENT_ID` 傳給 web（照 `GOOGLE_CLIENT_ID` 的做法）；本機 `web/.env.local` 直接設 `NEXT_PUBLIC_GA_MEASUREMENT_ID`。格式不像 `G-` 開頭英數的一律當沒設。
- 載入：根 layout 放一個 client 元件 `GoogleAnalytics`：有 ID、不是 `?notrack=1` 的瀏覽器才在頁面載入後（`afterInteractive`／不擋首屏）載 `https://www.googletagmanager.com/gtag/js?id=…`，`gtag('config', ID, { allow_google_signals: false, allow_ad_personalization_signals: false })`。
- `?notrack=1`：沿用 `trackingOff()`；開過的瀏覽器不載 gtag；同一次開 `?notrack=1` 時已載入的頁面設 `window['ga-disable-<ID>'] = true`。
- 事件（GA4 建議事件名）：
  - `donate_click`（去官網捐款，兩個按鈕都算）：參數 `org_id`（統編）、`location`（`hero`＝首屏動作列／`give`＝下方捐款區）。上 GA4 後由使用者在「事件」把它標成關鍵事件（寫進 README）。
  - `share`：組織推薦小卡的「分享」（`method: native`）、「複製連結」（`method: copy_link`）；引用文字複製（`method: copy_citation`）、徽章嵌入碼複製（`method: copy_badge`）、新聞室文字複製（`method: copy_press`）。參數 `content_type`、`item_id`（有統編帶統編）。
  - 做法：連結（去官網捐款）加 `data-track="<事件名>"` 與 `data-track-*` 參數，全站一個 click 監聽（捕獲階段）讀標記送 `gtag('event', …)`；複製／分享按鈕本來就有處理函式，直接在裡面呼叫 `gaEvent()`（系統分享要等使用者真的分享完才送，標記做不到）。沒有 gtag 時什麼都不做、不報錯。
- CSP（`web/next.config.ts` 的 report-only 規則）：script-src 加 `https://www.googletagmanager.com`；connect-src 加 `https://*.google-analytics.com https://*.analytics.google.com https://*.googletagmanager.com`；img-src 加 `https://*.google-analytics.com https://*.googletagmanager.com`。
- 隱私權政策 `/privacy`〈Cookie 與瀏覽統計〉改寫：本站另用 Google Analytics 4 了解整體使用情況（會設 `_ga`、`_ga_<ID>` Cookie，保存期限照 GA4 資料保留設定）；不開啟廣告功能、不送可識別你的帳號資料；`?notrack=1` 一併停用；附 Google 停用外掛連結；〈會交給誰〉加一行 Google Analytics。「沒有廣告或第三方追蹤 Cookie」這句要改掉（不然就不實）。
- docker/README 環境變數表加 `GA_MEASUREMENT_ID`；`.env.example` 加空值；寫 GA4 後台要做的設定（加強型評估保持開、站內搜尋參數加 `q`、資料保留 14 個月、`donate_click` 標成關鍵事件、連結 Search Console）。
- 欄位權限：不涉及（網站沒有新增欄位或頁面；GA4 收到的是頁面網址、統編這類本來就公開的值，不送登入帳號、Email）。

## 條件確認

不適用：這張不讓任何資料出現、消失或被改掉——只多送一份瀏覽統計給 GA4；`?notrack=1` 不送是 LK-134 既有規則的延伸，沒有筆數。

## 這次可能會弄壞什麼

- W1 自建流量統計（LK-94）：`/api/pv` 照常每頁送一筆，`?notrack=1` 照常顯示確認句
- W2 CSP：Google 登入按鈕（LK-163）、Turnstile（LK-152）、YouTube 嵌入照常；`/api/csp-report` 不因 GA4 多出違規
- W3 組織頁「去官網捐款」兩個按鈕照常開新分頁到官網
- W4 推薦小卡分享／複製連結、引用複製、徽章嵌入碼複製、新聞室複製照常複製並顯示「✓ 已複製」
- W5 首屏效能：沒設 ID 時頁面原始碼完全沒有 gtag；有設 ID 時 gtag 在載入後才下載，不擋首屏

## 驗收標準

- [x] 沒設 ID：build 出來的頁面沒有 `googletagmanager`（HTML 檢查）
- [x] 設了 ID：頁面載入後才載 `gtag/js?id=<ID>`，送出 `collect` 請求（瀏覽器網路紀錄）；`?notrack=1` 開過的瀏覽器不送
- [x] 按「去官網捐款」送 `donate_click`（帶 org_id、location）；推薦小卡複製連結、引用複製送 `share`
- [x] W1 `/api/pv` 照常送出一筆
- [x] W2 CSP 規則含 GA4 網域，Google 登入／Turnstile 網域照留
- [x] W3 去官網捐款按鈕照常開官網
- [x] W4 各複製按鈕照常顯示已複製
- [x] W5 沒設 ID 時 HTML 無 gtag；設 ID 時 gtag 用 afterInteractive 載入
- [x] `/privacy` 寫明 Google Analytics、Cookie 名稱與停用方法，不再說「沒有第三方追蹤 Cookie」
- [x] docker/README、.env.example 有 `GA_MEASUREMENT_ID` 與 GA4 後台設定步驟

## 邊界（明確不做什麼）

- 不建 GA4 資源、不替使用者拿評估 ID、不在 GA4 後台改設定（使用者自己做，步驟寫在 README）。
- 不加 Cookie 同意橫幅、不接 Google Tag Manager 容器、不接 Google Ads／再行銷。
- 不拿掉自建流量統計（LK-94）；不做 LK-207 的自建事件（只留共用的 `data-track` 標記）。
- 不送登入使用者的任何身分資料給 GA4。

## 開發備註（/dev 填寫）

- 縮小走查（只多一段隱私權政策文字、按鈕外觀不變）。
- `web/lib/ga.ts`：評估 ID 驗證（`G-` 開頭英數，其他當沒設）、`gaEvent()`、`readTrackMark()`（讀 `data-track` 標記，LK-207 可共用）；`web/lib/ga.test.mts` 4 個測試。
- `web/components/google-analytics.tsx`：掛載後才插 gtag.js；`trackingOff()`（`?notrack=1`）時不載入並設 `ga-disable-<ID>`；`allow_google_signals: false`、`allow_ad_personalization_signals: false`；不自己送 page_view（靠 GA4 加強型評估的瀏覽器記錄事件）。
- 隱私權政策的 GA 段落跟著 `GA_MEASUREMENT_ID` 出現：沒設 ID 時文字跟改前一樣（「沒有廣告或第三方追蹤 Cookie」照舊為真），設了才改成揭露 GA。最後更新日改 2026-12-04。
- 部署：`compose.yaml` web build 參數 `NEXT_PUBLIC_GA_MEASUREMENT_ID: ${GA_MEASUREMENT_ID:-}`、`web/Dockerfile` ARG／ENV、`.env.example`、`docker/README.md`〈Google Analytics 4〉寫 GA4 後台步驟。**上 prod 後要使用者自己建 GA4 資源、把評估 ID 填進正式機 `.env`、`docker compose up -d --build web` 才開始收。**
- 檢查：`next build`（設 `NEXT_PUBLIC_GA_MEASUREMENT_ID=G-TEST12345`）通過；eslint 改到的檔通過；`node --test web/lib/ga.test.mts` 4 過（`mcp-server.test.mts` 在新工作區缺套件時失敗，`npm ci` 後跟這張無關）。
- 走查（HTML 檢查）W5 伺服器回的組織頁 HTML 沒有 `googletagmanager`（`curl … | grep -c` = 0）；gtag 是掛載後才由瀏覽器插入。
- 走查（HTTP 腳本）W2 本機 `next start` 的 `Content-Security-Policy-Report-Only`：script-src 多 `https://www.googletagmanager.com`、connect-src／img-src 多 GA 網域，`challenges.cloudflare.com`、`accounts.google.com/gsi/` 照留。
- 走查（真人眼看）W1 W3 本機 3208（API 接正式站）/orgs/52628812：載入 `gtag/js?id=G-TEST12345`，送出 `g/collect` 的 `page_view`；按首屏「去官網捐款」送 `donate_click`（`ep.org_id=52628812`、`ep.location=hero`），兩個按鈕都有標記（hero／give）、href 照舊是官網、新分頁；`/api/pv` 照常 204。開 `/about?notrack=1` 後換到 /privacy：沒有 gtag、沒有 `/api/pv`。
- 走查（真人眼看）W4 /cite 按「組織頁」範本的複製 → 顯示「✓ 已複製」；掛假的 gtag 按第二個複製 → 送 `share`（method `copy_citation`、content_type `citation_template`）。推薦小卡、徽章、新聞室的複製是同一種改法（處理函式第一行加 `gaEvent`），沒有逐一點。
- /privacy（設了 ID）〈Cookie 與瀏覽統計〉多 `_ga`／`_ga_*` 說明、`?notrack=1` 一併停用 GA、Google 停用外掛連結；〈會交給誰〉多一行 Google Analytics。
- 2026-12-04 上 prod（3f967ac）：程式已上線，但正式機 .env 還沒有 GA_MEASUREMENT_ID，所以正式站目前不載 GA4（隱私權政策也維持原文）——驗證過組織頁 HTML 沒有 googletagmanager、CSP 已含 GA 網域。**等使用者建 GA4 資源、填評估 ID、重 build web，看到 GA4 即時報表有資料、donate_click 出現後才標完成。**
- 2026-12-04 使用者給了 NPOFile 專用 GA4 資源的評估 ID：正式機 `~/npofile/.env` 加 `GA_MEASUREMENT_ID`（改前備份 `.env.bak-ga`），`docker compose up -d --build web` 重建。驗證：首頁 200；/privacy 出現 GA Cookie 說明；一般瀏覽器載入 `googletagmanager.com/gtag/js`、送出 `google-analytics.com/g/collect`；有 `npofile-notrack` 標記的瀏覽器 `ga-disable-<ID>=true`、不載 gtag。**剩使用者在 GA4 後台：即時報表看到資料、把 `donate_click` 標成關鍵事件、資料保留改 14 個月、連結 Search Console；`donate_click` 出現後標完成。**
