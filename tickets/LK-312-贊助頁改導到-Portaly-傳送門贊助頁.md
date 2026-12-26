---
id: LK-312
title: 贊助頁改導到 Portaly 傳送門贊助頁
status: 完成
roles: [所有訪客]
owner: claude-cc-LK-312
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-22
updated: 2026-12-22
---

## 目的（要解決什麼問題）

LK-295 的贊助頁用 Portaly Payment（網站串接）在本站建結帳，但 Portaly 方案表寫明「Payment 串接」只有頂級會員有，頂級試用約 12/26 到期，使用者決定不升級。改成把贊助按鈕導到已通過金流認證、可收款的 Portaly 傳送門贊助頁 `https://portaly.cc/npofile/support`，網站自己不再建結帳、不收付款通知。

## 使用角色與情境

- 所有訪客：在頁尾點「支持 NPOFile」進 `/support`，看三個單次方案，按下去在新分頁開啟 Portaly 傳送門贊助頁，在那裡選金額、刷卡。手機、電腦都會用。

## 逼問紀錄

- 問：要升級 Portaly 頂級保住網站串接，還是改用傳送門贊助頁／答：使用者 2026-12-22「改用傳送門贊助頁」／因此：贊助頁按鈕改連外部傳送門頁，網站結帳整個不用。
- 問：傳送門頁沒有每月方案，「每月守護 100」卡片怎麼處理／答：使用者 2026-12-22 選「拿掉，只留三張單次」／因此：只留一杯咖啡 100、資料守護者 200、年度夥伴 1,200；〈管理每月贊助〉區塊一起拿掉。
- 問：正式機上剛換好的 Portaly 正式金鑰怎麼處理／答：使用者 2026-12-22 選「從正式機拿掉」／因此：上線後清空正式機 `PORTALY_API_KEY`、`PORTALY_CALLBACK_SECRET`（先備份），`/api/sponsor/status` 變成 `enabled:false`，付款通知也一併關閉。

## 需求細節

- `/support`：三張單次方案卡（圖、價格、權益照舊），按鈕文字「到 Portaly 贊助 N 元」，連到 `https://portaly.cc/npofile/support`、另開新分頁；傳送門頁沒有各方案的獨立網址，三顆都連同一頁，卡片下方說明「在那裡選金額、以信用卡付款」。
- 拿掉：測試模式黃框、每月守護卡、〈管理每月贊助〉區塊、退款段「每月贊助」那句。
- 隱私權頁拿掉〈贊助〉資料列；第三方 Portaly 說明改成：贊助頁按鈕連到 Portaly 贊助頁，付款、發票都在 Portaly 完成，本站拿不到填的資料與卡號。
- 後端 `server/sponsor/` 不改：沒設金鑰時結帳與付款通知本來就關著；`/support/thanks` 保留（不進搜尋引擎）。
- 欄位權限：不涉及（不新增任何欄位或開放對象；本站從此不再收贊助者 Email）。

## 條件確認

不適用：沒有新增會讓資料出現或消失的篩選條件；拿掉每月方案與金鑰都是使用者 2026-12-22 直接決定的（見逼問紀錄）。正式站現有 4 筆贊助紀錄都是「已建結帳、未付款」（3 測試、1 正式），不受影響。

## 這次可能會弄壞什麼

- W1 頁尾「支持 NPOFile」按鈕（每一頁都有，連到 `/support`）
- W2 隱私權頁

## 驗收標準

- [x] W1 任一頁頁尾按「支持 NPOFile」進到 `/support`
- [x] W2 隱私權頁拿掉〈贊助〉資料列（本站不再存贊助資料），第三方 Portaly 改成新說明，其他段落不變
- [x] `/support` 只有三張單次卡，沒有黃框、每月卡、管理區塊；三顆按鈕 href 都是 `https://portaly.cc/npofile/support`、`target=_blank`
- [x] 手機 375px 與電腦版版面正常
- [x] 上線後 `/api/sponsor/status` 回 `enabled:false`

## 邊界（明確不做什麼）

- 不刪後端 `server/sponsor/`、資料表與既有紀錄；之後若升級 Portaly 頂級，可以再接回來。
- 不改 Portaly 傳送門頁內容；Portaly 後台那把正式金鑰由使用者自己停用。

## 開發備註（/dev 填寫）

- 前台：`web/components/sponsor-plans.tsx` 改成伺服器元件，三張單次卡、按鈕為外部連結（`target=_blank`、`rel=noopener noreferrer`、`aria-label` 註明新分頁，旁附 ↗）；三張卡的按鈕都用次要樣式（三個選項地位相同、沒有推薦）。`web/app/support/page.tsx` 拿掉黃框與管理區塊，付款說明併進原本那段（不另加一行字）。刪掉 `sponsor-test-notice.tsx`、`sponsor-manage-form.tsx`、`public/support/plan-monthly-100-wide.png`。
- 規格：`docs/SPEC.md` 補〈贊助 NPOFile 營運頁〉一條；LK-295 票開發備註補一行。
- 檢查：`npm run lint`、`npm run build` 通過（`/support` 為靜態頁）。後端沒改。
- 走查（本機 `npm run start`，Claude 用內建瀏覽器看，不是真人；縮小走查）：W1 首頁頁尾「支持 NPOFile」href 為 `/support`。`/support` 電腦版三欄、三顆按鈕 href 都是 `https://portaly.cc/npofile/support`、`target=_blank`，沒有黃框與管理區塊；手機 375px 單欄、`scrollWidth`＝375、按鈕高 44px；方案圖都有載入。W2 隱私權頁沒有〈贊助〉資料列，Portaly 那行是新文字、沒有「每月贊助」字樣。
- 走查（HTML 檢查）W1 首頁頁尾「支持 NPOFile」連到 `/support`、W2 隱私權頁沒有〈贊助〉資料列且 Portaly 為新說明（本機前台，Claude 讀頁面結構確認；`/support` 版面另有電腦版與 375px 截圖，不是真人眼看）
- 上線後要做：正式機 `.env` 備份後清空 Portaly 兩個設定並重啟後端，確認 `/api/sponsor/status` 回 `enabled:false`。
- 上線：2026-12-22 依使用者核准的計畫推 prod（26c15824）。正式站驗收：`/support` 三張單次卡、三顆按鈕都連 `https://portaly.cc/npofile/support` 且另開新分頁、沒有每月與管理區塊，手機 375 無橫向捲動、方案圖都有載入；隱私權頁 Portaly 為新說明、沒有〈贊助〉資料列。新版上線後才清空正式機 Portaly 兩個設定（備份 `.env.bak-20261222-lk312`），`/api/sponsor/status` 回 `{"enabled":false,"mode":null}`；換金鑰小工具已從正式機刪除。
