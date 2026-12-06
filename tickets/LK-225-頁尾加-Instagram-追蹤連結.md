---
id: LK-225
title: 頁尾加 Instagram 追蹤連結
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

使用者開了官方 IG（@npofile），想讓逛官網的人能找到並追蹤。

## 使用角色與情境

- 公眾／捐款人在任何頁面捲到頁尾時看到「在 Instagram 追蹤我們」，手機與電腦都可點。

## 逼問紀錄

- 不適用：使用者已給帳號網址，並授權 agent 自行決定放置位置。

## 需求細節

- 全站頁尾品牌字標下方放一顆外框膠囊連結：IG 圖示＋「在 Instagram 追蹤我們」＋淡色「@npofile」，開新分頁（rel noopener noreferrer）。
- 手機點擊區 ≥44px；md 以上 36px。
- 網址集中在 `web/lib/site.ts` 的 `SITE_INSTAGRAM_URL`；全站 JSON-LD Organization 加 `sameAs`。
- 欄位權限：不涉及。

## 條件確認

不適用：只加一個連結，沒有資料出現／消失的條件。

## 這次可能會弄壞什麼

- W1 全站頁尾（字標、三組連結、資料來源列）
- W2 手機版頁尾（375px 不可橫向捲動）

## 驗收標準

- [x] W1 桌機頁尾 IG 連結在字標下方，三組連結與資料來源列位置不變
- [x] W2 375px 頁尾 scrollWidth=375，IG 連結高 44px
- [x] 正式站頁尾看得到連結、點了開新分頁到 instagram.com/npofile

## 邊界（明確不做什麼）

- 不加 Facebook／Threads 等其他社群；不嵌入 IG 貼文牆。

## 開發備註（/dev 填寫）

- 改 `web/app/layout.tsx`（頁尾＋JSON-LD sameAs）、`web/lib/site.ts`。
- 走查（真人眼看）W1 本機 next build（API_BASE=正式站）1024px /about 頁尾截圖：IG 膠囊在字標下，右側三組連結與資料來源列不受影響。
- 走查（HTML 檢查）W2 375px /about：IG 連結高 44、寬 262，scrollWidth=375＝innerWidth。
- 2026-12-06 正式站驗收：prod 375fa7d 上線，首頁頁尾 HTML 有 instagram.com/npofile 連結（target=_blank），目標網址回 200。
