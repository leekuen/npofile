---
id: LK-295
title: 贊助 NPOFile 營運：Portaly 金流贊助頁與付款通知
status: 開發中
roles: [所有訪客, 管理員]
owner: claude-cc-LK-295
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-12
updated: 2026-12-17
---

## 目的（要解決什麼問題）

NPOFile 的伺服器、網域、資料爬取與人工維運都要花錢，目前沒有收入管道。用 Portaly Payment 開一個「贊助營運」入口，讓認同本站的人可以單次或每月贊助；這是對網站營運的贊助，不是捐款，不開收據、不能列舉扣除。

## 使用角色與情境

- 所有訪客：在頁尾點「支持 NPOFile」進贊助頁，選方案 → 到 Portaly 結帳頁付款 → 回本站謝謝頁。手機、電腦都會用。
- 每月贊助者：想取消或換卡時，在贊助頁輸入當初的 Email，收一封含 Portaly 管理連結的信，自己去取消。
- 管理員：在後台看贊助紀錄（含測試模式的紀錄），對帳或處理刪除要求。

## 逼問紀錄

- 問：收什麼錢／答：使用者 2026-12-12「贊助 NPOFile 營運」／因此：方案說明一律寫「贊助，不是捐款，無法開收據、不能抵稅」。
- 問：方案怎麼排／答：使用者 2026-12-12「幫我定錨，單次做一個 100 塊的方案寫贊助伺服器營運，然後月訂寫贊助每月人工維運 NPOFile」，每月維持 100 元，舊的自訂金額方案保留當第三個選項／因此：Portaly 上三個方案（伺服器營運單次 100 `X5040bvCdQl2KKUB8wKg`、每月人工維運 100 `LgSJ07iQ5fg6Y7dGyvGO`、自訂金額 `DviHt5L9RuDfpAmct0cn`），贊助頁照這個順序排。
- 問：Portaly 傳送門金流認證已過（2026-12-17），但 Portaly Payment 審核仍退回「要有明確付費方案與價格說明」，網站方案要用哪一套／答：使用者 2026-12-17 選「改成跟傳送門一致」，兩條一起走（頁尾先連傳送門贊助頁收款，同時把本頁上 prod 送 Payment 審核）／因此：方案改成一杯咖啡 100（沿用 `X5040bvCdQl2KKUB8wKg` 改名）→ 資料守護者 200（新建 `P56d0O8kYMzpkSMAZ4lS`）→ 年度夥伴 1,200（新建 `d7sWF5IOvalzdqfsPaEv`）→ 每月守護 100（沿用 `LgSJ07iQ5fg6Y7dGyvGO`，Payment 審核要至少一個訂閱方案）；自訂金額方案在 Portaly 封存、本站拿掉。權益文字照傳送門頁。頁面補退款政策與聯絡信箱；測試金鑰時頁首提醒不會扣款並連到傳送門贊助頁。
- 問：沒有會員登入，每月贊助者怎麼取消／答：使用者選「寄管理連結到信箱」／因此：輸入 Email → 有每月贊助才寄 Portaly 管理連結，回應一律同一句（不透露這個 Email 有沒有贊助）。
- 問：要不要公開本站收到的贊助總額、人次／答：使用者選「先不公開」／因此：沒有任何公開的贊助數字。
- 問：網站要存哪些資料／答：使用者選「也記 Email」／因此：存贊助編號、方案、金額、狀態、時間、Email；不存姓名、電話；隱私權頁補說明。

## 需求細節

- 贊助頁 `/support`：四張方案卡（一杯咖啡 100 → 資料守護者 200 → 年度夥伴 1,200，都單次 → 每月守護 100），每張列權益；按下去由後端向 Portaly 建結帳，再導到 Portaly 結帳頁。下方〈退款與聯絡〉。
- `GET /api/sponsor/status` 回 `{enabled, mode}`（不含金鑰）；`mode=test` 時頁首黃框提醒「金流審核中，測試模式不會扣款」並連到 `portaly.cc/npofile/support`。下方「管理我的每月贊助」Email 表單（含 Turnstile 真人驗證與陷阱欄位）。
- 謝謝頁 `/support/thanks`：只說謝謝與「付款結果以 Portaly 通知為準」，不從網址讀金額或狀態。
- 付款通知 `POST /api/sponsor/portaly/callback`：驗 Portaly v1 簽章（搬技能附的 Python 驗簽，不自己重寫）、時間戳前後 5 分鐘、事件名要一致，照事件去重後更新紀錄。
- 頁尾「支持 NPOFile」改連站內 `/support`（原本 LK-289 連外部網址 `SUPPORT_URL`，拿掉這個設定）。
- 金鑰 `PORTALY_API_KEY`、`PORTALY_CALLBACK_SECRET` 放後端環境變數，沒設時贊助頁顯示「贊助功能尚未開放」。
- 欄位權限：贊助者 Email、方案、金額、狀態、時間是新資料，原本不存在 → 做完只有管理員（後台）看得到；不進任何公開 API、匯出、sitemap、MCP。前台不顯示任何贊助數字或名單。

## 條件確認

| 條件（含分母） | 符合 | 擋掉 | 狀態 | 回答日 |
|---|---|---|---|---|
| 「管理我的每月贊助」寄信：全站每天最多 20 封、同一 Email 10 分鐘內只寄一次，超過就不寄但畫面照樣回同一句（分母：新功能，0 筆） | 查不到：新功能，prod 尚無贊助紀錄 | 查不到：新功能，prod 尚無贊助紀錄 | 已確認 | 2026-12-17 |
| 贊助者 Email 在最後一筆付款後 2 年自動刪除（分母：新功能，0 筆） | 查不到：新功能，prod 尚無贊助紀錄 | 查不到：新功能，prod 尚無贊助紀錄 | 已確認 | 2026-12-17 |
| 測試金鑰產生的通知照樣記錄但標「測試」，後台預設只列正式的（分母：新功能，0 筆） | 查不到：新功能，prod 尚無贊助紀錄 | 查不到：新功能，prod 尚無贊助紀錄 | 已確認 | 2026-12-17 |

## 這次可能會弄壞什麼

- W1 頁尾「支持 NPOFile」按鈕（每一頁都有）
- W2 隱私權頁
- W3 `/api/*` 的限次（新加的 API 也吃全站限次）
- W4 sitemap 與 llms.txt

## 驗收標準

- [x] W1 任一頁頁尾按「支持 NPOFile」進到 `/support`，手機 375px 也看得到、點得到
- [x] W2 隱私權頁有「贊助」一項，寫清楚存什麼、誰看得到、存多久
- [x] W3 既有回報表單、留言照常送出（限次沒被新 API 影響）
- [x] W4 sitemap 有 `/support`，`/support/thanks` 不進 sitemap
- [x] 贊助頁方案按下去會導到 Portaly 結帳頁，金額正確（2026-12-17 本機實按資料守護者 200）
- [x] 四個方案各自對到 Portaly 方案編號與金額；舊代號 server／custom 送來回 400
- [x] 測試金鑰時頁首出現測試模式提示；正式金鑰時不出現（status API 測試）
- [x] 驗簽通過技能附的正式簽章向量（正向、反向、拒收案例全過）；錯簽章、過期時間戳、事件名不符都回 401／400 且不寫資料
- [x] 同一則通知重送兩次只記一筆
- [ ] 正式站用測試金鑰付一筆單次、一筆每月，後台紀錄變「完成」
- [ ] 管理表單：有每月贊助的 Email 收到管理連結、點得進 Portaly 管理頁；沒贊助的 Email 畫面回同一句、不寄信

## 邊界（明確不做什麼）

- 不公開贊助總額、人次、名單。
- 不做年繳、折扣碼、推薦分潤。
- 不接 Portaly 退款 API（要退款在 Portaly 後台處理）。
- 不換正式金鑰（要等金流審核＋付費會員，由使用者自己換）。

## 開發備註（/dev 填寫）

- 規劃：Opus 規劃模式核准（2026-12-12）。新 app `server/sponsor/`（自己的 migration），驗簽搬技能 portaly-payment 0.20.0 的 `scripts/sign_callback.py`。
- 實作：`server/sponsor/`（plans、portaly、signature、callbacks、views、admin、prune_sponsors＋migration 0001）；前台 `web/app/support/`、`components/sponsor-plans.tsx`、`components/sponsor-manage-form.tsx`。頁尾改連站內 `/support`，拿掉 LK-289 的 `SUPPORT_URL` 與 `NEXT_PUBLIC_SUPPORT_URL`。`community/claims._admin_notify_quota` 加 `limit` 參數（沒給照舊用 `ADMIN_NOTIFY_PER_DAY`）。每日 05:30 排程加 `prune_sponsors`。
- 付款通知是純 Django view（`csrf_exempt`），不經 DRF 的全站限次：Portaly 重送不能被限次擋掉；防護靠驗簽＋時間戳＋去重。
- 測試（2026-12-12）：`manage.py test sponsor community` 238 個全過；技能 `check_callback_vectors.mjs --runtime node,webcrypto` 全過（`--runtime python` 在 Windows 叫 `python3` 會跑到 Microsoft Store 的捷徑，改由 Django 測試逐筆跑同一份向量：7 組正向＋每組 5 個反向＋6 個拒收案例）。`npm run lint`、`npm run build` 通過。

## 走查紀錄（2026-12-12，本機工作區 build，測試金鑰）

走查（HTML 檢查）W1 頁尾「支持 NPOFile」（另由 Claude 在瀏覽器截圖看過版面，不是真人）：桌機 1280 與手機 375 都在頁尾，連到站內 `/support`、不另開分頁。
走查（HTML 檢查）W2 隱私權頁：〈收集哪些資料〉多「贊助」一列（存什麼、誰看得到、存 2 年），〈會交給誰〉多 Portaly；更新日改 12 月 12 日。
走查（HTTP 腳本）W3 限次：新的 checkout／manage 各有自己的限次（10／小時、5／小時），付款通知不吃限次；`community` 既有測試（回報、留言、認領）全過。
走查（HTML 檢查）W4 sitemap 有 `/support`、沒有 `/support/thanks`（謝謝頁 `noindex`）；llms.txt 有贊助頁一行。
- 贊助頁：單次 100、每月 100、自訂 300 各按一次，都導到 Portaly 測試結帳頁，金額與方案圖正確；本機資料庫有對應紀錄（mode=test、status=created）。自訂 30 時範圍字變紅、按鈕不能按。
- 管理表單：沒贊助的 Email 送出回「如果這個 Email 有每月贊助，管理連結已寄出…」，沒寄信。
- 付款通知：沒標頭回 400、錯簽章回 401（經前台 `/api` 轉址實測）。
- 付款完成通知（2026-12-12 本機）：用 .env 的真通知密鑰照 Portaly v1 格式簽一則每月方案的 checkout.completed，經前台 /api 轉址送進本機 → 回 200，紀錄變 completed／active、存到 Email 與付款時間；同一則重送只記 1 筆。下次扣款日要等第一次續扣通知才有（Portaly 的完成通知不帶這欄）。Claude 不能在 Portaly 結帳頁代填測試卡，本機的通知網址 Portaly 也連不到，所以真的從 Portaly 打進來要上 prod 後測。
- 方案圖（2026-12-12）：Portaly 結帳頁圖框高 215px、寬 302～631px，改成 3:1 寬版重新上傳；素材與畫圖腳本在 donorhelps/brand/portaly-plans/（舊正方形在 square/）。
- 還沒驗（要上 prod 後用測試卡付款）：完成通知把紀錄改成「完成」、管理連結實際寄到信箱。付款通知是 Portaly 伺服器直接打進來，若測試付款完成但紀錄沒變「完成」，先查 Cloudflare 安全事件裡 `/api/sponsor/portaly/callback` 有沒有被機器人防護擋下，需要時加略過規則。

## 2026-12-17 改版（方案跟傳送門一致）

- Portaly：用 API 改名／新建／封存方案（測試與正式共用），四張新方案圖（`donorhelps/brand/portaly-plans/v2/`，腳本 `make_plan_images_v2.py`）已上傳；每個方案加服務條款（贊助非購買、付款後不退款、重複付款來信）。
- 程式：`server/sponsor/plans.py` 四方案、拿掉自訂金額；`views.sponsor_status` 新端點；0001 migration 的方案選項直接改（prod 從未套用過 sponsor app、0 筆紀錄）。前台 `components/sponsor-plans.tsx` 四卡＋權益、`components/sponsor-test-notice.tsx`、`app/support/page.tsx` 補〈退款與聯絡〉。
- 測試：`manage.py test sponsor` 35 個全過；`npm run lint`、`npm run build` 通過。
- 走查（本機 build＋測試金鑰，Claude 用瀏覽器看，不是真人）：W1 桌機 1280 四欄、手機 375 單欄不破版（scrollWidth＝375）；頁首測試模式提示出現；按「贊助 200 元」導到 Portaly 測試結帳頁，顯示資料守護者 NT$200、測試模式、要勾服務條款。
- 2026-12-18：正式站上線後第一次建結帳 ReadTimeout（8 秒）回 502，之後約 1.3 秒；使用者決定把 Portaly 呼叫逾時放寬到 20 秒（gunicorn、nginx 皆 60 秒）。同日已送出 Portaly Payment 金流審核（服務網址 npofile.com/support）。
- 2026-12-22 LK-312：使用者決定不升級 Portaly 頂級（Payment 網站串接只有頂級能用），贊助頁改導到 Portaly 傳送門贊助頁，每月方案與「管理每月贊助」拿掉，正式機拿掉 Portaly 金鑰；本票的網站結帳與付款通知程式保留但不啟用。
