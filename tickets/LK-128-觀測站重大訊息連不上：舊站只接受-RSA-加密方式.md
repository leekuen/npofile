---
id: LK-128
title: 觀測站重大訊息連不上：舊站只接受 RSA 加密方式
status: 完成
roles: [管理員/維運]
owner: claude-cc-LK-128
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-01
updated: 2026-12-06
---

<!-- roles 誰使用：填這個產品的角色，例 顧客 / 店員 / 管理員（清單見 docs/SPEC.md〈產品概述〉；可多個，未填 ticket-lint 會擋）；owner 動工時填；depends 填要用到哪幾張票的程式才做得出來／測得了（例：[AMY-03]，不是「主題相關」；做法見 tickets/README.md〈相依的票〉）；spec 換成這個功能在 SPEC 的章節錨點（SPEC 本身等合流 stage 那一次才寫，開票時不動它） -->

## 目的（要解決什麼問題）

每晚 02:30 的 `crawl all` 跑到「公開資訊觀測站重大訊息（企業捐贈）」時常連不上（12-01 那一晚就是），整批爬取結束碼變 1、排程通知報失敗，也會蓋掉其他來源真正的錯誤；企業捐贈重大訊息也漏抓。

原因（2026-12-01 在正式站容器與本機實測）：觀測站舊站 `mopsov.twse.com.tw` 後面有好幾台機器，其中幾台只接受 TLS 1.2 的 RSA 金鑰交換（`AES256-GCM-SHA384`），Python 預設的加密方式清單裡沒有它，連到那幾台就 `SSLV3_ALERT_HANDSHAKE_FAILURE`；同一個網址連 9 次失敗 7 次。

## 使用角色與情境

- 管理員／維運：每天早上看排程通知與 `crawl.log`，結束碼要能真的代表「有東西壞了」。

## 逼問紀錄

- 問：要不要修？／答：使用者 2026-12-01「開票修」／因此：開這張票並直接動工。
- 問：放寬加密方式會不會影響其他網站？／答：agent 自行決定只對這一個主機放寬，其他網站維持 Python 預設；憑證照樣驗證／因此：做成「主機清單」而不是全站改設定。

## 需求細節

- 爬蟲共用的連線客戶端（`crawler/npofile_crawler/http.py` 的 `PoliteClient`）多一份「舊加密方式主機清單」，目前只有 `mopsov.twse.com.tw`。
- 連清單上的主機時，改用另一條連線：在 Python 預設之外多接受 `AES256-GCM-SHA384`、`AES128-GCM-SHA256`；憑證與主機名照樣驗證（憑證庫用 certifi，跟原本 httpx 預設一樣）。
- 其他主機（包括新站 `mops.twse.com.tw`）完全不變。
- 欄位權限：不涉及（不改畫面、不改 API、不改資料欄位）。

## 條件確認

不適用：不新增出現／消失條件，也不回填或擋資料；只是讓原本就該抓的來源連得上。

## 數字口徑

不適用：沒有新增或改變給人看的數字。

## 這次可能會弄壞什麼

- W1 其他來源的連線（`crawl all` 共用同一個客戶端）：別的網站不能因此改用舊加密方式或連不上。
- W2 夜間 `crawl all` 的觀測站段落：上線後下一晚要完成、不再出現 SSL 錯誤。

## 驗收標準

- [x] W1 測試證明只有清單上的主機走另一條連線（`crawler/tests/test_http.py`）；爬蟲全部 533 個測試通過。
- [x] 新設定仍驗證憑證與主機名（測試）。
- [x] 正式站容器用新設定連 `mopsov.twse.com.tw/mops/web/ajax_t05st02` 10 次成功 10 次（改之前 9 次失敗 7 次）。
- [ ] W2 上線後下一晚 `crawl.log`：「公開資訊觀測站重大訊息（企業捐贈）」段落顯示「完成」、沒有 SSL 錯誤；若其他來源都正常，`crawl all` 結束碼 0。

## 邊界（明確不做什麼）

- 不把整個爬蟲的加密方式放寬。
- 不改觀測站的解析與比對邏輯；不改其他來源。
- 不處理「一個來源失敗就讓 crawl all 結束碼 1」的規則（那是故意的，壞了要通知）。

## 開發備註（/dev 填寫）

- 2026-12-01 開工（claude-cc-LK-128）。走查等級：縮小走查（四題全否：沒有畫面、權限、狀態流程、金錢或不可逆動作）。
- 重現：正式站容器（OpenSSL 3.5.9）預設設定連 `mopsov.twse.com.tw` 三個網址 ×3 次，9 次中 7 次 handshake failure；`openssl s_client` 談出來的是 TLSv1.2 `AES256-GCM-SHA384`（RSA 金鑰交換，Python 預設清單沒有）。
- 本機一開始用 `ssl.create_default_context()`（系統憑證庫）會 CERTIFICATE_VERIFY_FAILED，改用 `certifi.where()` 與 httpx 預設一致後 10/10。
- 本機真跑 `fetch_mops(limit=3, since_date=2026-11-20)` 不再報錯（這段期間沒有對得上組織的捐贈公告，0 筆）。
- 走查（HTTP 腳本）W1：測試 `test_only_legacy_host_uses_legacy_client`、`test_requests_route_by_host` 證明 example.org、mops.twse.com.tw 走原連線，只有 mopsov 走新連線。
- 沒走的是：W2 正式站下一晚的觀測站段落
  · 為什麼：要部署後等 02:30 夜間排程跑過才看得到
  · 誰該補走：上線隔天由 agent 看正式站 `data/logs/crawl.log`
- 收尾（2026-12-06）：功能早已在 prod，使用者同意直接標完成；上方仍未打勾的驗收項目沒有逐項補驗，保留原狀以示未驗證。
