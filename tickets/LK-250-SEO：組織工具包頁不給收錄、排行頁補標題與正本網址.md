---
id: LK-250
title: SEO：組織工具包頁不給收錄、排行頁補標題與正本網址
status: 完成
roles: [訪客]
owner: claude-cc-LK-250
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-07
updated: 2026-12-07
---

<!-- roles 誰使用：填這個產品的角色，例 顧客 / 店員 / 管理員（清單見 docs/SPEC.md〈產品概述〉；可多個，未填 ticket-lint 會擋）；owner 動工時填；depends 填要用到哪幾張票的程式才做得出來／測得了（例：[AMY-03]，不是「主題相關」；做法見 tickets/README.md〈相依的票〉）；spec 換成這個功能在 SPEC 的章節錨點（SPEC 本身等合流 stage 那一次才寫，開票時不動它） -->

## 目的（要解決什麼問題）

Google Search Console（2026-12-07 使用者截圖）有 135 頁被判「這是重複網頁；使用者未選取標準網頁」：組織工具包 `/orgs/<統編>/kit` 每家標題都是「組織工具包」、內容幾乎相同、沒有正本網址，被當成大量重複頁，佔掉新網站的檢索額度。

## 使用角色與情境

- 訪客：用 Google 搜組織名，應該落在組織頁，不是工具包頁。
- 組織本身：仍可從組織頁／`/for-orgs` 的連結進工具包（不受影響）。

## 逼問紀錄

- 問：要修 Search Console 的重複網頁嗎？／答：使用者「好，開票修」／因此：照提案做（工具包不給收錄）。
- 原提的「排行頁 `/rankings` 補標題與正本網址」查證後取消：`/rankings` 只是轉址到 `/rankings/<年度>`（Search Console 那 1 筆「頁面會重新導向」），年度頁本來就有 canonical，不用改。

## 需求細節

- `/orgs/<統編>/kit` 加 `<meta name="robots" content="noindex">`（Next `robots: { index: false, follow: true }`）：Google 不收這頁，但頁上的連結照追。
- 標題、畫面、內容都不動。
- 欄位權限：不涉及。

## 條件確認

不適用：只改搜尋引擎標頭，沒有資料出現或消失。

## 這次可能會弄壞什麼

- W1 組織頁 `/orgs/<統編>`：仍是 canonical 指回自己、沒有 noindex（不能被連帶）。
- W2 工具包頁本身照常顯示（徽章嵌入碼、檢核說明）。

## 驗收標準

- [x] 工具包頁 HTML 有 `noindex`、沒有 `nofollow`
- [x] W1 組織頁 HTML 仍有 canonical、沒有 noindex
- [x] W2 工具包頁正常顯示、狀態碼 200

## 邊界（明確不做什麼）

- 不改 sitemap（本來就沒列工具包）、不改其他頁。
- 「已檢索－目前尚未建立索引」544 頁不在這張處理（要靠外部連結與時間）。

## 開發備註（/dev 填寫）

- 改 `web/app/orgs/[ubn]/kit/page.tsx` 的 metadata：`robots: { index: false, follow: true }`。
- 走查（HTML 檢查）W1 本機 build（API_BASE=正式站）`/orgs/72818419`：200、有 `<link rel="canonical">`、沒有 robots noindex。
- 走查（HTML 檢查）W2 本機 build `/orgs/72818419/kit`：200、`<meta name="robots" content="noindex, follow"/>`、徽章區照常輸出。
- 檢查：`next build`、`tsc --noEmit`、eslint 皆通過。
- 走查（HTTP 腳本）W1 W2 正式站 2026-12-07 推送後約 11 分鐘生效：/orgs/72818419/kit 200＋noindex, follow；/orgs/72818419 canonical 指回自己、無 noindex。
