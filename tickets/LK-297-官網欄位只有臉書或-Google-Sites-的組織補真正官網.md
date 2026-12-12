---
id: LK-297
title: 官網欄位只有臉書或 Google Sites 的組織補真正官網
status: 完成        # 待開發 | 開發中 | 完成 | 作廢
roles: [捐款人]
owner: claude-cc-LK-297
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-12
updated: 2026-12-12
---

## 目的（要解決什麼問題）

官網爬蟲（`orgsite`）刻意跳過社群與第三方網址（`orgsite.SKIP_HOSTS`）。官網欄位只填了臉書的組織從來沒被爬過，即使它另有自己的網站公開財報。12/12 人生百味（72949067）就是這樣：官網欄位是臉書，實際 doyouaflavor.tw 上有 109～114 財報、2018～2025 年報，人工補完 0 → 鑽石。

## 使用角色與情境

- 捐款人：看到這些組織停在 0～銀級，以為組織沒公開財報。

## 逼問紀錄

- 問：兩類缺口要不要開票／答：使用者「兩張都開，先做臺北市那 12 筆」／因此：這張開著待開發，LK-296 先做。
- 問：Google Sites 要不要放行、臉書那批人工找官網做多少／答：使用者 12/12「1 同意、2 先 50 家」／因此：Google Sites 用路徑劃界放行；臉書那批先做近 5 年公開募款最多的 50 家，看找到比例再決定要不要繼續。

## 需求細節

12/12 prod 唯讀盤點：有填官網 2,113 家，官網欄位不能爬的 433 家（facebook.com 413、sites.google.com 13、instagram 3、其他 4）。營運中 424 家層級：0 級 147、銅 34、銀 235、金 7、鑽石 1；近 5 年有公開募款的 239 家。

12/12 查 Google Sites：
- 排除的由來：`orgsite.is_crawlable_site()` 把所有 `*.google.com` 擋掉（LK-17 最早寫爬蟲時就有，本意是 Google 表單／文件），不是針對 Google Sites。
- prod 13 家逐一實連首頁：12 家 HTTP 200、連結都在原始 HTML（不靠 JavaScript 產生），新竹浪浪絕育、選擇成長會、大漢江翠足球等頁面有財務／徵信字樣與 Drive 連結。台灣篩檢學會 21590973 官網欄位只填 `https://sites.google.com/`（Google Sites 首頁），不是它的網站，維持跳過。
- 要注意：大家共用 sites.google.com 網域，爬蟲現在用「網域相同」判斷站內連結（orgsite、mission、impact 都是），直接放行會爬進別的組織的網站。要改成用路徑劃界：`/view/<名稱>/`、`/site/<名稱>/`、`/<網域>/<名稱>/`。

初步做法（動工前再跟使用者確認）：
1. `sites.google.com` 通常是組織自己的網站，評估移出跳過名單（13 家）。
2. 臉書那批從近 5 年有公開募款的 239 家開始，用搜尋＋人工確認找出真正官網，分批補進官網欄位並鎖定；補完後夜間爬蟲自動抓財報。

- 欄位權限：不涉及。

## 條件確認

| 條件（含分母） | 符合 | 擋掉 | 狀態 | 回答日 |
|---|---|---|---|---|
| sites.google.com 不再當第三方網站跳過，官網、宗旨、成果爬蟲會去讀，只爬該組織網站路徑底下的頁面（分母：官網欄位不能爬的 433 家） | 12 家（篩檢學會只填 Google Sites 首頁，不算） | 421 家仍跳過 | 已確認 | 2026-12-12 |
| 官網欄位是臉書的組織，人工找出真正官網補進官網欄位並鎖定（分母：近 5 年有公開募款、官網欄位是臉書的 239 家，依募款金額排序） | 前 50 家（名單 data-fixes/2026-12-12-lk297-fb-top50.json） | 其餘 189 家這批不做 | 已確認 | 2026-12-12 |

## 數字口徑

不適用：不新增、不改變站上顯示的數字；「比例」只是內部決定下一批做多少的參考。

## 這次可能會弄壞什麼

- W1 官網爬蟲其他跳過的網址（臉書、名錄頁）仍然不爬
- W2 LK-121 名冊官網補官網的規則（只補「還沒有能爬的官網」）
- W3 共用 sites.google.com 網域：爬蟲不能爬進別的組織的 Google Sites

## 驗收標準

- [x] W1 orgsite 既有測試全過
- [x] W2 LK-121 相關測試全過
- [x] W3 Google Sites 只認同一個網站路徑底下的頁面（測試＋prod 試爬一家看爬到的頁面）
- [x] 補完一批後，抽 5 家看夜間爬蟲有抓到報告（改成上線後手動對 13 家跑 orgsite）

## 邊界（明確不做什麼）

- 不爬臉書內容（Meta 平台限制，見 LK-27）。

## 開發備註（/dev 填寫）

- 程式：`orgsite.is_crawlable_site()` 對 sites.google.com 有網站路徑的放行（`_gsites_root`：/view/x、/site/x、/<網域>/x、/a/<網域>/x）；新增 `same_site()`，orgsite、mission、impact、orgposts 的站內判斷改用它；`home_page()` 對 Google Sites 深層頁回網站路徑（原本回 sites.google.com/，會被當成轉到別處、整站不抓）。
- 測試：crawler 全部 846 過（17 個失敗都是本機沒裝 resvg_py 的 test_logo，與本票無關）；server `crawling.tests.test_websites`（LK-121 名冊補官網）3 則過。
- 臉書 50 家：子代理逐家搜尋＋開網站比對，只找到 1 家 high（73719850 國際技能發展協會 → https://www.skillsforu.org/，頁尾電話 02-2253-0196 與登記相同）；我抽查淨心基金會、台灣護家協會、高雄市青少年服務協會也都搜不到自己的網站。這批多是只經營臉書的小型協會，找到比例 1/50，建議其餘 189 家不再人工找。結果檔 data-fixes/2026-12-12-lk297-fb-top50-found.json。
- prod 寫入：data-fixes/2026-12-12-lk297-fb-website-fill.py，DRY=1 試跑後正式寫入，國際技能發展協會 website 換成 https://www.skillsforu.org/ 並加進 locked_fields。

走查（HTML 檢查）W1：is_crawlable_site 對 facebook、名錄頁、docs.google.com、google.com/maps、sites.google.com/ 首頁仍回 False（GoogleSitesTest）。
走查（HTML 檢查）W2：LK-121 名冊補官網測試 3 則過，`ingest` 用的同一個 is_crawlable_site，Google Sites 那 12 家之後算「已有能爬的官網」、名冊不會蓋掉。
走查（HTTP 腳本）W3：prod backend 用新版 orgsite 唯讀試爬新竹浪浪絕育、選擇成長會、大漢江翠足球、台南身障學生教育協會 4 家，走過的頁面全在各自網站路徑底下（view/hcatnr、view/2019cac-donation、wglaw.com.tw/dahan-sports-for-life、site/tnspeas），只多讀了 sites.google.com/robots.txt；找到浪浪絕育 113 勸募成果報告、台南身障 110、111 圓夢計畫成果。

走查（HTTP 腳本）上線後重抓：12/13 00:11 prod 換到 8545770，手動 `crawl orgsite --ubn` 對 Google Sites 12 家＋國際技能發展協會跑一次：抓到 6、上架 6、失敗 0。新上架：板橋高中教育基金會 39599390 111～114 年度工作報告 4 份（原本 0 份）、新竹浪浪絕育 113 勸募成果報告、台南身障學生教育協會 111 圓夢計畫成果。國際技能發展協會 0 份是對的：skillsforu.org〈資訊公開與財務責信〉頁的章程、決算表、工作報告全寫「待補」，還沒放檔案。其餘 9 家 Google Sites 上沒有近 5 年報告連結。
