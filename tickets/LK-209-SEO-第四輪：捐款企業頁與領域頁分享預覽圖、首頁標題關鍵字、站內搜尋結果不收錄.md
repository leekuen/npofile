---
id: LK-209
title: SEO 第四輪：捐款企業頁與領域頁分享預覽圖、首頁標題關鍵字、站內搜尋結果不收錄
status: 開發中
roles: [公眾/捐款人]
owner: claude-cc-LK-209
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-04
updated: 2026-12-04
---

## 目的（要解決什麼問題）

使用者 2026-12-04：「SEO 和 GA4 還有可以優化的部分，請開票處理」。LK-79、LK-148 已做完 sitemap（11,270 個網址）、canonical、結構化資料、llms.txt、IndexNow。2026-12-04 實測正式站還剩這些缺口：

1. **分享預覽圖**：組織頁有專屬 `share.png`（LK-95），但 4,287 個捐款企業頁與 103 個領域頁的 `og:image` 都是全站共用圖——貼到 FB／LINE 看不出是哪家企業、哪個領域，點擊率低。
2. **首頁標題**：`<title>` 只有「非營利檔案 NPOFile」，沒有任何搜尋字（「台灣」「非營利組織」「捐款」「裁罰」），首頁是品牌字以外最可能排名的頁面。
3. **站內搜尋結果頁**：`/?q=兒童`、`/donors?q=…` 這種每個搜尋字一個網址、回 200、可被收錄，只靠 canonical 指回首頁。Google 建議站內搜尋結果頁用 `noindex, follow`，避免爬蟲把抓取額度花在無限多的搜尋網址上（9.6 萬組織頁本身就要額度）。

## 使用角色與情境

- 公眾／捐款人：在 LINE 群組、FB 分享某家企業的捐款紀錄或某個領域的組織清單，預覽卡片直接看到企業名、捐款金額或領域、組織數。
- 搜尋引擎：首頁標題對上「台灣非營利組織 查詢」「捐款前查詢」這類字；不再收錄站內搜尋結果頁。

## 逼問紀錄

- 問（agent 代決，使用者偏好「自己判斷、不要問」；使用者已去睡、交代直接開發上線）：分享圖要做哪些頁？／答：捐款企業頁（4,287 頁）與領域頁（大類、小類、服務對象，含縣市子頁）／因此：排行頁（5 頁）、資料說明這些固定頁數量少、內容不隨資料變，維持全站共用圖。
- 問（agent 代決）：捐款企業分享圖寫什麼？／答：跟頁面 meta description 同口徑：企業名、類型（企業／團體）、近 5 年公開捐款總額、捐給幾個組織；底部「資料整理自政府公開資訊」（LK-158 的中性說明）／因此：不排名、不評價，跟頁面已公開的數字一樣。
- 問（agent 代決）：搜尋結果頁 noindex 要不要連帶篩選、分頁？／答：只擋帶搜尋字 `q` 的網址（首頁查資料庫模式、捐款企業列表）／因此：領域、縣市篩選與分頁有獨立的領域頁承接，照 canonical 指回，不加 noindex。Google 建議 noindex 的頁不要同時有 canonical 指向別頁，所以帶 `q` 的那幾頁改成只有 `noindex, follow`、不放 canonical。
- 問（agent 代決）：首頁標題寫多長？／答：「非營利檔案 NPOFile｜查台灣非營利組織募款、捐款與裁罰紀錄」（約 30 字，Google 搜尋結果全中文約顯示 30 字內）／因此：品牌在前、搜尋字在後；分享卡片的 og:title 同一句。
- 第 5 件（誰看得到誰能改）：分享圖只用頁面上本來就公開的欄位（企業名、類型、近 5 年公開捐款、受贈組織數；領域名、組織數、近 5 年募款）。

## 需求細節

- 捐款企業分享圖 `/donors/<id>/share.png`（1200×630，風格同組織 share.png：玻璃青底、品牌字標、思源黑體子集字型）：企業名（長名字縮字級，同 `nameFontSize`）、「企業」或「團體」、「近 5 年公開捐款 N 元」、「捐給 M 個組織」、網址、底部來源說明。資料讀不到、企業不公開（隱藏或不在 `/donors` 範圍）→ 回全站共用圖，不出破圖。快取標頭同組織 share.png（public 1 小時、stale-while-revalidate 1 天）。
- 捐款企業頁 metadata：`openGraph.images`、`twitter.images` 指向 `/donors/<id>/share.png`（只有有捐款紀錄、公開的企業；其他維持共用圖）。
- 領域分享圖 `/categories/<code>/share.png`：領域名（例「社會福利」，小類寫「社會福利 › 經濟扶助」、服務對象寫「服務對象：兒童少年」）、「N 個」非營利組織、「近 5 年公開募款（民國 N 年起）」（0 元不放）、網址、底部來源說明。查無領域、沒有組織 → 共用圖。
- 縣市子頁 `/categories/<code>/<city>`（LK-165 主題頁）**維持全站共用圖**：開發時改判——領域圖上的組織數、募款是全國的，放在「某縣市×領域」頁的分享卡上會讓人以為是那個縣市的數字。
- 首頁 `<title>`＝`非營利檔案 NPOFile｜查台灣非營利組織募款、捐款與裁罰紀錄`（用 `title.absolute`，不套「｜非營利檔案 NPOFile」模板）；og:title、twitter:title 同句。
- 站內搜尋結果不收錄：首頁網址帶非空的 `q` → `robots: noindex, follow`、不放 canonical；捐款企業列表 `/donors?q=…` 同樣。沒帶 `q`（含只有篩選、分頁）照舊 canonical。sitemap 不變（本來就沒列搜尋網址）。
- 欄位權限：不涉及（分享圖只用頁面上已公開的欄位；隱藏的捐款企業不產圖）。

## 條件確認

不適用：這張不讓任何資料在頁面上出現或消失。分享圖只把頁面已公開的數字畫成圖；`noindex` 只影響搜尋引擎收不收錄「帶搜尋字的網址」，頁面內容照常顯示、沒有筆數上的增減。

## 這次可能會弄壞什麼

- W1 組織頁分享圖 `/orgs/<統編>/share.png`（LK-95）與組織頁 og:image 照舊
- W2 首頁引導模式、查資料庫模式（不帶 q 的篩選、分頁）照常顯示，canonical 照舊指回 `/`
- W3 捐款企業列表 `/donors`（不帶 q）canonical 與結構化資料照舊
- W4 捐款企業頁、領域頁原本的 JSON-LD、canonical、description 照舊
- W5 sitemap.xml 網址數不變

## 驗收標準

- [x] `/donors/<id>/share.png` 回 200、image/png、1200×630；企業名、金額、組織數與頁面一致；隱藏或不存在的 id 回共用圖
- [x] 捐款企業頁 og:image 指向自己的 share.png
- [x] `/categories/<code>/share.png` 回 200、1200×630；領域頁 og:image 指向它（縣市子頁照舊用共用圖）
- [x] 首頁 `<title>` 是新標題、og:title 同句
- [x] `/?q=兒童`、`/donors?q=台積電` 有 `noindex, follow`、沒有 canonical
- [x] W1 組織頁 og:image 照舊是 `/orgs/<統編>/share.png`
- [x] W2 `/?field=welfare`、`/?mode=db&page=2` 沒有 noindex，canonical 指回 `/`
- [x] W3 `/donors` canonical 照舊
- [x] W4 捐款企業頁、領域頁 JSON-LD 數量與 canonical 照舊
- [x] W5 sitemap 網址數與改前相同

## 邊界（明確不做什麼）

- 不改畫面版面、不改文字內容（只改 `<head>` 與新增圖片網址）。
- 不做排行頁、資料說明等固定頁的專屬分享圖；不改組織頁分享圖。
- 不對沒資料的組織頁加 noindex（LK-79 已決定照樣可收錄）。
- 不改 robots.txt 與 sitemap 規則。

## 開發備註（/dev 填寫）

- 縮小走查（畫面不變，只改 `<head>` 與新增兩種分享圖）。
- `web/lib/share-card.tsx`：兩種新圖共用的版型（照組織分享圖 LK-95 的配色、字標、字型子集）、`shareImageResponse()`（有圖 1 小時快取；退回共用圖 5 分鐘）。組織分享圖 `orgs/[ubn]/share.png` 不動。
- `web/app/donors/[id]/share.png/route.tsx`：只有 `donation_count > 0` 才產圖（只有政策性捐助、查無、不公開 → 共用圖）；合併掉的舊編號照 LK-144 轉址（`unstable_rethrow`）。
- `web/app/categories/[code]/share.png/route.tsx`：`org_count > 0` 才產圖。
- 捐款企業頁、領域頁 `generateMetadata` 的 og／twitter 圖改指自己的 share.png（條件同上）。
- 首頁：`HOME_TITLE`（`web/lib/site.ts`）用 `title.absolute`；`generateMetadata` 讀 `q`：`searchResultRobots()`（`web/lib/page-seo.ts`，有測試）非空就 `noindex, follow`、不放 canonical。`/donors` 同樣。
- 檢查：`next build`（API 接正式站）通過；eslint 改到的檔通過；`node --test web/lib/page-seo.test.mts` 8 過。
- 走查（HTTP 腳本）W1 本機 3209 /orgs/52628812 og:image 照舊 `/orgs/52628812/share.png`、canonical 照舊。
- 走查（HTTP 腳本）W2 `/?field=welfare`、`/?mode=db&page=2` 沒有 robots、canonical 指回首頁；`/?q=兒童` 是 `noindex, follow` 且沒有 canonical；首頁 title／og:title 是新標題。
- 走查（HTTP 腳本）W3 `/donors`、`/donors?page=2` canonical `/donors`；`/donors?q=台積電` `noindex, follow`、無 canonical。
- 走查（HTTP 腳本）W4 JSON-LD 區塊數本機與正式站相同：/donors/1 5＝5、/categories/welfare.economic 5＝5、/categories/target.children 5＝5、/donors 3＝3、/ 3＝3；/donors/1、/categories/welfare(.economic) 的 canonical 照舊。
- 走查（HTTP 腳本）W5 本機 sitemap.xml 11,270 個網址＝正式站 11,270。
- 走查（真人眼看）分享圖 /donors/1（華南產物：1,608 萬元、28 個組織，對上頁面 description 的 16,076,613 元、28 個組織）、/categories/welfare.economic（社會福利 › 經濟扶助：73 個、17 億元，對上 description 共 73 個組織）、/categories/target.children（服務對象：兒童少年 1,683 個、53 億元）：都是 1200×630、字沒有缺字方框、名稱沒被裁切；/donors/99999999、/categories/nope 回共用圖（44,806B、max-age=300）。
- 正式站驗收（2026-12-04，prod 3f967ac，只 cherry-pick LK-208／LK-209）：首頁新標題；`/?q=兒童`、`/donors?q=台` 是 `noindex, follow`、無 canonical；`/?field=welfare` canonical 照舊；/donors/1、/categories/welfare og:image 指向自己的 share.png（200、image/png）；/donors/99999999/share.png 回共用圖；組織頁 og:image 照舊；sitemap 11,270 不變。
- 合流時發現 LK-208 的 web/Dockerfile ENV 換行少反斜線，stage CI 第一輪 docker build 失敗，已修（87b568a）後 CI 綠燈才上 prod。
