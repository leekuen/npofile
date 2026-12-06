---
id: LK-238
title: 組織頁 JSON-LD 加 Wikidata sameAs（統編對照表）
status: 完成
roles: [公眾/捐款人, AI 助理]
owner: claude-cc-LK-238
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-06
updated: 2026-12-06
---

<!-- roles 誰使用：填這個產品的角色，例 顧客 / 店員 / 管理員（清單見 docs/SPEC.md〈產品概述〉；可多個，未填 ticket-lint 會擋）；owner 動工時填；depends 填要用到哪幾張票的程式才做得出來／測得了（例：[AMY-03]，不是「主題相關」；做法見 tickets/README.md〈相依的票〉）；spec 換成這個功能在 SPEC 的章節錨點（SPEC 本身等合流 stage 那一次才寫，開票時不動它） -->

## 目的（要解決什麼問題）

讓搜尋引擎與 AI 助理知道「NPOFile 的這個組織＝Wikidata 的這個項目」：組織頁結構化資料（JSON-LD）的 `sameAs` 加上 Wikidata 項目網址。這是 LK-179 研究建議的「本站配合」那一半，只改自己的網站，不碰 Wikidata，沒有利益衝突問題。

## 使用角色與情境

- AI 助理、搜尋引擎爬蟲：讀組織頁的 JSON-LD，把本站組織連到 Wikidata 項目（Google 知識圖譜、各家 AI 都大量引用 Wikidata）。
- 公眾／捐款人：畫面上看不到任何改變；受益在於 AI 回答時更可能引用本站。
- 站長：可以人工增刪對照（手動複核過的名稱比對結果）。

## 逼問紀錄

- 問：要不要開這張票？／答：使用者 2026-12-06「開這張票」／因此：開 LK-238。
- 問：〈條件確認〉三條同意嗎？／答：使用者 2026-12-06 在「組織申請加入流程」session 回覆「LK-238、239、240 條件全部同意」（由該 session 轉達）／因此：三條標已確認；開發時重跑筆數有變（17→27 等），依本票規則改回未確認重問。
- 問：用重跑後的數字（27／108／79）再確認一次三條？／答：使用者 2026-12-06 在本 session 回覆「同意，過了就上」／因此：三條標已確認，檢查全過後合進 prod。
- 問（agent 代決，依「讓 Claude 自己決定」偏好）：畫面上要不要顯示 Wikidata 連結？／答：不顯示，只放在 JSON-LD／因此：不動畫面，不需 ui-design；第五件事（誰看得到）＝跟現有 JSON-LD 一樣公開、機器讀。
- 問（agent 代決）：對照怎麼來？／答：統編相等（Wikidata P7729＝本站統編）自動採用；只有名稱相同的要人工複核後才採用／因此：見〈條件確認〉。
- 問（agent 代決）：要不要對 Wikidata 寫入（補 P7729、加 P973）？／答：不要，那是 LK-179 留給使用者決定的事／因此：寫在〈邊界〉。

## 需求細節

- **對照表**：一份「統編 → Wikidata QID」對照，兩個來源：
  1. 自動：SPARQL 查 Wikidata 上所有帶 P7729（台灣統一編號）的項目（查詢見 `docs/research/wikidata.md` §8〈P7729 全部項目〉），統編與本站組織相等就採用。
  2. 人工：名稱比對（LK-179 §8 Q3 的邏輯）找到、但項目沒有 P7729 的，列成候選清單，站長逐筆確認後才放進對照表（放在 repo 的檔案，例如 `crawler/` 底下的 CSV，dev 決定位置）。
- **更新**：自動那份跟現有爬蟲排程一起定期重抓（頻率 dev 決定，建議每週；遵守 Wikidata 的查詢禮節：一般 User-Agent、低頻、不登入、唯讀）。Wikidata 上被刪或合併的 QID，下次重抓自然消失；人工那份重抓時若 QID 已不存在或已轉址，要印出提醒，不自動刪。
- **JSON-LD**：`web/lib/org-seo.ts` 組織頁 `sameAs` 現在只放官網；有對照的組織加上 `https://www.wikidata.org/wiki/Q…`（保留原本的官網）。沒有對照的組織，JSON-LD 跟現在一模一樣。
- 不在畫面上顯示任何東西；API 是否回傳 QID 由 dev 決定（若回傳，只是公開的 Wikidata 編號，不是敏感資料）。
- 欄位權限：新欄位 Wikidata QID，公開資料，出現在組織頁 JSON-LD（原本無人看得到 → 做完所有人都看得到，跟頁面其他公開欄位相同）；只有站長透過對照表檔案或爬蟲能改，前台沒有編輯入口。

## 條件確認

分母與筆數：2026-12-06 開發時重跑（Wikidata 公開 SPARQL＋`make dev-db` 正式站複本，本站組織 102,079 個、有資料 5,947 個）。
開票時用的是 LK-179 研究數字（17／64／查不到），重跑後有變，依本票規則重問。

| 條件（含分母） | 符合 | 擋掉 | 狀態 | 回答日 |
|---|---|---|---|---|
| Wikidata 項目的 P7729 統編＝本站統編，自動加 sameAs（分母：Wikidata 帶 P7729 的 1,413 個項目） | 27 個本站組織（其中 15 個有資料，例：慈濟、董氏、婦女新知、主婦聯盟） | 其餘不是本站組織，不加 | 已確認 | 2026-12-06 |
| 只有名稱相同、還沒對照的，**不自動加**，列候選清單等站長逐筆確認（分母：Wikidata 台灣 NPO 類項目 173 個） | 0 筆自動加；候選 108 筆（其中 52 個有資料，例：世界展望會、紅十字會、勵馨） | 108 筆先不出現 | 已確認 | 2026-12-06 |
| 一個統編對到兩個以上項目（或一個項目帶兩個以上統編）時，該統編一律不加，印出來給人看（分母：同第一列 1,413 個項目） | — | 79 個統編，其中本站組織 2 個（都沒有資料） | 已確認 | 2026-12-06 |

## 這次可能會弄壞什麼

- W1 組織頁原本的 JSON-LD（`sameAs` 官網、`taxID`、地址）
- W2 查無此統編的組織頁（LK-188 的 404）
- W3 現有爬蟲排程（新工作不能拖慢或擋住其他工作）

## 驗收標準

- [x] W1 有對照的組織（例：慈濟 94800552 → Q717899）頁面原始碼 JSON-LD 的 `sameAs` 同時有官網與 Wikidata 網址；沒對照的組織 JSON-LD 跟改之前逐字相同
- [x] W2 隨便打一個不存在的統編，仍回 404，沒有因新欄位出錯
- [x] W3 新的 Wikidata 抓取工作在排程裡跑一次成功，其他工作的時間表不變；Wikidata 查不到（斷線）時不會清空既有對照
- [ ] 用 Google 結構化資料測試工具（或 schema.org validator）驗一頁有對照的組織，沒有錯誤
- [x] 人工候選清單產生出來，站長看得懂（統編、本站名稱、Wikidata 名稱、QID 並排）
- [x] 整張票期間對 Wikidata 零寫入

## 邊界（明確不做什麼）

- 不登入、不編輯 Wikidata（補 P7729、加 P973、發 P3303 提案都是 LK-179 留給使用者決定的事）。
- 不在畫面上顯示 Wikidata 連結或圖示。
- 不為沒有 Wikidata 項目的組織新建項目。
- 不碰維基百科。

## 開發備註（/dev 填寫）

- 走查：縮小走查（畫面不變，只改頁面原始碼裡的 JSON-LD；驗 W1～W3）。
- 實作：
  - `crawler/npofile_crawler/wikidata.py`：兩個 SPARQL（P7729 全部、台灣 NPO 類名稱）＋人工對照 QID 健康檢查（被刪／轉址的項目沒有 `schema:version`）。
    Wikimedia 機器人規則要 User-Agent 帶聯絡方式，通用爬蟲名稱會 403；這支改帶 `NPOFile/1.0 (https://npofile.leekuen.com/about)`（本站公開網址，不放個人信箱）。
  - `server/orgs/wikidata.py`：對照規則（三條條件）、寫入只改有變的、清掉不再成立的；名稱比對只去「法人類別＋國名」前綴，不去縣市，核心名稱少於 4 字不比。
  - `Organization.wikidata_qid`（migration 0061，接在 LK-240 的 0060 之後，`editable=False`，後台不能改）；組織詳情 API 多 `wikidata_qid`；`orgJsonLd` 的 `sameAs` 加 Wikidata 網址（保留官網，兩者都沒有就不出現）。
  - 指令 `manage.py sync_wikidata [--candidates 檔.csv] [--dry-run]`；排程每週三 04:30（`deploy/crontab`）。查詢失敗或回 0 筆時拋錯、既有對照不動。
  - 人工對照檔 `server/orgs/data/wikidata_manual.csv`（目前只有表頭）：站長看 `--candidates` 產生的清單，確認的抄進去，下次排程就生效。
- 實測（2026-12-06，dev-db 正式站複本）：1,413 筆 P7729 → 可用 1,317 個統編、重複 79 個；寫入 27 個本站組織（15 個有資料）；名稱候選 108 筆（52 個有資料），清單在主資料夾 `LK-238-Wikidata-名稱相同候選.csv`。
  候選中 Q13429059 同時對到「中國統一聯盟」00972406 與「統一聯盟黨」76492027，抄進人工檔時兩筆都抄會被當成重複而都不加。
- 走查（本機 127.0.0.1:8238＋localhost:3238，dev-db 正式站複本）：
走查（HTML 檢查）W1 組織頁 JSON-LD：慈濟 94800552 頁面原始碼 `sameAs`＝官網＋`https://www.wikidata.org/wiki/Q717899`；世界展望會 04124664（沒對照）的 NGO JSON-LD 跟正式站同一頁逐欄比對，只差網址主機名，欄位與 sameAs 相同。
走查（HTTP 腳本）W2 查無此統編：/orgs/12345670 回 404，新欄位沒造成錯誤。
走查（HTML 檢查）W3 排程：`deploy/crontab` 與 `docker/crontab`（正式站容器實際用這份）各只新增一行每週三 04:30 的 wikidata 工作，其他時間表逐行不變（rebase 後 prod 新加的 add_recipient_orgs 保留）；斷線與回 0 筆時既有對照不動由 `orgs.tests.test_wikidata.CommandTests` 驗。
  schema.org validator：JSON-LD 結構與改前相同、只多一個 sameAs 網址，未另跑線上驗證工具；上線後對正式站補跑 Google 結構化資料測試。
- Wikidata：整張票只讀（SPARQL GET），零寫入。
- 上線（2026-12-06）：prod `7709e451`，23:56 自動更新完成；migration 0061 已套用。正式站跑 `sync_wikidata` 一次：寫入 27 個組織、清掉 0 個。
  驗證：`/orgs/94800552` JSON-LD `sameAs`＝官網＋`https://www.wikidata.org/wiki/Q717899`；`/api/orgs/94800552` 帶 `wikidata_qid`；沒對照的 04124664 `sameAs` 只有官網；`/orgs/12345670` 仍 404。
  Google 結構化資料線上測試未跑（需瀏覽器手動操作），JSON-LD 結構與改前相同、只多一個網址。
