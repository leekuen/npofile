---
id: LK-99
title: 新的資料回報寄 Email 通知管理員
status: 完成        # 待開發 | 開發中 | 完成 | 作廢
roles: [管理員]
owner: claude-cc-LK-99
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-11-30
updated: 2026-12-05
---

<!-- roles 誰使用：填這個產品的角色，例 顧客 / 店員 / 管理員（清單見 docs/SPEC.md〈產品概述〉；可多個，未填 ticket-lint 會擋）；owner 動工時填；depends 填要用到哪幾張票的程式才做得出來／測得了（例：[AMY-03]，不是「主題相關」；做法見 tickets/README.md〈相依的票〉）；spec 換成這個功能在 SPEC 的章節錨點（SPEC 本身等合流 stage 那一次才寫，開票時不動它） -->

## 目的（要解決什麼問題）

LK-96 走組織負責人更正流程時發現：前台「資料有誤回報」送出後只存進後台，沒有任何通知；prod 到 2026-11-30 只有 1 筆回報（測試）。
管理員不會知道有人回報，回報人看到「需要時會聯絡你」卻可能永遠沒人看。使用者 2026-11-30 選「用 Email」通知。

## 使用角色與情境

- 管理員（使用者本人）：有人在組織頁或資料說明頁送出回報，馬上收到一封信，點信裡的連結進後台處理；回報人留的是 Email 時直接按回覆。

## 逼問紀錄

- 問：新回報要用哪種方式通知你（Email／LINE）／答：先回 LINE 又改「用 Email」／因此：用 Django SMTP 寄信，不接 LINE。

## 需求細節

- 每筆存下來的回報寄一封信（機器人陷阱欄有值、沒存的不寄）；同一 IP 本來就限每小時 10 筆（LK-61），不另外合併。
- 收件人 `REPORT_NOTIFY_EMAIL`（逗號分隔，可多個）；SMTP 用 `EMAIL_HOST`／`EMAIL_PORT`（預設 587）／`EMAIL_HOST_USER`／`EMAIL_HOST_PASSWORD`，TLS；寄件人 `DEFAULT_FROM_EMAIL`，空白用 `EMAIL_HOST_USER`。
- 收件人或 EMAIL_HOST 沒設：不寄，跟現在一樣只存後台。
- 寄失敗（SMTP 掛、逾時 10 秒）：記 log，回報照存、前台照樣顯示「已收到」。
- 信件：主旨「[NPOFile] 新的資料回報：類型｜組織名」；內文組織（名稱＋統編）、類型、在哪一頁（完整網址）、聯絡方式、內容、後台處理連結（`SITE_URL`，compose 設 `https://${DOMAIN}`）。
- 回報人的聯絡方式是合法 Email 才放 Reply-To。
- 欄位權限：回報人的聯絡方式本來只有管理員在後台看得到 → 現在也會寄到 REPORT_NOTIFY_EMAIL（只給管理員自己設的信箱），前台仍不公開。

## 條件確認

不適用：不讓任何資料出現或消失；寄不寄只看管理員自己在 .env 的設定。

## 這次可能會弄壞什麼

- W1 前台送出回報（組織頁、/about#report）：寄信加在同一個請求裡，不能變成失敗或明顯變慢

## 驗收標準

- [x] 後端測試：有設定時寄一封、內容含組織／內文／頁面網址／後台連結；聯絡方式是 Email 才有 Reply-To；陷阱欄、沒設定都不寄；SMTP 失敗回報照存（community 29 個測試通過）
- [x] W1 原有 DataReportTests 在「有設定寄信」下整組再跑一次都通過（DataReportNotifyTests 繼承）
- [x] prod：使用者在 .env 填好 SMTP 與收件人、`docker compose up -d` 後送一筆測試回報，信箱收到信、連結能進後台（2026-12-05 agent 從均一 72818419 組織頁送標明「LK-99 測試」的回報，約 10 秒收到「[NPOFile] 新的資料回報：資料有錯｜財團法人均一平台教育基金會」，含頁面網址與後台連結 /admin/community/datareport/2/change/）

## 邊界（明確不做什麼）

- LINE 通知、每日彙整信、回報人收到確認信：不做。
- 不由 agent 填 SMTP 密碼：應用程式密碼由使用者自己貼進 prod `.env`。

## 開發備註（/dev 填寫）

- `server/community/notify.py`；同步寄（EMAIL_TIMEOUT 10 秒），回報量小，不另開背景工作。
- 走查（HTTP 腳本）W1 用 APIClient 跑 DataReportNotifyTests（繼承 DataReportTests 全部情境，含限次數 11 筆）：201／400／403／429 與存檔都和沒寄信時一樣。
