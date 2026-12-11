---
id: LK-291
title: 標誌抓取支援 SVG 向量檔
status: 開發中
roles: [捐款人]
owner: claude-cc-LK-291
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-11
updated: 2026-12-11
---


<!-- roles 誰使用：填這個產品的角色，例 顧客 / 店員 / 管理員（清單見 docs/SPEC.md〈產品概述〉；可多個，未填 ticket-lint 會擋）；owner 動工時填；depends 填要用到哪幾張票的程式才做得出來／測得了（例：[AMY-03]，不是「主題相關」；做法見 tickets/README.md〈相依的票〉）；spec 換成這個功能在 SPEC 的章節錨點（SPEC 本身等合流 stage 那一次才寫，開票時不動它） -->

## 目的（要解決什麼問題）

官網標誌只有 SVG 向量檔的組織，站上一律沒有標誌（例：慈濟慈善事業基金會 94800552，官網首頁標誌是 `/images/header/logo.svg`）。標誌爬蟲把 SVG 整批跳過，剩下的分享圖、網站小圖示又被淘汰，所以顯示字母章。要讓爬蟲讀得懂 SVG，大組織的新官網常只用 SVG 當標誌。

## 使用角色與情境

- 捐款人在組織頁、列表、首頁領域卡看到組織標誌，用來認出是哪個組織（手機、電腦都一樣）。

## 逼問紀錄

- 問：（使用者回報）慈濟怎麼沒有標誌／答：本機重跑 `crawler/npofile_crawler/logo.py` 的候選圖：真正的標誌 `logo.svg`（alt「慈濟logo」）在 `candidates()` 被 `_is_svg` 跳過；og:image 1200×630 不是方形被淘汰；favicon.ico 16×16 太小被淘汰；沒有 apple-touch-icon。官網 200、沒有 robots.txt，不是被擋／因此：根本原因是不收 SVG，不是慈濟特例。
- 問：只手動補慈濟，還是讓爬蟲支援 SVG／答：使用者選「開票支援 SVG」（2026-12-11）／因此：改爬蟲，之後每週重找標誌時自動補上；慈濟不另外手動補。
- 補充：LK-177 開發備註也記到 karma.eoffering 的標誌是 SVG 讀不了 → 同一個原因。

## 需求細節

- 爬蟲（`crawler/npofile_crawler/logo.py`）：
  - 候選圖不再因為網址是 `.svg`／`.svgz` 或回應 `image/svg+xml` 就跳過；SVG 先轉成點陣圖（PNG 等級的 RGBA），再走原本的檢查（最小邊、長寬比、照片判斷、透明底白色標誌、og:image 規則），通過後照舊縮成 WebP 縮圖存檔。存的永遠是縮圖，不存原始 SVG、也不在前台直接顯示 SVG。
  - 挑選順序不變（標成 logo 的圖 → apple-touch-icon → og:image → favicon）；SVG 只是「讀得懂了」，不改排序。
  - SVG 沒有寫寬高（只有 viewBox）時，依 viewBox 比例轉成最長邊 THUMB_MAX（256px）的圖，不能因為沒寬高就判成「太小」。
  - 純向量的 SVG（沒有內嵌點陣圖）不做「看起來是照片」判斷（轉出來的漸層、反鋸齒顏色多不代表是照片）；有內嵌點陣圖的照舊判。
  - 手機版分成兩張的標誌（慈濟的 `logo-m-lotus.svg`＋`logo-m-text.svg`）不拼接，照現有規則挑第一張過關的（桌機版 `logo.svg` 在 header 裡會先被試）。
- 資安（SVG 是會被解析的 XML，官網內容不可信）：
  - 轉換用 resvg-py 0.5（resvg 的 Python 綁定）：不連網。實測它**會**照 `<image href>` 讀本機檔、會展開 `<!ENTITY>`，所以轉檔前先過內容檢查（`logo.svg_problem`），任一條成立整張不用：
    - `<!ENTITY`，或 DOCTYPE 不是標準的 `<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG …//EN" "http://www.w3.org/Graphics/SVG/….dtd">`、或帶 `[ … ]` 內部宣告（XML 外部實體 XXE、實體展開炸彈）。Illustrator 匯出常帶標準宣告，照收
    - 任何 `…href=` 的值不是 `#…`（同檔參照）或 `data:image/png|jpeg|gif|webp`（內嵌點陣圖）；`data:image/svg+xml` 一律不准（base64 裡包一層 SVG 會躲過檢查）
    - 樣式 `url(…)` 不是 `#…`、`@import`、`<foreignObject>`
    - 含 `<text>`（伺服器字型和官網不同，標誌會缺字）
    - 會讓轉檔很慢的寫法：`<pattern>`、`<filter>`、元素超過 5,000 個
  - **轉檔在子程序跑**：每張 SVG 開一個只載 resvg 的子程序，超過 10 秒砍掉、Linux 上限 1 GB 記憶體。實測一條十萬頂點的路徑配 `<marker>` 會讓 resvg 跑超過 25 秒，結構上限擋不到，所以要逾時兜底；一層層 `<use>` 展開 resvg 自己會拒絕
  - 第二層保險：轉檔時資源目錄指到空的暫存目錄、不載系統字型。
  - 大小：SVG 原檔與 `.svgz` 解壓後都限 1 MB（防壓縮炸彈）；輸出固定最長邊 256px。轉檔失敗就當讀不到，試下一張。
  - 新套件要能在正式機容器（ARM 與 x86 兩種 CI）安裝，加進 `crawler` 的相依與鎖檔。
- 匯入（`server/crawling/ingest.py`）：不改。縮圖雜湊、跨網站同圖規則（LK-177）照舊適用在轉好的縮圖上。
- 既有資料：不做一次性回填；靠每週標誌重找自然補上。查過 `server/crawling/logo_targets.py`：有官網的組織每 7 天都重找一次（沒找到的也一樣），所以上線後一週內全部會用新規則重試，不用清進度。
- 欄位權限：不涉及（標誌本來就公開，這張只讓多一種圖檔格式能被讀）。

## 數字口徑

不適用：這張不新增、不改變畫面上給人看的數字（只讓更多組織有標誌圖）；條件表裡的家數是開發時的抽樣推估。

## 條件確認

| 條件（含分母） | 符合 | 擋掉 | 狀態 | 回答日 |
|---|---|---|---|---|
| 上線後，原本因「只有 SVG」而沒標誌的組織，下一次標誌重找時自動顯示轉好的標誌，不經人工審核（分母：本機正式站複本 npofile_main，有官網、沒有任何標誌紀錄的組織 1,029 家） | 抽樣推估約 41 家（隨機抽 150 家實抓首頁，6 家選到 SVG：慈濟、台灣活力老化推展協會、樂仁啟智中心、安道社福基金會、金寶不動慈善基金會、高雄市生命線，人工看過全是正確標誌） | 其餘約 988 家照舊（抽樣中另 1 家本來就找得到非 SVG 標誌、143 家仍找不到） | 已確認 | 2026-12-11 |
| 已顯示中的標誌，若首頁標成 logo 的 SVG 排在現有圖片前面，重找時換成 SVG 轉出的圖（分母：同一複本，顯示中、非管理員上傳的標誌 975 個） | 抽樣推估約 59 個會換（隨機抽 150 家，9 家換成 SVG：門諾、自閉症基金會、高雄市社會福利協會、臺灣自閉兒家庭關懷協會、荒野保護協會、無國界醫生、台灣動物社會研究會、向日葵關懷協會、興毅慈善基金會（原本是 iOS 圖示），人工看過全是正確標誌） | 其餘約 916 個不變 | 已確認 | 2026-12-11 |

## 這次可能會弄壞什麼

- W1 一般官網（PNG／JPG／ICO 標誌）的標誌挑選結果不變
- W2 已顯示中的標誌不會被換掉（SVG 排在前面的組織，重找時會不會改用 SVG 版本要先講清楚）
- W3 LK-177 平台圖示排除與跨網站同圖規則
- W4 標誌爬取的每次執行時間（多了轉檔，不能明顯變慢）

## 驗收標準

- [x] 慈濟 94800552 在正式站顯示蓮花標誌（從 `logo.svg` 轉來的縮圖，不是白色看不到、不是被裁掉）
- [x] 測試：一般 SVG、只有 viewBox 沒寬高的 SVG、直的 SVG、透明底白色 SVG（照舊淘汰）、極扁的 SVG 橫幅（照舊淘汰）、顏色很多的純向量圖不當照片
- [x] 測試（資安）：`<!ENTITY`、非標準 DOCTYPE（SYSTEM 本機檔、自訂 DTD、內部宣告）、十萬頂點路徑配 marker（逾時砍掉）、一層層 `<use>` 展開、本機檔路徑（含 file://、相對路徑、xlink:/自訂前綴）、外部網址、`data:image/svg+xml` 內嵌、`<feImage>`、`xml-stylesheet`、CSS 外部 url／@import、`<text>`／`<pattern>`／`<filter>`／`<foreignObject>`、元素過多、超過 1 MB、svgz 壓縮炸彈，都當讀不到；每條配對照組（拿掉惡意部分轉得出圖、內嵌 PNG 真的畫得出來）
- [x] W1 爬蟲既有標誌測試全過
- [ ] W2 上線後抽查已顯示的標誌，被換掉的都是 SVG 版的正確標誌
- [x] W3 LK-177 的平台圖示與同圖規則沒改（匯入端不動；跨網站同圖照縮圖雜湊判斷）
- [ ] W4 上線後第一次標誌爬取的執行時間與前一週相比
- [ ] ARM 與 x86 的 CI 都綠（映像檔裡跑 SvgTests）

## 邊界（明確不做什麼）

- 不在前台直接顯示原始 SVG（一律用轉好的 WebP 縮圖）。
- 不拼接分成多張的標誌；不改標誌候選的挑選順序。
- 不處理用 CSS 背景圖、內嵌 `<svg>` 標籤（不是 `<img>`）畫的標誌；有需要另開票。
- 不手動補任何一家的標誌。

## 開發備註（/dev 填寫）

- 開票時本機重跑慈濟首頁的候選圖結果（2026-12-11）：og_image `imagedelivery.net/…/2K` 1200×630 → 淘汰（不是方形）；favicon `templates/tzuchi/favicon.ico` 16×16 → 淘汰（太小）；`/images/header/logo.svg` 根本沒進候選清單（`candidates()` 最後的 `_is_svg` 篩掉）。
- 轉檔套件實驗（2026-12-11，resvg-py 0.5.0／resvg 0.48.1）：`<image href="local.jpg">` 不設資源目錄時真的讀到本機圖（畫出 40,960 個不透明像素）；`<!ENTITY>` 會展開；`https://` 圖片不載入。→ 內容檢查擋在轉檔前，資源目錄指空目錄當第二層。
- 慈濟 logo.svg 轉出 256×72、16 色、0.25 秒；本機實抓 `pick()` 得 logo_img `https://www.tzuchi.org.tw/images/header/logo.svg`。
- 抽樣（本機 npofile_main，2026-12-11 跑）：A 組 150 家 5 家選到 SVG、B 組 150 家 8 家換成 SVG；試過 19 張 SVG、16 張轉成功。沒轉成的 3 張：2 張是 Illustrator 標準 DOCTYPE 被擋（高雄市生命線、興毅）→ 改成放行標準宣告後轉得出來、人工看過是正確標誌，所以 A 組算 6 家、B 組算 9 家；1 張（ntur.org favicon）有 `<text>`，照規則不收。
- 參照放大實測（2026-12-11）：十萬頂點路徑＋marker 跑超過 25 秒沒結束 → 轉檔改到子程序加 10 秒逾時；一層層 `<use>`（約 10⁸ 節點）resvg 0.29 秒自己拒絕。
- 相依：`crawler/pyproject.toml` 加 resvg-py；`server/requirements.lock` 重產只多 resvg-py 一項（aarch64／x86_64 雜湊都在）。CI `docker.yml` 加一步在映像檔裡跑 `tests.test_logo.SvgTests`。
- 走查（HTTP 腳本）W1 crawler `tests/test_logo.py` 53 個測試全過（舊的「SVG 跳過」測試改成「SVG 列進候選」）；crawler 全套 851 個通過。
- 走查（HTTP 腳本）W3 匯入端 `server/crawling/ingest.py` 沒改；LK-177 的平台圖示規則在候選階段照舊（PLATFORM_ASSET_RE 測試全過）。
- 正式站驗收（2026-12-11，claude）：prod 155696e2 已部署（backend 容器有 resvg-py 0.5.0）；使用者同意後在正式機跑 `crawl orgsite_logo --ubn 94800552` → 抓到 1、上架 1、失敗 0；`/api/orgs/94800552` 的 logo 為 `/api/orgs/94800552/logo?v=d098ab6816db`（256×72，method logo_img，來源 logo.svg），下載看過是蓮花＋「慈濟」。
- 沒走的是：W2、W4——要上線後看正式站重找結果與執行時間。
