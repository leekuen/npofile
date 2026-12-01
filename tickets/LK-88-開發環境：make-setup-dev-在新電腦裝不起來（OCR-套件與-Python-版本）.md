---
id: LK-88
title: 開發環境：make setup-dev 在新電腦裝不起來（OCR 套件與 Python 版本）
status: 完成
roles: [管理員／編輯]
owner: claude-cc-LK-88
depends: []
spec: docs/SPEC.md#4-非功能事項
created: 2026-11-30
updated: 2026-12-01
---

## 目的（要解決什麼問題）

在新電腦、或開新工作區第一次跑 `make setup-dev`，後端套件會裝到一半失敗，後面的資料庫與前台套件全部沒裝，只能手動一個一個補（LK-85 開發時踩到）。這張票讓 `make setup-dev` 在這台 Windows 電腦上一次跑完，掃描檔辨識（OCR）在正式機照常運作。

## 使用角色與情境

- 管理員／編輯（也是開發者）：在 Windows 電腦開新工作區（`make worktree` 之後）跑 `make setup-dev`，預期一次裝好後端、資料庫、前台。
- 正式機的爬蟲（Docker，Python 3.12）：讀掃描檔財報要用 OCR，不能因為這次修改而失效。

## 逼問紀錄

- 問：要不要問案主怎麼修？／答：案主偏好 agent 自己判斷，這是開發環境問題、不改網站行為／因此：做法由開發者依下面的原因決定，只要達到驗收標準。
- 查到的原因（2026-11-30，LK-85 工作區實測）：
  - `crawler/pyproject.toml` 要求 `rapidocr-onnxruntime>=1.3`，PyPI 上 1.3 以後的版本只提供 Python 3.12（含）以前用的檔案；這台電腦的 `python` 是 3.14（另裝 3.13，沒有 3.12），pip 找不到能裝的版本，整個 `pip install -r requirements.txt` 失敗。
  - `setup-dev` 用的是 PATH 上的 `python`（3.14），跟主目錄舊的 venv（3.13）也不一樣。
  - 主目錄舊的 venv 其實也沒裝 rapidocr（是在加這個套件以前建的），所以本機一直是「沒有 OCR」在跑，測試照樣通過；OCR 在程式裡是用到才載入（`crawler/npofile_crawler/twnpos.py`）。
  - 正式機 Docker 是 `python:3.12-slim`，裝得起來，不受影響。

## 需求細節

- `make setup-dev` 在這台 Windows（Python 3.13／3.14、沒有 3.12）上從頭跑到完：後端套件、資料庫（`dev-db`、`migrate`）、前台 `npm ci` 都做完。
- 裝不起 OCR 套件的 Python 版本上，其他套件照裝、不中斷；沒有 OCR 時，讀掃描檔的地方要照現在的行為跳過或標示（不能整個爬蟲壞掉），並在 setup 結束時印一行白話提示「這台電腦沒裝 OCR，掃描檔財報不會被讀」。
- 建 venv 時選一個裝得起所有必要套件的 Python 版本（例：Windows 用 `py` 啟動器挑），找不到就停下來、講清楚要裝哪一版。
- 正式機（Docker，Python 3.12）照舊裝 OCR，掃描檔辨識不變。
- 欄位權限：不涉及（只改開發環境的安裝流程與套件宣告，不改網站上誰看得到什麼）。

## 條件確認

不適用：只改安裝流程與套件宣告，沒有任何資料會因此出現、消失、被改或被擋。

## 這次可能會弄壞什麼

- W1 正式機爬蟲讀掃描檔財報（OCR）：Docker 映像檔裡 rapidocr 還要裝得起來、讀得到
- W2 已經建好的工作區與主目錄的 venv：不用重建也能照常跑測試
- W3 CI／`make check` 的後端與爬蟲測試

## 驗收標準

- [x] 在這台 Windows 電腦新開一個工作區，`make setup-dev` 一次跑完、結束碼 0，之後 `make test-server`、`make test-crawler` 通過
- [x] 沒裝 OCR 的電腦上，setup 結束時看得到「沒裝 OCR」的白話提示
- [x] W1 用正式機同款 Docker 映像檔（Python 3.12）建置，`import rapidocr_onnxruntime` 成功，爬蟲讀掃描檔的測試通過
- [x] W2 主目錄與一個既有工作區的 venv 不重建，`make test-server` 照常通過
- [x] W3 `make check` 的後端、爬蟲測試通過

## 邊界（明確不做什麼）

- 不換 OCR 套件、不改讀掃描檔的邏輯與準確度。
- 不改正式機的 Python 版本。
- 不處理同一次發現的另外兩件事（屬於協作框架，要另走 framework 入口）：`make walkthrough-lint`／`make confirm-lint` 在這台 Windows 的 make 上跑出 `unexpected EOF`；`make check` 裡 `git-sync-gate-test` 有十多項在這台電腦失敗。

## 開發備註（/dev 填寫）

- 做法（commit 3fafc66、後續 CI 修正 1 個）：
  - `crawler/pyproject.toml`：`rapidocr-onnxruntime>=1.3; python_version < '3.13'`。正式機 Docker（3.12）照裝；3.13 以上跳過，其他套件照裝。沒裝時 `twnpos._ocr_pages` 一載入就失敗、被 `parse_report` 原本的 `except Exception` 接住，掃描檔回空的數字（＝原本的行為，爬蟲不中斷）。
  - 新增 `scripts/setup-dev.sh`（邏輯放 bash，避開這台 make 多行 recipe 的 unexpected EOF）：`venv` 依序找 3.12 → 3.13 → 3.14（Windows 用 `py -3.X`，其他平台 `python3.X`），已有 `server/.venv` 就不重建，三個都沒有就停下並說「請安裝 Python 3.12」；`ocr-hint` 在最後印「這台電腦沒裝 OCR，掃描檔財報不會被讀…」。
  - `Makefile` 的 `setup-dev` 改呼叫上面兩步。
  - 爬蟲測試加 `OcrInstalledTests`（沒裝 OCR 就跳過；有裝就真的把測試用 PDF 第一頁畫成圖辨識，要讀得出「捐」字）；Docker CI 加一步：映像檔裡 `import rapidocr_onnxruntime`，並單跑這個測試，被跳過也算失敗。
- 驗證（2026-11-30，這台 Windows，python=3.14、另有 3.13）：新工作區 `make setup-dev` 結束碼 0（自動挑 `py -3.13` 建 venv → 套件 → `dev-db` 從範本複製 → migrate → `npm ci` → 印出沒裝 OCR 的提示）；之後 `make test-crawler` 362 個 OK（跳過 1＝OCR 測試）、`make test-server` 482 個 OK。再跑一次 `setup-dev.sh venv` 印「已經有 server/.venv，不重建」；把可找的版本改成 3.9 模擬找不到，會停下並印要裝 3.12。
- 走查（HTTP 腳本）W1 正式機爬蟲讀掃描檔（OCR）：GitHub Actions docker 工作流程用正式機同一份 `server/Dockerfile`（python:3.12-slim）建映像檔，x86 與 ARM 兩台都 `OCR ok, Python 3.12.16`，`OcrInstalledTests` 真的跑了辨識並通過（run 46377502731）。同一次的「自動更新」步驟在 x86 失敗，是功能分支原本就有的狀況（LK-85／86／87 的分支同樣失敗、stage／prod 都通過），與本票無關。
- 走查（HTTP 腳本）W2 既有的 venv：主目錄（3.13）與 LK-85 工作區（手動建的 3.13）的 venv 都沒重建，讓它們讀這條分支的爬蟲程式跑 `manage.py test`，各 482 個 OK；主目錄 venv 跑 `make test-crawler` 362 個 OK。註：舊 venv 的爬蟲套件是指向各自那棵樹的 `crawler/`，直接拿主目錄 venv 跑這條分支會因主目錄落後而對不上 migration，那是舊 venv 本來的特性，不是這次改的。
- 走查（HTTP 腳本）W3 `make check` 的後端、爬蟲測試：`make test-crawler`、`make test-server` 在新 venv 通過（同上數字），Docker CI 裡的後端測試兩台都通過。`make check` 整串沒跑完：前面的 `git-sync-gate-test` 在這台本來就有十多項失敗（票的邊界不處理）；`scripts/ticket-lint.sh` 通過。
- 合流與上線：46e97cd 進 stage（同時 SPEC 同步、✅），合流後補修 954a07a（`setup-dev.sh` 提示行變數改 `${cmd}`，bash 3.2 會把後面的全形字讀進變數名），d74353e 隨 stage 進 prod。2026-12-01 核對五項驗收都有證據，標完成。
