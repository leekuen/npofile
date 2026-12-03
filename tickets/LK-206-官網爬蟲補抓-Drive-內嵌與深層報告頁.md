---
id: LK-206
title: 官網爬蟲補抓 Drive 內嵌與深層報告頁
status: 開發中        # 待開發 | 開發中 | 完成 | 作廢
roles: [爬蟲]
owner: claude-lk206
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-04
updated: 2026-12-04
---

<!-- roles 誰使用：填這個產品的角色，例 顧客 / 店員 / 管理員（清單見 docs/SPEC.md〈產品概述〉；可多個，未填 ticket-lint 會擋）；owner 動工時填；depends 填要用到哪幾張票的程式才做得出來／測得了（例：[AMY-03]，不是「主題相關」；做法見 tickets/README.md〈相依的票〉）；spec 換成這個功能在 SPEC 的章節錨點（SPEC 本身等合流 stage 那一次才寫，開票時不動它） -->

## 目的（要解決什麼問題）

官網爬蟲（`crawl orgsite`）對開放文化基金會（38552170）與報導者（42334269）都回報 0 份，但兩家每年都公開報告；2026-12-04 人工補進正式站後兩家都從第 2／3 級升到第 4 級。爬蟲有系統性漏抓，要補上這兩種型態，其他組織也一併受惠。

## 使用角色與情境

- 爬蟲：每晚 `crawl orgsite` 走組織官網找報告；捐款人在組織頁「財務與年報」看到結果、揭露等級跟著算。

## 逼問紀錄

- 不適用：需求由上游 session 依實際漏抓案例交辦（兩家網頁已實查），規則照既有爬蟲慣例延伸，不涉及使用者取捨。

## 需求細節

- 漏抓原因一（報導者）：首頁頁尾其實有「影響力報告」連到 `/a/impact-and-annual-report`，但導覽判斷會比對整個網址，網域 `twreporter` 本身含 `report`，首頁每個同站連結（文章、分類）都被當成導覽頁，20 頁額度在走到它之前就用完。
  - 改：導覽判斷只看網址路徑，不看網域；連結字明講是報告／財務／資訊公開的導覽頁排在前面先讀。
- 漏抓原因二（開放文化基金會）：報告放在部落格 `blog.ocf.tw`（Blogger，同組織的另一個子網域），文章內只有 `<iframe src="https://drive.google.com/file/d/<id>/preview">`、沒有 `<a>`；而且這個 Blogger 版型（Dynamic Views）的文章內文是瀏覽器端從 feed 載入，靜態 HTML 根本沒有內文；舊文章也沒有分類標籤，從首頁走不到。
  - 改：同組織的部落格子網域（`blog.` 開頭）也走（robots.txt 各網域分開看）；網頁是 Blogger 時，讀它公開的文章 feed（`/feeds/posts/default?alt=json&q=…`，robots 允許；`/search` 不允許、不碰）搜「財務報表」「工作報告」「年報」，每篇文章當一頁解析。
  - 改：`<iframe>` 嵌入的 Google 雲端檔案也收，年度與種類看 iframe 的標題、外層文字、文章標題。標題寫「工作報告及財務報表、接受補助清冊」這種多項合訂的，拆開來看，有財報就記財務報告；合訂本照 LK-122 勾「也是年報／工作報告」。
- 去重：雲端檔案網址統一成 `https://drive.google.com/file/d/<id>/view`（拿掉 `?usp=sharing`、`/preview`）；寫入時同一組織已有同一個雲端檔案（網址寫法不同）就更新那一筆，不另建（人工補的與舊爬到的都對得上）。
- 欄位權限：不涉及（沒有新欄位、沒有開給新角色）。
- 不繞過擋機器人的網站（家扶、癌症希望、上下游照舊讀不到就停）。

## 條件確認

不適用：沒有新增會讓既有資料出現／消失的篩選條件；新收的文件照既有分類規則上架，重複的同一份雲端檔案合併成一筆（同一份檔案本來就該只有一筆）。

## 這次可能會弄壞什麼

- W1 其他組織的官網爬取結果：導覽頁順序改了（報告類連結先讀），原本在 20 頁額度內找到的報告要照樣找得到（既有爬蟲測試全綠）。
- W2 已存在正式站、網址帶 `?usp=` 的雲端報告：重爬後要合併成同一筆，不能多一筆。

## 驗收標準

- [x] W1 既有 `make test-crawler`、`make test-server` 全綠
- [x] W2 寫入測試：已有 `.../view?usp=sharing` 或人工補的 `.../view`，再寫入同一檔案的另一種網址 → 仍只有一筆
- [x] 用報導者實際網頁（fixture）走 discover：找到 2022–2025 影響力報告，網址與正式站人工補的相同
- [x] 用開放文化基金會實際網頁與 Blogger feed（fixture）走 discover：找到 112–114 年度「工作報告及財務報表」，記成財務報告、也是工作報告，網址與正式站人工補的相同

## 邊界（明確不做什麼）

- 不做一般性的 JS 渲染（無頭瀏覽器）；Blogger 只走它公開的 feed。
- 不處理 Blogger 以外的部落格平台搜尋；不擴大到所有子網域（只走 `blog.` 開頭的）。
- 報導者 robots.txt 允許所有爬蟲，但註解寫「未經書面許可禁止以自動化方式探勘內容」——是否繼續爬該站由使用者決定（見開發備註）。

## 開發備註（/dev 填寫）

- 爬蟲 `crawler/npofile_crawler/orgsite.py`：
  - 導覽判斷：網址只看路徑＋查詢字串（不看網域）；連結字符合 `STRONG_NAV_RE`（財務、年報、徵信、資訊公開、影響力報告…）的導覽頁排在前面。
  - `blog.` 開頭、同組織的子網域：把部落格首頁加進導覽；robots.txt 改成每個網域各讀各的（`_RobotsByHost`）。
  - Blogger（meta generator=blogger 或 blogger-template）：每個部落格一次，用 `/feeds/posts/default?alt=json&max-results=25&q=` 搜「財務報表」「工作報告」「年報」（3 個請求），每篇文章包成一頁丟給 `parse_links`。不碰 robots 擋的 `/search`。
  - `<iframe>` 的雲端檔案：年度與種類看 iframe title → 往外 4 層文字（200 字內）→ 頁面標題（og:title／title／h1）；種類用 `classify_parts`（拆「、，；及暨&」各段看，有財報就是財報）。標題優先用頁面標題。
  - 雲端網址統一成 `https://drive.google.com/file/d/<id>/view`（`canonical_url`），只套在報告，不動捐贈清冊；`fetch` 的 seen_docs 也先統一再比。
- 寫入 `server/crawling/ingest.py::_apply_document`：網址沒完全相同時，雲端檔案用 id 找同組織既有那筆、網頁報告用「差一個結尾斜線」找；找到就更新那筆（網址改成這次的寫法），不另建。正式站 OCF 人工補的成果報告網頁是 `/p/2024/`、爬到的是 `/p/2024`，這條就是為它加的。
- 驗證：fixture `crawler/tests/fixtures/orgsite_real/`（2026-12-04 存的 ocf.tw、blog.ocf.tw 首頁與 3 個 feed、報導者首頁與影響力報告頁，去掉 script／style）。`RealSiteTests` 在修之前紅（報導者 20 頁額度被文章塞滿）、修之後綠。
- 實網實跑（2026-12-04，PoliteClient，since_roc=110）：OCF 找到 110–114 年度 5 份財報（雲端，id 與正式站人工補的相同）＋ ocf.tw/p/<年> 成果報告；報導者找到 2021–2025 影響力報告（網址與正式站相同）＋ /a/credit-donate 的 113 年勸募成果報告書與明細（新增，記成工作報告）。
- 「111／110 年度公開工作計畫及財務報表」：整句含「工作計畫」原本會被排除，拆段後記成財務報告（不算合訂本）；正式站已人工補 111，重爬會對上同一筆。
- 報導者 robots.txt：`User-agent: *` `Allow: /`，但檔頭註解聲明「未經書面許可，禁止以自動化方式探勘內容」（列舉 TDM、AI 訓練、提供封存資料集、商業用途）。本專案只記報告連結與標題，爬蟲照 robots.txt 走；要不要把報導者排除，請使用者決定。
走查（HTTP 腳本）W1 其他組織的官網爬取：畫面沒改，改的是爬蟲；以 PoliteClient 對 ocf.tw、twreporter.org 實網跑 discover，加上既有爬蟲測試 642 條、server 931 條全綠
走查（HTTP 腳本）W2 正式站已有的文件：讀正式站 /api/orgs/38552170、42334269 的文件網址，與實網 discover 的結果逐一比對（雲端 id 相同；OCF 成果報告網頁差結尾斜線），寫入合併由 DriveSameFileTests 驗證
