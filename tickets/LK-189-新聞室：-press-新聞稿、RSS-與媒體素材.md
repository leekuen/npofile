---
id: LK-189
title: 新聞室：/press 新聞稿、RSS 與媒體素材
status: 完成
roles: [記者與研究者, 管理員]
owner: claude-cc-LK-189
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-02
updated: 2026-12-02
---

## 目的（要解決什麼問題）

使用者想自己寫類似新聞稿的文稿，讓記者、聚合站、搜尋引擎與 AI 搜尋自動抓得到、方便轉述上稿。現在站上沒有「網站自己發的消息」可以給人引用的地方；/cite 只講怎麼引用資料。新聞室讓管理員在後台寫稿、按發布，前台就有正式的新聞稿頁、RSS 與結構化資料（NewsArticle），之後付費發稿或自己寄給記者，都可以附這個連結。

## 使用角色與情境

- 管理員（使用者本人）：在後台「新聞稿」寫標題、摘要、內文，先存草稿，看過再按發布；也可以撤下。媒體素材區的簡介與聯絡方式也在後台改。
- 記者、研究者：到 `/press` 看新聞稿列表與單篇、下載 Logo、複製標準簡介、找聯絡方式；或用 RSS 訂閱。
- 搜尋引擎、AI 搜尋：從 sitemap、IndexNow、llms.txt、NewsArticle 結構化資料讀到新聞稿。

## 逼問紀錄

- 問：新聞稿誰寫、在哪寫？／答：照建議，管理員在後台自己寫、自己發布（2026-12-02）／因此：做成後台可編輯的資料，不是程式裡的檔案。
- 問：第 5 件，誰看得到、誰能改？／答：照表（2026-12-02）／因此：已發布的所有人看得到；草稿只在後台；只有管理員能寫改發布撤下。表見〈需求細節〉欄位權限。
- 問：新聞室放哪些東西？／答：照建議全部做（列表、單篇、RSS、媒體素材區：Logo、標準簡介、聯絡方式；頁尾連結）（2026-12-02）／因此：聯絡方式不自己放使用者的個人信箱，預設連到站上回報表單，等使用者在後台填。
- 問：第一篇主題？／答：(a) 年底捐款季「捐款前，先翻翻它的檔案」，內文放 10 萬個組織、143 個鑽石級等數字（2026-12-02）。
- 問：第一篇要直接發布嗎？／答：不要，先放後台草稿，使用者看過自己按發布；這次不對外寄信或投稿（2026-12-02）。

## 需求細節

- 後台「新聞稿」：標題、網址代稱（英數，例 `2026-year-end-giving`）、摘要（一兩句，列表與搜尋結果用）、內文、狀態（草稿／已發布）、發布時間（按發布時自動填現在，可改）、最後修改時間。列表可搜尋標題、依狀態篩選；已發布的有「看前台頁面」連結。
- 內文寫法（後台欄位說明寫清楚）：空一行分段；`## ` 開頭是小標；`- ` 開頭是條列；直接貼 http(s) 網址會變成連結。不收 HTML（防止貼進腳本）。
- 後台「新聞室設定」（只有一筆）：標準簡介（關於 NPOFile 一段）、媒體聯絡方式（空白時前台顯示「透過回報表單聯絡」連到 /about#report）。
- 前台 `/press`「新聞室」：新聞稿列表（日期、標題、摘要，新的在上）、RSS 訂閱連結、媒體素材區（Logo 下載：字標 SVG、圖示 SVG、分享圖 PNG；標準簡介＋複製按鈕；聯絡方式）、連到 /cite（引用方式）。沒有已發布的稿時列表顯示「還沒有新聞稿」。
- 前台 `/press/<代稱>`：標題、發布日期（有修改過另寫更新日期）、摘要、內文、文末附標準簡介與聯絡方式、回新聞室。草稿或不存在的代稱回 404。
- RSS：`/press/feed.xml`（RSS 2.0，最近 20 篇已發布，含標題、連結、日期、摘要）；`/press` 頁 `<link rel="alternate" type="application/rss+xml">`。
- 結構化資料：單篇 `NewsArticle`（headline、description、datePublished、dateModified、publisher＝本站、inLanguage zh-Hant-TW）＋`BreadcrumbList`；列表頁 `CollectionPage`＋`BreadcrumbList`。
- sitemap 加 `/press` 與每篇已發布的稿（lastmod＝最後修改）；IndexNow 每天排程一起送最近更新的新聞稿與 `/press`；llms.txt 加「新聞室」一行；頁尾「網站」加「新聞室」；/cite 聯絡段落加一句連到新聞室。
- 第一篇：用資料遷移放一篇**草稿**（主題見逼問紀錄，數字用 2026-12-02 首頁的數字），使用者在後台改好自己發布。
- 手機版只在 768px 以下調整，電腦版其他頁不變。
- 欄位權限：新聞稿與新聞室設定是新的，原本沒有。已發布的新聞稿：所有訪客（含非營利組織、搜尋引擎）看得到；草稿：只有管理員在後台看得到，前台、API、RSS、sitemap 都不出現。
- 誰能改：只有管理員（後台）；前台沒有任何編輯入口。

## 條件確認

不適用：新的資料、prod 目前 0 筆；草稿不公開、已發布才公開是使用者在第 5 件確認過的規則，不是 agent 自己加的條件。

## 數字口徑

不適用：不新增計算出來的數字；新聞稿裡的數字是管理員寫的文字內容。

## 這次可能會弄壞什麼

- W1 頁尾（每一頁共用）
- W2 sitemap.xml 與 llms.txt
- W3 /cite 引用與媒體頁
- W4 每天的 IndexNow 排程（indexnow_ping）
- W5 新頁 /press、/press/<代稱>、RSS（電腦、手機 <768px）
- W6 後台新聞稿與新聞室設定

## 驗收標準

- [x] W6 後台新增一篇草稿 → 前台 /press、單篇網址、RSS、sitemap 都看不到；按發布後四處都出現；撤回草稿又消失
- [x] W5 /press 列表、媒體素材（Logo 三個檔下載得到、簡介複製按鈕）、聯絡方式空白時連到回報表單；單篇頁內文的小標、條列、網址連結正確，貼 `<script>` 只顯示成文字
- [x] W5 單篇頁有 NewsArticle 結構化資料（headline、datePublished 對）；RSS 能被解析（標題、連結、日期）
- [x] W5 手機 375 不擠版、無橫向捲動
- [x] W1 頁尾多「新聞室」，其他連結不變
- [x] W2 sitemap 有 /press 與已發布的單篇；llms.txt 有新聞室
- [x] W3 /cite 照常，多一句連到新聞室
- [x] W4 indexnow_ping --dry-run 數量含新聞稿；沒有新聞稿時照舊
- [x] 後台有第一篇草稿（年底捐款季），使用者看得到、改得了

## 邊界（明確不做什麼）

- 不寄信給媒體、不投稿到發稿平台、不在社群發文（對外動作要使用者明說）。
- 第一篇不替使用者發布。
- 不做排程發布、不做圖片上傳、不做多語版本、不做訂閱電子報。
- 不改 /cite 的引用範本。

## 開發備註（/dev 填寫）

- **走查級別（動工宣告）**：完整走查草稿／發布／撤回三個狀態（新資料模型、新的公開與不公開流程）；權限只有管理員後台、前台無編輯入口。
- 後端新 app `server/press/`：`PressRelease`（標題、網址代稱、摘要、內文、狀態、發布時間）與 `PressKit`（只有一筆：標準簡介、媒體聯絡）。公開判斷只有一處 `PressRelease.objects.published()`＝狀態已發布且發布時間已到；API、RSS、sitemap、IndexNow 都經過它。改成已發布沒填時間自動填現在；網址代稱空白自動用發布日期（撞名加 -2）。
- API：`GET /api/press`（已發布最多 50 篇＋kit）、`GET /api/press/<代稱>`（草稿或不存在 404）。標準簡介空白時用 `press/views.py` 的 `DEFAULT_ABOUT`。
- 後台：新聞稿列表可依狀態篩選、搜尋；動作「發布選取的新聞稿」「撤回成草稿」；已發布的顯示前台網址。新聞室設定不能刪、只能有一筆。
- 第一篇：`press/migrations/0002_first_draft.py` 放草稿（代稱 `2026-year-end-giving`，數字是 2026-12-02 首頁的數字）。內文不寫「關於 NPOFile」與聯絡：每篇文末自動接新聞室設定。
- 前台：`web/app/press/page.tsx`、`web/app/press/[slug]/page.tsx`、`web/app/press/feed.xml/route.ts`、`web/components/press.tsx`（列表、單篇、內文排版、媒體素材）、`web/components/press-copy.tsx`（複製簡介，做法同 CiteCopy）、`web/lib/press.ts`（內文解析、RSS、台灣時間日期，`press.test.mts`）。內文全部當文字輸出（React 跳脫），只有 http(s) 網址與信箱變連結。
- 結構化資料：單篇 `NewsArticle`＋`BreadcrumbList`、列表 `CollectionPage`（`lib/structured-data.ts` 的 `pressArticleJsonLd`、`pressIndexJsonLd`）；兩頁 `<link rel="alternate" type="application/rss+xml">`。
- sitemap 加 `/press`＋已發布單篇；IndexNow（`indexnow_ping`）每天送最近 26 小時改過的已發布新聞稿，有的話加送 `/press`；`--all` 的固定頁面加 `/press`。llms.txt「引用方式」下加新聞室一行；頁尾加「新聞室」；/cite「聯絡」段落加一句連到新聞室。
- 已知限制：草稿或不存在的單篇頁畫面是「找不到這個頁面」＋noindex，但 HTTP 狀態碼是 200（跟現有動態頁一樣是串流後才判斷 404，LK-188 處理同一件事）。
- 走查（真人眼看）W6 草稿／發布／撤回：本機資料庫第一篇是草稿時 /press 顯示「還沒有新聞稿」、單篇顯示找不到、RSS 0 篇、sitemap 只有 /press；改成已發布後列表、單篇、RSS（瀏覽器 XML 解析無錯、標題連結日期對）、sitemap 都出現；改回草稿四處都消失。發布與撤回在本機是用 Django shell 改狀態，後台的「發布」動作由測試 `test_publish_action` 驗證，後台畫面沒有被人眼看過。
- 走查（真人眼看）W5 /press 與單篇：Logo 三個檔都 200、複製簡介按下顯示「✓ 已複製」且內容是標準簡介（攔截 clipboard 取值）、聯絡空白時連到回報表單；單篇小標 5 個、條列 7 條、貼 `<script>` 只顯示成文字、網址變連結；NewsArticle 的 headline、datePublished 對。手機 375 兩頁 scrollWidth＝375。
- 走查（真人眼看）W1 頁尾：「引用與媒體」後面多「新聞室」，其他連結順序不變。
- 走查（HTTP 腳本）W2 sitemap 與 llms.txt：sitemap 有 /press（已發布時多單篇）、llms.txt 多一行新聞室與 RSS 網址；因此 llms.txt 在 AI 端怎麼被讀沒有驗。
- 走查（HTTP 腳本）W3 /cite：頁面多 href="/press" 的新聞室連結；/cite 其他段落沒改，畫面沒有截圖比對。
- 走查（HTTP 腳本）W4 IndexNow：collect_paths 在已發布時含 /press 與單篇、草稿時沒有；測試 `IndexNowTests` 與原本 `test_indexnow` 都過。沒有真的送 IndexNow（本機不是正式網址）。
- 2026-12-02 使用者在正式站後台發布第一篇（23:26），正式站驗收：/press 列表 1 篇、單篇 200 且有 NewsArticle、RSS 1 篇、sitemap 有單篇。票標完成。
