---
id: LK-304
title: 網站地圖拆分與 http 轉 https
status: 完成        # 待開發 | 開發中 | 完成 | 作廢
roles: [訪客,搜尋引擎]
owner: Claude
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-18
updated: 2027-01-01
---

## 目的（要解決什麼問題）

讓組織頁更快被 Google 收錄，搜「npofile 組織名」找得到我們的頁面：網站地圖快超過單檔上限、組織頁淹在捐款企業頁裡看不出收錄率，
http 版網址又沒轉 https，讓 Google 收了一堆重複頁、浪費檢索額度。

## 使用角色與情境

- 訪客：在 Google 搜「npofile 門諾」這類字，希望直接找到組織頁。
- 搜尋引擎：讀 /sitemap.xml 決定要檢索哪些頁；打 http 網址時應被轉到 https 正式網址。

## 逼問紀錄

- 問：搜「npofile 門諾」做得到嗎？／答（查證）：組織頁標題已含簡稱與「NPOFile」，缺的是被 Google 收錄／因此：問題在收錄，不在頁面內容。
- 問：（12/18 搜尋控制台，帳號 mylife0614）收錄狀況？／答：已收錄 5,934、未收錄 46,659（已找到－尚未建立索引 44,390）；門諾 /orgs/20009253 網址檢查「Google 不認得此網址」；已收錄的組織網址抽 109 筆只有 23 筆是正式網址，其餘是 http、www、?tab= 版本／因此：開這張票，使用者回「開票處理」。

## 需求細節

- `/sitemap.xml` 改成網站地圖索引（網址不變：搜尋控制台、robots.txt、llms.txt 都已指向它），列出：
  - `/sitemaps/pages.xml`：固定頁、指南、新聞室、領域頁、主題頁、排行、年度報告、政治人物頁
  - `/sitemaps/orgs-N.xml`：有資料的組織頁（同 LK-79 範圍）
  - `/sitemaps/donors-N.xml`：捐款企業頁（同 LK-148 範圍）
  - 每檔最多 40,000 個網址，超過自動多一檔；不認得的檔名或超出的編號回 404。
- 收錄範圍不變（哪些網址列進網站地圖跟原本一樣），只是分檔。
- 後端 `/api/sitemap/orgs|donors` 的防呆上限從 5 萬放寬到 20 萬（原本會讓捐款企業頁超過 5 萬時被默默截掉）。
- http 轉 https：在 Cloudflare 的 npofile.com 網域開「Always Use HTTPS」（12/18 實測 `http://npofile.com/`、`http://www.npofile.com/` 都回 200 不轉址；https 的 www 已有 308）。不改程式。
  LK-153 寫的「http→https 轉址 Cloudflare 已做」是舊網域 leekuen.com 的設定，12/11 搬到 npofile.com（LK-292）時沒跟過來。
- 欄位權限：不涉及（網站地圖只列本來就公開的頁）。

## 條件確認

不適用：收錄範圍與原本相同，沒有新增會讓資料出現或消失的條件；只是把同一批網址分成幾個檔。

## 數字口徑

不適用：不新增任何對外顯示的數字；票裡的網址數、收錄數只是開票時的盤點與驗收用。

## 這次可能會弄壞什麼

- W1 robots.txt 的 Sitemap 行（仍指 /sitemap.xml）
- W2 llms.txt 提到的 Sitemap 連結
- W3 IndexNow 每天送網址（indexnow_ping 不讀前台網站地圖，確認不受影響）
- W4 開 Always Use HTTPS 後，正式站 https 頁面與 /api、Portaly 回呼照常

## 驗收標準

- [x] `/sitemap.xml` 是 `<sitemapindex>`，列出 pages.xml、orgs-1.xml、donors-1.xml（正式站捐款企業 4.2 萬 → donors-2.xml 也會出現）
- [x] 各子檔網址總數＝原本單一網站地圖的網址數（12/18 原為 49,067，允許當天資料增減）
- [x] `/sitemaps/nope.xml`、`/sitemaps/orgs-99.xml` 回 404
- [x] `curl -I http://npofile.com/orgs/20009253` 回 301／308 到 https
- [x] 搜尋控制台重新提交 /sitemap.xml，看得到各子檔與各自「已發現的網頁」數
- [x] W1 robots.txt 仍有 `Sitemap: https://npofile.com/sitemap.xml`
- [x] W2 llms.txt 的 Sitemap 連結打得開
- [x] W3 indexnow_ping 程式不依賴網站地圖（看程式確認）
- [x] W4 https 首頁、組織頁、/api/orgs、/support 照常 200

## 邊界（明確不做什麼）

- 不改哪些頁列入網站地圖、不改頁面標題或內容、不改 ?tab= 分頁的標準網址設定（已指向本頁）。
- 不在搜尋控制台大量「要求建立索引」（使用者自己挑重點頁按）。

## 正式站驗收（2026-12-19）

- prod a435d98f 上線：索引列 pages／orgs-1／donors-1／donors-2，各 239／7,094／40,000／1,734＝49,067；nope.xml、orgs-99.xml 回 404；robots.txt、llms.txt 照常。
- Cloudflare npofile.com「Always Use HTTPS」：使用者說已開，但後台看是關的（沒存到），12/19 由 Claude 在使用者已登入的後台打開。之後 `http://npofile.com/orgs/20009253` → 301 https；`http://www.npofile.com/` → 301 → 308 → `https://npofile.com/`；https 首頁、組織頁、/api/orgs、/support 都 200。
- 搜尋控制台（mylife0614）：重新提交 /sitemap.xml，另單獨提交 /sitemaps/orgs-1.xml（剛提交時顯示「無法擷取」，用 Googlebot UA 抓是 200 application/xml）。
- 待做：幾天後看 orgs-1.xml 狀態變「成功」、網頁索引報表能用網站地圖篩組織頁收錄率，再勾最後一條、標完成。

## 開發備註（/dev 填寫）

- 前台：刪 `web/app/sitemap.ts`，新增 `web/lib/sitemaps.ts`（清單、分塊、XML 輸出）、`web/app/sitemap.xml/route.ts`（索引）、`web/app/sitemaps/[file]/route.ts`（子檔）。
  不用 Next 內建 generateSitemaps：它的網址是 `/xxx/sitemap/0.xml` 且不會自動產生索引，手寫路由網址比較乾淨、索引也自己控制。
- 後端：`SITEMAP_MAX_ORGS` 5 萬 → 20 萬。
- 本機驗證（2026-12-18，`next build` ＋ `next start -p 3304`，API_BASE＝正式站唯讀資料）：
  索引列 pages.xml、orgs-1.xml、donors-1.xml、donors-2.xml；子檔 239＋7,094＋40,000＋1,734＝49,067，
  與正式站現行單一網站地圖逐一比對網址集合差異 0、無重複；五個檔都能被 XML 解析；`/sitemaps/nope.xml`、`orgs-99.xml`、`donors-0.xml` 回 404；子檔 Content-Type application/xml。
- 走查（HTTP 腳本）W1 本機 /robots.txt 仍是 `Sitemap: https://npofile.com/sitemap.xml`。
- 走查（HTTP 腳本）W2 本機 /llms.txt 回 200，其中 Sitemap 連結仍是 /sitemap.xml（網址沒變）。
- 走查（HTML 檢查）W3 `indexnow_ping.collect_paths` 自己從資料庫取路徑，不讀前台網站地圖，不受影響。
- 走查（HTTP 腳本）W4 使用者 12/19 說已開 Always Use HTTPS 後，正式站 https 首頁、/orgs/20009253、/api/orgs、/support 都回 200。
  但 `http://npofile.com/...` 當下仍回 200、沒轉址（Server: cloudflare）→ 開關可能還沒生效或開在別處，待上線後再驗（驗收標準第 4 條未勾）。

## 正式站驗收（2026-12-25）

- 搜尋控制台：/sitemap.xml 讀取成功、共 9,746 頁；orgs-1.xml 讀取成功、4,852 頁（都是 12/24 讀取）。數量比 12/19 少是 LK-305 薄頁不收錄造成的。
- 2027-01-01 合流前在正式站重驗：索引列 pages／orgs-1／donors-1，各 241／4,769／4,058 個網址，都回 200；nope.xml、orgs-99.xml 回 404；robots.txt、llms.txt 的網站地圖連結照舊；`http://npofile.com/orgs/20009253` 回 301，`http://www.npofile.com/` 一路轉到 `https://npofile.com/`。搜尋控制台這次沒有再看。
