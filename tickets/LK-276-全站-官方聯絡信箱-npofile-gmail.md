---
id: LK-276
title: 全站-官方聯絡信箱-npofile-gmail
status: 完成        # 待開發 | 開發中 | 完成 | 作廢
roles: [公眾/捐款人, 組織承辦人, 媒體]
owner: claude
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-10
updated: 2026-12-11
---

## 目的（要解決什麼問題）

站上目前沒有任何公開信箱，各頁的聯絡方式都只寫「請用回報表單」。組織、媒體或一般人想直接寫信時找不到人。使用者開了官方帳號 npofile@gmail.com，要在網站上公開，讓有問題的人可以寫信。

## 使用角色與情境

- 公眾／捐款人：在頁尾、資料說明頁看到官方信箱，點了直接開寫信。
- 組織承辦人：想補資料或詢問層級時，除了表單也能寫信。
- 媒體：新聞室「媒體聯絡」後台沒填時，顯示官方信箱。

## 逼問紀錄

- 問：要放哪個信箱？／答：（使用者 2026-12-10）「npofile@gmail.com 以後我會用這個作為我的官方帳號，有問題留言，這塊你也去更新在我頁面上」／因此：全站公開這個信箱。
- 問：表單還要留嗎？／答：agent 決定保留：表單不用開信箱、會自動帶出所在頁面，管理員比較好處理；信箱是多一個管道／因此：原本「用表單」的地方改成「用表單，或寫信到 npofile@gmail.com」。
- 問：誰看得到、誰能改？／答：官方信箱是公開資訊，所有人都看得到；只能改程式常數（`web/lib/site.ts`）。新聞室「媒體聯絡」照舊由管理員在後台填，有填就用後台的。

## 需求細節

- `web/lib/site.ts` 新增 `SITE_EMAIL = "npofile@gmail.com"`，各處都用這個常數。
- 頁尾：Instagram 按鈕旁加「寫信給我們 npofile@gmail.com」（`mailto:`，手機點擊區 44px）。
- 全站結構化資料（layout 的 Organization JSON-LD）加 `email`。
- 資料說明頁「資料有誤怎麼辦」：表單上方加一句可以寫信。
- 隱私權政策「誰在收集」、服務條款回報段、引用頁「聯絡」、新聞室「媒體聯絡」（後台沒填時）：改成「用表單，或寫信到 npofile@gmail.com」。
- `llms.txt` 加一行聯絡信箱。
- 不動後端寄信設定（通知信的寄件與收件信箱在正式機 `.env`，要使用者自己換帳號與應用程式密碼）。

## 條件確認

不適用：只加顯示的聯絡信箱，沒有篩選或判斷條件。

## 這次可能會弄壞什麼

- W1 全站頁尾：手機與電腦版排版（Instagram 按鈕、三組連結）
- W2 資料說明頁回報表單段、隱私權政策、服務條款、引用頁、新聞室的聯絡文字

## 驗收標準

- [x] W1 頁尾顯示 npofile@gmail.com，連結是 `mailto:npofile@gmail.com`；手機（<768px）與電腦版版面不跑掉
- [x] W2 /about#report、/privacy、/terms、/cite、/press 都看得到信箱，表單連結照舊
- [x] 首頁 JSON-LD 的 Organization 有 email
- [x] /llms.txt 有聯絡信箱

## 邊界（明確不做什麼）

- 不拿掉任何回報表單。
- 不改寄信的 SMTP 帳號與管理員通知收件信箱。
- 不在組織頁每頁放信箱（組織頁照舊用「資料有誤？回報」）。

## 開發備註（/dev 填寫）

- 走查（真人眼看）W1 全站頁尾：Instagram 旁多一顆「寫信給我們 npofile@gmail.com」（`mailto:`），375 寬兩顆上下排、點擊區 44px、無橫向捲動，750 寬並排，1280 寬並排在左欄、右側三組連結位置不變；W2 聯絡文字：/about#report「也可以寫信到 npofile@gmail.com」，/privacy「誰在收集」、/terms 回報段、/cite「聯絡」、/press「媒體聯絡」（正式站後台沒填，顯示預設文字）都有信箱連結，表單連結照舊。（本機 next dev、API 接正式站唯讀，2026-12-10）
- 全站 JSON-LD Organization 有 `"email":"npofile@gmail.com"`；/llms.txt 有「聯絡本站（資料更正、採訪、合作）：npofile@gmail.com」。
- 檢查：前台 tsc、eslint 通過；前台純邏輯測試 168 項通過。沒動後端。

- 上線：prod 7de5b808（正式機 2026-12-10 23:24 自動更新到 60b0ed2，已含本票）；正式站 /terms、/privacy、/cite 各有 `mailto:npofile@gmail.com`。
