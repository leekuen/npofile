---
id: LK-103
title: 理念爬蟲不刪主文裡的 header
status: 完成
roles: [捐款人]
owner: claude-cc-LK-103
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-11-30
updated: 2026-11-30
---

## 目的（要解決什麼問題）

組織官網把「宗旨」整段寫在主文的 `<header>` 裡時，理念爬蟲會連同頁首一起刪掉，組織頁的理念就是空的。

## 使用角色與情境

- 捐款人在電腦或手機打開組織頁，想知道這個組織在做什麼；例：財團法人新北市四二四教育基金會（67777297）官網有「緣起&宗旨」頁，組織頁卻沒有理念。

## 逼問紀錄

- 問：四二四教育基金會怎麼沒有東西？／答（查證）：衛福部 0 筆活動、實募全 0；官網沒有財報年報；只有理念是我們漏抓／因此：只修理念爬蟲，其他照實呈現。
- 問：要不要開票修？／答：「開票修」（2026-11-30）／因此：開 LK-103。

## 需求細節

- `orgsite_mission` 抽宗旨時，頁首的 `<header>` 照舊刪；放在 `<main>`／`<article>` 裡的 `<header>` 保留，裡面的文字照一般規則找宗旨。
- 不改哪些組織會被找、不改 Claude 整理與顯示規則（LK-97：只顯示 Claude 整理過或管理員鎖定的）。
- 生效時機：每週日的 `orgsite_mission`；原文雜湊變了才會重送整理。
- 欄位權限：不涉及。

## 條件確認

不適用：修正抽取錯誤，沒有新增出現／隱藏資料的門檻。抽樣本機資料庫 120 個組織官網（能連上 73 個），新舊抽法的結果 0 個不同，影響只限把宗旨寫在主文 `<header>` 的網站。

## 這次可能會弄壞什麼

- W1 其他組織官網原本抽得到的宗旨，改抽到主文 `<header>` 裡的標題或引言。

## 驗收標準

- [x] 424.org.tw 抽到「財團法人四二四教育基金會（以下簡稱本會），前身為……」那段，來源頁 /zh_TW/pages/6。
- [x] W1 抽樣 73 個官網新舊結果相同（0 個不同）；爬蟲 375 個測試全過。
- [x] prod 下次 `orgsite_mission` 後（或對 67777297 單獨跑 `crawl orgsite_mission --ubn 67777297`），/orgs/67777297 出現理念。

## 邊界（明確不做什麼）

- 不抓官網的講座／活動公告、不抓 Facebook。
- 不處理衛福部 115 年「目標 2,714,000、實募 0、無活動」的來源怪處。

## 開發備註（/dev 填寫）

- `crawler/npofile_crawler/mission.py`：`DROP_TAGS` 拿掉 `header`，改成只刪不在 `main`／`article` 裡的 `<header>`；測試 `test_mission_inside_content_header`。
- 走查（HTTP 腳本）W1 抽樣本機 DB 120 個官網（seed 103），實際抓頁比對新舊 `extract`：能連上 73 個，結果不同 0 個；424.org.tw 用 `discover` 實抓得到 pages/6 的宗旨。
- 上線：prod 9f3b2e3（2026-11-30 21:29 自動更新完成，prod CI 綠）。對 67777297 跑 `crawl orgsite_mission --ubn 67777297`：抓到 1、上架 1；/api/orgs/67777297 的 mission 來源 https://424.org.tw/zh_TW/pages/6、summary_method=claude。
