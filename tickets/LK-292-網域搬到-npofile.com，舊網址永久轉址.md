---
id: LK-292
title: 網域搬到 npofile.com，舊網址永久轉址
status: 完成        # 待開發 | 開發中 | 完成 | 作廢
roles: [所有訪客, 管理員]
owner: claude-cc-LK-292
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-11
updated: 2026-12-11
---

## 目的（要解決什麼問題）

使用者買了 npofile.com，網站要從 `npofile.leekuen.com` 搬過去，而且以前散出去的舊連結（組織頁、徽章圖、QR code、API、AI 工具連線端點 `/mcp`）都不能失效。

## 使用角色與情境

- 所有訪客：從 IG、新聞、別人網站的徽章、印出來的 QR code 點進來，用的是舊網址。
- 開發者與 AI 工具：程式裡寫死舊網址打 API、`/mcp`。
- 管理員：用後台。

## 逼問紀錄

- 問：舊連結要不要保住／答：使用者 2026-12-11「我曾經有的那些連結也希望不要失效」／因此：舊網址整站 308 轉到新網址，路徑與參數原樣保留。
- 問：搬家時要不要順便填 AdSense 發布商 ID／答：使用者 2026-12-11 選「一起填」／因此：`.env` 同一次加 `ADSENSE_CLIENT`，搬完直接用 npofile.com 送審。
- 問：用瀏覽器幫忙處理後台設定／答：使用者 2026-12-11「你用瀏覽器幫我處理好嗎」／因此：Cloudflare、Google 後台由 agent 操作。

## 需求細節

- 新網址 `npofile.com` 成為正式網址：canonical、sitemap、og:url、結構化資料、引用範本、嵌入程式碼都用它。
- 舊網址 `npofile.leekuen.com` 的所有網址，由 Cloudflare 轉址規則 308 轉到 `https://npofile.com` 同路徑＋同參數。用 308 不用 301：`/mcp` 與 API 的 POST 轉址後還是 POST。
- `www.npofile.com` 同樣 308 轉到 `npofile.com`。
- 過渡期後端同時收新舊兩個網域（新增選填 `OLD_DOMAIN`），避免切換空窗期舊網址回 400。
- 寫死舊網址的文字（隱私權頁、條款、開放 API 說明、爬蟲自我介紹、部署說明、.env 範本）改成 npofile.com。
- 欄位權限：不涉及。
- 外部設定（agent 已用瀏覽器完成，不在程式內）：
  - Cloudflare 通道 `npofile` 加 `npofile.com`、`www.npofile.com` → `http://nginx:80`（2026-12-11）。
  - Cloudflare Access「NPOFile 後台」保護 `npofile.com/admin` 與 `npofile.leekuen.com/admin`，只放管理員信箱，一次性 PIN（2026-12-11，順帶補上 LK-150 一直沒設的那道門）。
  - Google OAuth 用戶端 `npofile-web` 加 JavaScript 來源 `https://npofile.com` 與重新導向 URI `https://npofile.com/api/auth/google/redirect`（舊的保留）。

## 條件確認

不適用：只換網址，不讓任何資料出現、消失或被改。

## 這次可能會弄壞什麼

- W1 Google 登入留言（新網址的 OAuth 來源）
- W2 後台登入（新加的 Cloudflare Access ＋ Django 主機白名單）
- W3 徽章／嵌入程式碼產生的網址（level-guide）
- W4 `/mcp` 與開放 API（舊網址 POST 轉址）
- W5 流量來源統計：站內來源判斷（tracking.own_hosts）
- W6 隱私權頁（填了 AdSense 發布商 ID 後換成有廣告 Cookie 的版本）

## 驗收標準

- [x] W1 在 npofile.com 用 Google 帳號登入並留言一次（電腦與手機）
- [x] W2 npofile.com/admin/ 先出現 Cloudflare 驗證頁，通過後能登入 Django 後台
- [x] W3 層級說明頁的嵌入程式碼是 `https://npofile.com/...`
- [x] W4 `curl -X POST https://npofile.leekuen.com/mcp` 回 308、Location 是 `https://npofile.com/mcp`
- [x] W5 從舊網址轉過來的瀏覽不被算成外站來源
- [x] W6 隱私權頁出現廣告 Cookie 說明、網址寫 npofile.com
- [x] 舊網址抽樣（首頁、組織頁帶參數、徽章圖、sitemap、ads.txt）都 308 到新網址對應頁並最終 200
- [x] 新網址的 canonical、sitemap 全是 npofile.com；`/ads.txt` 是 `google.com, pub-3885367356415963, DIRECT, f08c47fec0942fa0`

## 邊界（明確不做什麼）

- 不改舊 migration（`press/0002` 草稿內文）與資料庫裡已存的文字。
- Search Console 網址變更、GA4 串流網址、Bing、AdSense 送審是後台操作，記在開發備註，不算程式驗收。
- IG 簡介、Reels 封面上的網址由使用者自己改。

## 開發備註（/dev 填寫）

- 2026-12-11 計畫：先讓新網址能開（通道、Access、OAuth）→ 程式上線（DOMAIN 換新、OLD_DOMAIN 過渡）→ 最後才開舊網址轉址，全程不斷線。
- 2026-12-11 f7e0df69：settings 的 OLD_DOMAIN 手動驗過（有設時新舊都收、舊網域來源算站內；沒設時與原本相同）；前台 174 測試、tsc、lint、build 通過。
- 外部設定已驗：`npofile.leekuen.com/admin/login/` 與 `npofile.com/admin/` 都 302 到 `*.cloudflareaccess.com`；新網址首頁 200。

- 2026-12-11 正式機：自動更新部署 ce1195b 後，`.env` 改 `DOMAIN=npofile.com`、`OLD_DOMAIN=npofile.leekuen.com`、`ADSENSE_CLIENT`（備份 `.env.bak-LK292`）並重建；新網址首頁、sitemap、ads.txt 200，canonical 與 sitemap 都是 npofile.com，新舊網址的 `/api/v1/orgs` 都 200。
- 2026-12-11 Cloudflare 轉址規則：leekuen.com「LK-292 舊網址永久轉到 npofile.com」（`https://npofile.leekuen.com/*` → `https://npofile.com/${1}`，308，保留查詢字串）；npofile.com「LK-292 www 轉回 npofile.com」（同寫法，308）。
- 2026-12-11 外部服務：Search Console 對 npofile.leekuen.com 送出網址變更（Google 檢查首頁與抽樣頁轉址都通過），npofile.com 提交 sitemap；AdSense 新增 npofile.com，ads.txt 驗證通過並已要求審查。GA4 串流網址只是顯示用、不影響收數，未改。
- 走查（HTTP 腳本）W4 `/mcp` 與開放 API：`curl -X POST` 舊網址 `/mcp` 回 308、Location `https://npofile.com/mcp`；舊 `/api/v1/orgs?q=…&page=2` 308 到新網址同參數
- 走查（HTTP 腳本）W2 後台：`npofile.com/admin/` 302 到 `summer-smoke-21e7.cloudflareaccess.com`，舊網址 `/admin/` 308 到新網址再被 Access 擋；案主實機通過 Access 信箱驗證碼後登入 Django 後台成功（2026-12-11）
- 走查（HTML 檢查）W3 組織工具包頁 `/orgs/88394232/kit`：徽章與嵌入程式碼全是 `https://npofile.com/...`，沒有舊網址
- 走查（HTML 檢查）W6 隱私權頁：有「Google AdSense 廣告 Cookie」說明，站名網址是 npofile.com
- 走查（HTTP 腳本）W5 流量來源：轉址生效後舊網址的請求不會到 Django，瀏覽器帶的來源是原本的外部網站；舊網域算站內已在 settings 手動驗過
- 舊網址抽樣：首頁、`/orgs/88394232?tab=donations`、sitemap、ads.txt 都 308 到新網址對應路徑與參數，跟著轉最終 200；`http://` 舊網址先 301 到 https 再 308。

- 走查（真人眼看）W1 組織頁 `/orgs/88394232` 留言區：npofile.com 上的 Google 登入按鈕正常顯示並認得帳號，案主在新網址登入並送出一則留言，出現在「審核中」，可看到登出鈕；測試留言已由案主刪除（2026-12-11）
