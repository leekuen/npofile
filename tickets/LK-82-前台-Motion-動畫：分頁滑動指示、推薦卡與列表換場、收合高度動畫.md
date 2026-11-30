---
id: LK-82
title: 前台-Motion-動畫：分頁滑動指示、推薦卡與列表換場、收合高度動畫
status: 開發中
roles: [公眾/捐款人]
owner: claude-cc-LK-82
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-11-30
updated: 2026-11-30
---

<!-- roles 誰使用：填這個產品的角色，例 顧客 / 店員 / 管理員（清單見 docs/SPEC.md〈產品概述〉；可多個，未填 ticket-lint 會擋）；owner 動工時填；depends 填要用到哪幾張票的程式才做得出來／測得了（例：[AMY-03]，不是「主題相關」；做法見 tickets/README.md〈相依的票〉）；spec 換成這個功能在 SPEC 的章節錨點（SPEC 本身等合流 stage 那一次才寫，開票時不動它） -->

## 目的（要解決什麼問題）

使用者 2026-11-30：「我還想做一些 framer motion」。LK-50（資料出現動態）與 LK-73（按、滑過、聚焦的回饋）都是純 CSS，CSS 做不到的三件事還是「啪一下」直接換掉：分頁底線從舊分頁跳到新分頁、內容換一批（推薦卡換領域、搜尋結果換篩選）時舊的直接消失、收合區塊打開時高度瞬間撐開。這張用 Motion（framer-motion 的現名，套件 `motion`，`motion/react`）補上「換場」動態，讓畫面變化看得出從哪裡到哪裡。

## 使用角色與情境

- 公眾／捐款人：在首頁「幫我挑」切換領域、在查資料庫改篩選或翻頁、在組織頁切換資料分頁、展開收合區塊（手機基本資料、處分理由、AI 整理說明）。桌機與手機都有。

## 逼問紀錄

- 問（agent 代決，使用者偏好「自己判斷、不要問」）：用 Motion 做哪些？／答：只做 CSS 做不到的換場：共用底線滑動（layoutId）、進出場（AnimatePresence）、高度展開（height auto）；不把 LK-50／LK-73 已有的 CSS 動態改寫成 Motion／因此：範圍限三類、四個元件群。
- 問（agent 代決）：套件體積？／答：用 `LazyMotion` + `domAnimation` + `m.*` 元件，首頁 JS 增加量要量出來寫進開發備註，目標 gzip 增加 ≤ 25 KB／因此：不用完整 `motion.*`，不用拖曳、捲動視差等 `domMax` 功能。
- 問（agent 代決）：伺服器元件怎麼辦？／答：Motion 只能在 client 元件用；只包在已是 client 的元件（discover-tabs、home-guide、org-search 等），不為了動畫把資料讀取搬到 client／因此：Cache Components 的 Suspense 結構不動。
- 問（agent 代決）：減少動態？／答：全站 `MotionConfig reducedMotion="user"`，系統開「減少動態」時只留淡入淡出、不位移不縮放，跟 LK-50 的 media query 一致。

## 需求細節

- 安裝 `motion`（鎖定確切版號，跟 package.json 其他套件一樣不用 ^）；全站一個 client 的 `MotionProvider`（`LazyMotion features={domAnimation} strict` + `MotionConfig reducedMotion="user"`）放在 layout。
- 分頁滑動指示：組織頁資料分頁、首頁探索分頁的「目前分頁」底線改成共用 `layoutId` 的一條線，切分頁時從舊位置滑到新位置（彈簧，約 0.3 秒內停）；取代 LK-73 的「由中間長出來」，只留一條線。
- 推薦卡換場：首頁「幫我挑」選另一個領域時，舊卡片淡出下沉、新卡片依序（每張延遲約 0.04 秒）淡入上浮；卡片數變少時其餘卡片平移補位（`layout`）。
- 列表換場：查資料庫（組織／捐款人）改篩選、翻頁時，結果列表整批淡出淡入，不逐筆動（筆數多時避免卡頓）。
- 收合高度：組織頁的收合區塊打開／關上時高度平滑展開收起（0.24 秒）；保留原本 `<details>` 的語意與鍵盤操作。做法改用 CSS `::details-content` + `interpolate-size`（全站 details 都吃到，不必改元件、不需 JS）；不支援的瀏覽器（目前 Safari）照舊直接打開＋LK-73 的淡入。
- 時間長度：0.15–0.35 秒，不循環、不做頁面轉場、不做捲動視差。
- 欄位權限：不涉及（只改呈現）。

## 數字口徑

不適用：沒有新增或改變任何數字（LK-50 的 CountUp 不動）。

## 條件確認

不適用：只改呈現，沒有會讓資料出現／消失的條件。

## 這次可能會弄壞什麼

- W1 首頁「幫我挑」選領域與推薦卡（LK-78 剛改版）、探索分頁
- W2 查資料庫（組織列表、捐款人列表）的篩選、翻頁、搜尋送出（LK-76 改版中）
- W3 組織頁分頁切換與網址 `?tab=`、收合區塊（手機基本資料、處分理由、AI 整理說明）（LK-77 改版中）
- W4 LK-73 的微動效（按下去縮、聚焦光暈、已複製彈一下）與 LK-50 的資料出現動態照常
- W5 手機 375px 不破版；系統「減少動態」時不位移；首頁 JS 體積增加量
- W6 伺服器渲染：關掉 JS 時頁面內容照樣出現（動畫初始狀態不能讓內容停在透明）

## 驗收標準

- [x] W1 首頁切三個不同領域，推薦卡每次都換場且最後停在正確的卡；探索分頁底線滑到新分頁
- [x] W2 組織列表改一個篩選、翻到第 2 頁，結果整批淡入且筆數與改前版本一致；捐款人列表同樣
- [ ] W3 組織頁切 3 個分頁，底線滑動且只有一條、網址 `?tab=` 跟著變、重新整理停在同分頁；三種收合區塊開關高度平滑、鍵盤 Enter／空白鍵能開關
- [ ] W4 LK-73 的按鈕縮放、輸入框光暈、「✓ 已複製」照舊；LK-50 數字跳動照舊
- [ ] W5 375px 首頁／組織頁 scrollWidth = 375；「減少動態」開啟時卡片與底線不位移；開發備註寫首頁 JS gzip 增加量（≤ 25 KB）
- [x] W6 停用 JS 讀首頁與組織頁，文字內容都看得到
- [x] lint、next build、web 測試通過

## 邊界（明確不做什麼）

- 不換配色、字型、版面；不做頁面轉場、捲動視差、循環動畫、拖曳。
- 不把 LK-50／LK-73 既有 CSS 動態改寫成 Motion（分頁底線除外，因為要換成滑動）。
- 不動後端與資料。

## 開發備註（/dev 填寫）

- 動工前：LK-76（列表改版）、LK-77（組織頁改版）、LK-78（首頁幫我挑）、LK-73 都還在開發中且動到同一批元件。先看它們進 stage 沒有；沒進就從最晚那條分支開（`make worktree n=LK-82 base=origin/feature/LK-NN`）並把 depends 補上，或等它們合完再開，避免合流衝突。

- 套件：`motion` 14.14.0（鎖版號）。`m` 從 `motion/react-m` 匯入、layout 功能（domMax）放 `components/motion-features.ts` 晚載入；
  若 `m` 也從 `motion/react` 匯入，Turbopack 會把整包（含拖曳、layout）塞進首頁，首頁 JS 多 54.5 KB。
- 首頁首次載入 JS（gzip，next build 比 stage cc42922）：183,677 → 201,960 位元組，**+18.3 KB**（≤ 25 KB）；layout 功能包 34.4 KB 首頁之後才載入。
- 新元件：`components/motion.tsx`（MotionProvider、TabInk、SwapList、Swap）、`components/org-tabs.tsx`（組織頁分頁列拆成 client：點下去底線先滑、不等資料；按 Ctrl／⌘ 開新分頁時底線不動）。
  LK-77 還沒合進 stage 的 1px 修正（nav `pb-px`）已一併帶進 OrgTabs。
- 有 `data-ink` 的分頁不畫 LK-73 的 `::after` 底線（globals.css）；其他分頁照舊。
- 走查（2026-11-30，本機 next build＋start，API 接線上 prod 唯讀資料，port 3082，launch.json `npofile-lk82`）：
  - agent 瀏覽器腳本：W1 /?pick=welfare → 教育 → 社福：舊卡 0.15 秒淡出、新卡依序浮上、最後停在該領域的 3 張；合進 LK-80 後按「再推薦三個」同一排換成下一輪 3 張（round=1，aria-label 保留）；/?mode=db 探索分頁底線從第 1 頁籤滑到第 3 頁籤（48→165→244 px），只有一條。
  - agent 瀏覽器腳本：W2 /?field=welfare 翻第 2 頁：整批淡出（1→0）再淡入，11,287 筆、20 列不變；移除「臺北市」條件 1,507 → 11,287 筆同樣換場；/donors 翻頁同樣（名次 1 → 21）。
  - agent 瀏覽器腳本：W3 /orgs/04124664 點「財務與年報」：底線途經中間頁籤滑過去、只有一條、網址 ?tab=finance；直接開 ?tab=penalties 停在受裁罰紀錄；分頁列 scrollHeight = clientHeight（沒有直向捲軸）。
    收合區塊 4 個（AI 整理說明、看全部 6 筆、其他紀錄、資料問題回報）打開後高度從 20/48 px 撐到內容高度、關上收回；打開後卡片陰影沒被切。
  - agent 瀏覽器腳本：W5 375px：/?pick=welfare、/orgs/04124664、/donors 的 scrollWidth 都是 375。
  - 走查（HTML 檢查）W6 伺服器輸出的 HTML（fetch 原始頁）沒有任何 opacity:0 的元素；組織頁底線在伺服器 HTML 就有。
  - lint、tsc、next build、web 測試 9/9 通過。

⚠️ 走查未完成
- 沒走的是：W1、W2 真人眼看換場手感（上面是 agent 瀏覽器腳本量的透明度與筆數）、W3 鍵盤 Enter／空白鍵開關收合（仍是原生 details，行為沒改）、W4 LK-73 微動效手感、W5「減少動態」開啟時不位移（交給 MotionConfig reducedMotion="user"＋既有 media query）
- 為什麼：agent 瀏覽器拿不到焦點、無法模擬系統「減少動態」
- 誰該補走：使用者在本機預覽或 stage 點一輪（含系統設定開「減少動態」看一次）
