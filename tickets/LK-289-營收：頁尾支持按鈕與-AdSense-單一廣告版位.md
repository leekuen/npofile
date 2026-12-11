---
id: LK-289
title: 營收：頁尾支持按鈕與 AdSense 單一廣告版位
status: 開發中
roles: [捐款人, 管理員]
owner: claude-cc-LK-289
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-11
updated: 2026-12-11
---

<!-- roles 誰使用：填這個產品的角色，例 顧客 / 店員 / 管理員（清單見 docs/SPEC.md〈產品概述〉；可多個，未填 ticket-lint 會擋）；owner 動工時填；depends 填要用到哪幾張票的程式才做得出來／測得了（例：[AMY-03]，不是「主題相關」；做法見 tickets/README.md〈相依的票〉）；spec 換成這個功能在 SPEC 的章節錨點（SPEC 本身等合流 stage 那一次才寫，開票時不動它） -->

## 目的（要解決什麼問題）

NPOFile 目前沒有任何收入。先用最輕、最不傷中立性的兩種方式試水溫：頁尾一顆「支持 NPOFile」小額贊助按鈕，加上一格 Google 廣告（AdSense）。廣告只放固定一個版位、預設關閉，等 AdSense 審核通過、案主決定開才出現。

## 使用角色與情境

- 捐款人／一般訪客：手機或電腦瀏覽時，在頁尾看到「支持 NPOFile」；在搜尋結果最下方看到一格清楚標「廣告」的版位。
- 管理員（案主）：用環境變數開關廣告、換贊助連結，不用改程式。

## 逼問紀錄

- 問：廣告要放多少？／答：先少量，案主說「兩個都要」（贊助按鈕＋AdSense），且想先看版位長什麼樣子／因此：只做一個固定版位，不開自動廣告。
- 參考：育兒趣（urkids.tw）研究報告（共用筆記 urkids-研究.md）每頁 9～10 格、手機黏底、廣告偽裝成站內連結，這些都明確不學。

## 需求細節

- **支持按鈕**：放在全站頁尾（app/layout.tsx 的 footer，IG／寫信按鈕同一排），文字「支持 NPOFile」，另開新分頁到贊助頁。連結從環境變數讀，沒設就不顯示。贊助平台由案主決定（見〈待案主決定〉）。
- **可選的關於頁說明**：關於頁加一小段「NPOFile 怎麼維持」：不收 NPO 的錢、廣告不影響排名與揭露層級。
- **AdSense 版位（只有一個）**：
  - 位置：搜尋／組織列表結果的最下方（分頁之後、頁尾之前）。組織頁、財報、裁罰、排行榜這次都不放。
  - 外觀：上方小字標「廣告」，跟內容之間有分隔線，固定高度預留空間，避免版面跳動（CLS）。
  - 開關：`NEXT_PUBLIC_ADSENSE_CLIENT`（ca-pub-…）與版位 ID 沒設就完全不載入 Google 廣告程式，畫面也不留空白。
  - 不開自動廣告、不開黏底廣告、不開換頁全頁廣告。
- **資安標頭（CSP）**：web/next.config.ts 的 script-src／img-src／frame-src／connect-src 加 AdSense 需要的網域，只在有設廣告環境變數時加。
- **隱私權頁**：補「使用 Google 廣告與廣告 Cookie」段落；歐洲訪客的同意視窗用 AdSense 後台內建的。
- **AdSense 後台設定（案主操作）**：擋掉「公益與慈善募款」「政治」「賭博」「約會」類別。
- **ads.txt**：網站根目錄放 ads.txt（有設發布商 ID 才產生）。
- 欄位權限：不涉及（不改資料欄位與開放對象）。

## 待案主決定

- 贊助平台：例如 Buy Me a Coffee、Ko-fi、綠界、街口、Portaly 等。帳號由案主自己申請，開發時先用環境變數留空。
- AdSense 帳號：由案主申請、送審；開發只做好開關，審核通過填發布商 ID 才上線。

## 條件確認

不適用：沒有依資料筆數決定顯示或擋掉的條件。廣告與贊助按鈕只看環境變數有沒有設定，屬於設定開關。

## 這次可能會弄壞什麼

- W1 全站頁尾（手機、電腦版排版，IG／寫信按鈕）
- W2 搜尋／組織列表頁（分頁、零結果相近結果區）
- W3 資安標頭 CSP：Google 登入、Turnstile 機器人驗證、GA 統計、YouTube 嵌入
- W4 手機版版面（<768px 才調整，電腦版維持原樣）

## 驗收標準

- [ ] W1 頁尾：手機、電腦各看一次；沒設贊助連結時不出現按鈕，設了才出現且另開新分頁
- [ ] W2 搜尋「家扶」、零結果「報到者」、翻到第 2 頁，各看一次版位位置正確、不擋內容
- [ ] W3 Google 登入、回報表單的 Turnstile、GA 都還能用，瀏覽器主控台沒有新的 CSP 違規
- [ ] W4 手機版版位不超出畫面、不黏底
- [ ] 沒設 AdSense 環境變數時，頁面原始碼完全沒有 googlesyndication 的程式
- [ ] 隱私權頁有廣告與 Cookie 說明

## 邊界（明確不做什麼）

- 不放第二格廣告，不放組織頁、排行榜、財報區。
- 不收 NPO 付費置頂或贊助；不做付費會員。
- 不代案主申請任何帳號。

## 開發備註（/dev 填寫）

- 版位示意已在主 session 給案主看過（2026-12-11）。
- 實作：
  - `web/lib/ads.ts`：三個環境變數的格式檢查。發布商 ID 要是 ca-pub-16 位數字，版位 ID 只收數字，支持連結只收 https；不合格就當沒設。測試在 `lib/ads.test.mts`。
  - `components/ad-slot.tsx`：唯一的版位，放在 `org-search.tsx` 分頁之後。
    - 只有**有結果**時才出現。零結果時救援區塊已經很長，所以不放；相近結果算有結果，會出現。
    - 換條件或翻頁時用 key 重新掛載，避免同一格重複 push。
    - 預留固定高度：手機 100px、電腦 90px。
    - Google 沒有廣告可播時（`data-ad-status=unfilled`）整格收起來。
    - 開過 `?notrack=1` 的瀏覽器不載入 Google 的程式，跟 GA 一致。
  - 頁尾支持按鈕放在 `app/layout.tsx`，沿用 IG／寫信按鈕的樣式與 44px 點擊區，用品牌淺底和愛心圖示區分。點擊用 `data-track="support_click"` 送 GA 事件。
  - `app/ads.txt/route.ts`：有發布商 ID 才輸出 `google.com, pub-…, DIRECT, f08c47fec0942fa0`，沒有就回 404。
  - CSP：Google 官方只支援 nonce＋strict-dynamic，並明說不支援自己列網域清單（support.google.com/adsense/answer/16283098）。本站開了 cacheComponents，沒辦法每次換 nonce。目前的 CSP 只回報不擋，所以開廣告時把 script／img／frame／connect 放寬到 `https:`，免得違規回報被灌滿。**LK-153 之後要把 CSP 改成正式擋時，開著廣告就要重新評估這一段。** 沒開廣告時 CSP 一字不變。
  - 隱私權頁：開廣告時，「沒有廣告 Cookie」那句換掉，另補廣告 Cookie 說明、Google 廣告設定連結、歐洲訪客同意視窗，〈會交給誰〉也加上 AdSense。沒開時文字不變。
  - 部署設定補了 `compose.yaml`、`web/Dockerfile` 的 build args，`docker/README.md` 也補了說明。`ADSENSE_CLIENT`、`ADSENSE_SLOT_SEARCH`、`SUPPORT_URL` 都要重新 build web 才會生效。
  - 關於頁的「NPOFile 怎麼維持」段落這次沒做，票上原本就標為可選。
- 檢查結果：前台 174 個測試全過，tsc、lint、build 都通過，兩次 build（沒設、設假值）都成功。
- 走查級別：縮小走查。不動權限、狀態流程、金錢或不可逆動作；新東西都要設了環境變數才會出現。
- 走查（真人眼看）W1、W2、W4：用本機 `next start`（3289），資料接正式站 API。
  - 設假值時：
    - W1 頁尾出現「支持 NPOFile」，另開新分頁，高 36px（手機 44px 以上）。
    - W2 搜「家扶」，版位在「第 1 / 2 頁」分頁之後、頁尾之前；翻到第 2 頁還在；搜「報到者」（相近結果）時出現；搜不存在的字（零結果）時不出現。
    - W4 手機 375px 寬時，版位寬 343px，position 是 static，不黏底，也沒有橫向捲軸。
    - `?notrack=1` 時沒有載入 adsbygoogle.js，版位高度 0。
    - `/ads.txt` 輸出正確。
  - 不設時：搜「家扶」沒有版位、沒有任何 googlesyndication 請求，頁尾只有 IG／寫信兩顆，跟現在一樣；`/ads.txt` 回 404。
- 走查（HTTP 腳本）W3（curl 讀 CSP 標頭）：
  - 不設時，CSP 字串跟改前一樣，因為只在 `ADS_ON` 時才多加 ` https:`。Google 登入、Turnstile、GA 用到的網域都沒有被拿掉。
  - 設假值時，四個指令都是在原本的清單上多加 `https:`，等於只放寬、沒有收緊，原本可以的不會變成違規。
  - 主控台沒有新的錯誤。
