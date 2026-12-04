---
id: LK-201
title: 流量後台加 utm 來源統計表
status: 完成
roles: [管理員]
owner: claude-cc-LK-201
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-03
updated: 2026-12-03
---

<!-- roles 誰使用：填這個產品的角色，例 顧客 / 店員 / 管理員（清單見 docs/SPEC.md〈產品概述〉；可多個，未填 ticket-lint 會擋）；owner 動工時填；depends 填要用到哪幾張票的程式才做得出來／測得了（例：[AMY-03]，不是「主題相關」；做法見 tickets/README.md〈相依的票〉）；spec 換成這個功能在 SPEC 的章節錨點（SPEC 本身等合流 stage 那一次才寫，開票時不動它） -->

## 目的（要解決什麼問題）

使用者用 IG Reels 推廣網站，每篇貼文的追蹤連結帶不同的 `utm_source`（例 `?utm_source=ig-devlog-01`）；資料庫已經存了（LK-180），但流量後台只看 `npofile-badge`，其他值都看不到，沒辦法知道每篇貼文帶來多少流量。

## 使用角色與情境

- 管理員（網站經營者本人）在電腦上開後台「網站流量」頁，切 7／30／90 天，看各篇 IG 貼文、個人主頁連結各帶來幾筆瀏覽。

## 逼問紀錄

- 不適用：需求由使用者在上一條 session 直接定好（依 `utm_source` 分組、前 15 名、排除空白、比照既有來源表與期間篩選），沒有待決的取捨。

## 需求細節

- 後台「網站流量」頁新增「utm 來源（前 15）」區塊，放在「徽章帶來」之後：依 `PageView.utm_source` 分組，列值與筆數，多到少、同數依字母，前 15 名；空白（沒帶 utm）不列。
- 期間篩選比照頁面其他表（7／30／90 天，`summary(days)` 同一個 queryset）；排除自己人、爬蟲沿用既有記錄規則。
- 附說明：IG 貼文逐篇追蹤連結、個人主頁連結、徽章的 `npofile-badge` 都會出現在這裡；只收小寫英數與 `. _ -`、最長 40 字（`clean_utm` 既有規則）。
- 欄位權限：`utm_source` 原本管理員（後台 superuser／staff 進得了 PageView admin 的人）可在 PageView 列表看到 → 做完一樣只有能進後台流量頁的人看得到；沒有開給新角色。

## 條件確認

不適用：分組與「空白不列、前 15 名」是使用者指定的需求，沒有 agent 自己加的、會讓資料出現或消失的條件。

## 這次可能會弄壞什麼

- W1 後台「網站流量」頁其他區塊（從哪裡來、AI 助理帶來、徽章帶來、訪客地區）：`summary()` 多一個鍵，既有數字不能變。

## 驗收標準

- [x] W1 「網站流量」頁其他區塊照常顯示，徽章、AI、來源的既有測試照過。
- [x] 新區塊列出 `utm_source` 前 15 名、筆數多到少，空白不列。
- [x] 切換期間時，超出期間的瀏覽不算進這張表。

## 邊界（明確不做什麼）

- 不改前台記錄方式、不改 `clean_utm` 的收值規則、不加 utm_medium／utm_campaign。
- 不做每篇貼文的趨勢圖或轉換率。

## 開發備註（/dev 填寫）

- `server/analytics/stats.py` 加 `utm_sources(qs, limit=15)`，`summary()` 回傳 `utm`；`templates/admin/analytics/dashboard.html` 加區塊。
- 測試 `server/analytics/tests/test_analytics.py`：`test_utm_sources_top15_excludes_blank`（排序、前 15、空白不列、30／90 天期間篩選）、`test_admin_dashboard_shows_utm_box`（後台頁面出現區塊與值）。`manage.py test analytics` 33 條全過。
- 走查（HTML 檢查）W1 後台「網站流量」頁：`test_admin_dashboard_shows_utm_box` 以超級管理員登入打 `/admin/analytics/pageview/?days=7`，回傳 HTML 有新區塊與 `ig-devlog-01`，「從哪裡來」「AI 助理帶來」「徽章帶來」「訪客地區」各區塊都在；`test_admin_dashboard_shows_badge_box` 徽章合計不變。版面未用瀏覽器眼看（新區塊沿用同頁 `pv-box`／`pv-table` 樣式）。
- 上 prod：2026-12-03 cherry-pick 上 `origin/prod`（f32cca6），analytics 33 條測試過，updater 23:46 自動更新完成；正式資料 30 天查得到 `ig-bio` 4 筆、`npofile-badge` 1 筆。走查（真人眼看）正式站後台「網站流量」頁的 utm 來源表：使用者 2026-12-03 看過確認沒問題。SPEC ✅。
