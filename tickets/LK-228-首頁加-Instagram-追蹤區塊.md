---
id: LK-228
title: 首頁加 Instagram 追蹤區塊
status: 完成
roles: [公眾／捐款人]
owner: claude-cc-LK-225
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-06
updated: 2026-12-06
---

<!-- roles 誰使用：填這個產品的角色，例 顧客 / 店員 / 管理員（清單見 docs/SPEC.md〈產品概述〉；可多個，未填 ticket-lint 會擋）；owner 動工時填；depends 填要用到哪幾張票的程式才做得出來／測得了（例：[AMY-03]，不是「主題相關」；做法見 tickets/README.md〈相依的票〉）；spec 換成這個功能在 SPEC 的章節錨點（SPEC 本身等合流 stage 那一次才寫，開票時不動它） -->

## 目的（要解決什麼問題）

LK-225 只在頁尾放了 IG 連結；使用者要首頁也有一塊明顯的 IG 追蹤區塊，讓第一次來的人看得到。

## 使用角色與情境

- 公眾／捐款人第一次進首頁（登陸頁），往下捲到「每一筆都有出處」之後看到 IG 區塊，手機與電腦都可點。

## 逼問紀錄

- 不適用：使用者直接指定「首頁也放一個 IG 追蹤區塊」，位置與文案授權 agent 決定。

## 需求細節

- 位置：首頁登陸頁「每一筆都有出處」與「你是公益組織？」之間（查資料庫模式、點進領域的頁面不出現）。
- 長相：白底外框圓角卡（跟下方淺青底「給組織」卡分得開）；電腦版左邊 IG 圖示方塊、中間標題「在 Instagram 追蹤我們」＋一句說明、右邊外框按鈕「追蹤 @npofile ↗」；手機版上下排、按鈕滿版 44px、圖示放進按鈕。
- 說明：「用短影片帶你看懂組織的公開資料，新功能也會先在這裡說。」
- 「給組織」卡上方間距改 mt-6，兩張卡成一組。
- IG 圖示抽成 `web/components/instagram-icon.tsx`，頁尾一起改用。
- 欄位權限：不涉及。

## 條件確認

不適用：只加一個區塊，沒有資料出現／消失的條件。

## 這次可能會弄壞什麼

- W1 首頁登陸頁最後幾塊（每一筆都有出處、給組織卡）的間距與排版
- W2 全站頁尾 IG 連結（圖示改用共用元件）

## 驗收標準

- [x] W1 1280px 首頁：IG 卡在「每一筆都有出處」與「給組織」之間，左右對齊、不破版
- [x] W1 375px 首頁：scrollWidth=375，按鈕 44px 高、滿版
- [x] W2 頁尾 IG 連結仍在
- [x] 正式站首頁看得到 IG 卡、按鈕連到 instagram.com/npofile

## 邊界（明確不做什麼）

- 不嵌入 IG 貼文牆或追蹤人數（要接 Meta API）。

## 開發備註（/dev 填寫）

- 改 `web/components/home-landing.tsx`（LandingInstagram）、`home-guide.tsx`、`instagram-icon.tsx`、`app/layout.tsx`。
- 走查（真人眼看）W1 本機 next build（API_BASE=正式站）1280px 首頁截圖：IG 卡在出處與給組織卡之間，按鈕在右、圖示方塊在左。
- 走查（HTML 檢查）W1 375px：卡寬 343、按鈕 293×44、scrollWidth=375、圖示方塊隱藏、按鈕內圖示顯示，與給組織卡間距 24。
- 走查（HTML 檢查）W2 本機首頁 HTML 有 2 個 instagram.com/npofile（首頁卡＋頁尾）。
- 2026-12-06 正式站驗收：prod d9370d8 上線，首頁 HTML 有 landing-ig 區塊，instagram.com/npofile 連結 2 個（首頁卡＋頁尾）。
