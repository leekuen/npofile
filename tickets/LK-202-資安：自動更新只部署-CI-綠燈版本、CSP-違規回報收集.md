---
id: LK-202
title: 資安：自動更新只部署 CI 綠燈版本、CSP 違規回報收集
status: 開發中
roles: [維運,訪客]
owner: claude-cc-LK-202
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-04
updated: 2026-12-26
---

<!-- roles 誰使用：填這個產品的角色，例 顧客 / 店員 / 管理員（清單見 docs/SPEC.md〈產品概述〉；可多個，未填 ticket-lint 會擋）；owner 動工時填；depends 填要用到哪幾張票的程式才做得出來／測得了（例：[AMY-03]，不是「主題相關」；做法見 tickets/README.md〈相依的票〉）；spec 換成這個功能在 SPEC 的章節錨點（SPEC 本身等合流 stage 那一次才寫，開票時不動它） -->

## 目的（要解決什麼問題）

網站開始對外宣傳，補上兩個不需要案主設定的資安強化：
1. 正式機的自動更新（updater）原本只要 GitHub 上 `prod` 有新版就部署，CI 沒過的版本也會直接上線——改成只部署 CI 綠燈的版本（LK-156 驗收裡的「選做」）。
2. CSP 目前是 Report-Only，但沒有收集端點，違規只出現在訪客的瀏覽器 console，LK-153「跑一週沒有誤擋再改正式」沒有依據——加收集端點，後台看得到。

## 使用角色與情境

- 維運（案主／agent）：推 prod 後，正式機自己判斷能不能更新；在後台「CSP 違規回報」看有沒有誤擋，決定 CSP 何時改正式。
- 訪客：看不到任何畫面變化；瀏覽器在背景送違規回報（不含 IP、完整網址）。

## 逼問紀錄

- 問：要不要問案主？／答：不適用：案主 2026-12-04 交代「資安票全力開發、不用他設定的優先」，兩項都不需要金鑰或帳號，照 LK-153／LK-156 已定的方向做。／因此：直接開發。

## 需求細節

- updater：有新版時查 GitHub 那個 commit 的 check runs（公開 repo，不用金鑰）。
  全部完成且沒有失敗 → 更新；還在跑或還沒排上 → 等；有失敗／取消 → 不更新；GitHub 查不到 → 不更新、下次再試。
  新提交都沒動到 CI 會跑的路徑（從 `.github/workflows/docker.yml` 的 paths 讀）→ 不用等 CI。
  一次推好幾個 commit 時 CI 只掛在那次推的最後一個，所以沿 prod 主線往回找第一個有 CI 的，最遠到最後一個動到程式的 commit，最多查 4 個。
  `AUTO_UPDATE_REQUIRE_CI=0` 可暫時關掉。updater 映像檔加 curl（沒有時退回 busybox wget；兩者都沒有才照舊更新並在 log 說明）。
- CSP 回報：`POST /api/csp-report`，收舊格式（report-uri）與 Reporting API 兩種；CSP Report-Only 加 `report-uri`／`report-to`＋`Reporting-Endpoints` 標頭。
  只存日期、規則名稱、被擋來源（scheme＋網域，或 inline／eval／data 這類關鍵字）、頁面路徑（數字段換成 `:n`、不存查詢參數）、次數；
  不存 IP、瀏覽器資訊、完整網址。同一真實 IP 每分鐘 30 次、內容 16KB、一次最多 20 筆、一天最多 500 種組合（超過只累加既有的）；
  不是本站頁面、瀏覽器外掛來源的回報不記。後台唯讀列表；每天 05:30 清掉 90 天以前的。
- 欄位權限：CSP 回報只有管理員在後台看得到（新資料，原本不存在）；不涉及其他欄位。

## 條件確認

不適用：CSP 回報是新的資料表，prod 沒有既有資料可算筆數，也不在前台出現；updater 的判斷只決定「什麼時候部署」，不讓任何資料出現或消失。

## 這次可能會弄壞什麼

- W1 正式機自動更新：推 prod 後照常上線（CI 綠燈後）；只改票的推送不會卡住
- W2 全站頁面：多了 Reporting-Endpoints 標頭、CSP 加回報網址，首頁與組織頁照常、沒有新的 console 錯誤
- W3 瀏覽紀錄與搜尋紀錄（`/api/pv`、`/api/sq`）照常記錄；`prune_pageviews` 照常清 400 天以前的
- W4 後台「網站流量」統計頁照常

## 驗收標準

- [x] W1 CI 的「自動更新」測試步驟照常通過（測試裡關掉 CI 檢查，因為測的那次 CI 本身還在跑）
- [x] W1 prod 上線後 `docker compose logs updater` 看到等 CI 或直接更新的紀錄，新版正常上線
- [x] W2 本機 `next build && next start`：`curl -I /` 有 Reporting-Endpoints、CSP Report-Only 含 report-uri；首頁、組織頁 console 無新錯誤
- [x] W3 analytics 測試全過（含新加的 CSP 回報測試）
- [ ] W4 後台流量統計頁與「CSP 違規回報」列表打得開
- [ ] 上 prod 一週後看後台 CSP 違規回報，沒有正常功能被擋才把 LK-153 的 CSP 改正式（LK-153 驗收第 3 條）

## 邊界（明確不做什麼）

- 不把 CSP 改成正式擋（等一週回報，回到 LK-153 做）。
- 不在 updater 用 GitHub 金鑰；不做 CI 失敗通知。

## 開發備註（/dev 填寫）

- 2026-12-04 claude-cc-LK-202：
  - `docker/auto-update.sh`：`commit_ci`（check runs 計數，不靠 jq）、`ci_pathspecs`（讀 workflow 的 paths）、`ci_state`；`update_once` 在「有排程工作在跑」判斷之前先看 CI。
    實測（真 GitHub）：prod 目前 tip＝green；從 prod~1／~3／~8 更新到 prod＝green；一個失敗的 run＝red；不存在的 commit＝unknown；stage tip（只改票、沒 CI）＝none→ 走往回找。
  - `docker/updater.Dockerfile` 加 curl；`compose.yaml` 加 `AUTO_UPDATE_REQUIRE_CI`；CI 兩處跑 updater 的地方加 `AUTO_UPDATE_REQUIRE_CI=0`；`docker/README.md`〈自動更新〉補說明。
  - **上 prod 後要手動重建 updater 一次**（它不會重建自己）：`docker compose --profile autoupdate up -d --build updater`。
  - `server/analytics/csp.py`、`views.csp_report`、`CspReport`（analytics 0006）、`CspReportThrottle`（`csp` 30/min）、後台唯讀、`prune_pageviews` 清 90 天。
  - `web/next.config.ts`：Report-Only 加 `report-uri /api/csp-report; report-to csp`，加 `Reporting-Endpoints: csp="/api/csp-report"`。
- 走查（HTTP 腳本）W2 本機 `next build && next start`（API_BASE=正式站唯讀）：`curl -I /` 有 `Reporting-Endpoints: csp="/api/csp-report"`，Report-Only 結尾 `report-uri /api/csp-report; report-to csp`；`/`、`/orgs/72818419`、`/about` 都 200。
- 走查（HTML 檢查）W2 內建瀏覽器開 `/orgs/72818419`：console 沒有錯誤；故意塞 example.com iframe 會觸發 frame-src 違規（證明回報規則生效）。Chrome 的 Reporting API 是批次、由瀏覽器背景送出，頁面網路紀錄看不到，實際送達要上 prod 後在後台「CSP 違規回報」確認。
- 走查（HTTP 腳本）W3 `manage.py test analytics` 47 條全過（新增 test_csp 14 條：兩種格式、累加、外掛與外站不記、限次、每日上限、截長、清 90 天、後台列表）。
- 沒走的是：W1 正式機自動更新、W4 後台頁實機
```
⚠️ 走查未完成
· 沒走的是：W1 prod updater 等 CI 後更新、W4 prod 後台「CSP 違規回報」與流量統計頁
· 為什麼：要上 prod 才有；推 prod 要案主明確同意
· 誰該補走：上 prod 並手動重建 updater 後由 agent 看 updater log 與後台
```
- 2026-12-04 00:33 上 prod（案主「推」）：只 cherry-pick LK-202 到 prod 2dcec0f（stage 還有 LK-152／160／161 等未上 prod 的不帶）；prod CI x86＋ARM 綠燈。
  - 正式機 00:37 自動更新完成（舊 updater，不看 CI）；隨後手動 `docker compose --profile autoupdate up -d --build updater`：容器有 curl、`AUTO_UPDATE_REQUIRE_CI=1`，log「開始：每 300 秒檢查 origin/prod」。
  - 走查（HTTP 腳本）W1（部分）在 updater 容器內跑 `commit_ci`：origin＝公開 https 網址，CI 跑的當下回 pending（判斷正確）。下一次推 prod 時看 log 出現「CI 還沒跑完，等綠燈再更新」後才更新，才算 W1 走完。
  - 走查（HTTP 腳本）W2 正式站 `curl -I /` 有 `reporting-endpoints: csp="/api/csp-report"`；`POST /api/csp-report`（自測一筆，被擋來源 `https://lk202-selftest.invalid`）回 204。後台列表會看到這筆自測，90 天後自動清。
  - 附註（非 LK-202）：`makemigrations --check` 會列 community 刪 Follow／WatchEvent 等的變更，是 LK-196 刻意不寫砍表 migration（案主 2026-12-03 同意空表留著），不是漏掉。
- 走查（HTTP 腳本）W1 完成：2026-12-04 推 LK-203 到 prod，updater 00:47 記「有新版 dd0fa48，GitHub 上的 CI 還沒跑完，等綠燈再更新」，CI 00:50:57 兩個 job 都綠，00:52:38 才更新、00:52:47 完成。

### 正式站驗收（2026-12-26，claude-orca-作票）

- CSP 違規回報上線三週共 198 筆。**還不能把 LK-153 的 CSP 改成正式擋**：會被擋的有 Cloudflare 網站分析（`static.cloudflareinsights.com`，168 筆）、`connect.facebook.net`（6 筆）、連到 `www.google.com`（12 筆）、`npofile.leekuen.com`（6 筆）、Google 字型（3 筆）；要先判斷哪些是本站要用的、加進允許清單。
- 沒走的是：W4 後台兩個頁面打不打得開（要管理員登入）。
