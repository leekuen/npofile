---
id: LK-88
title: 開發環境：make setup-dev 在新電腦裝不起來（OCR 套件與 Python 版本）
status: 開發中
roles: [管理員／編輯]
owner: claude-cc-LK-88
depends: []
spec: docs/SPEC.md#4-非功能事項
created: 2026-11-30
updated: 2026-11-30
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

- [ ] 在這台 Windows 電腦新開一個工作區，`make setup-dev` 一次跑完、結束碼 0，之後 `make test-server`、`make test-crawler` 通過
- [ ] 沒裝 OCR 的電腦上，setup 結束時看得到「沒裝 OCR」的白話提示
- [ ] W1 用正式機同款 Docker 映像檔（Python 3.12）建置，`import rapidocr_onnxruntime` 成功，爬蟲讀掃描檔的測試通過
- [ ] W2 主目錄與一個既有工作區的 venv 不重建，`make test-server` 照常通過
- [ ] W3 `make check` 的後端、爬蟲測試通過

## 邊界（明確不做什麼）

- 不換 OCR 套件、不改讀掃描檔的邏輯與準確度。
- 不改正式機的 Python 版本。
- 不處理同一次發現的另外兩件事（屬於協作框架，要另走 framework 入口）：`make walkthrough-lint`／`make confirm-lint` 在這台 Windows 的 make 上跑出 `unexpected EOF`；`make check` 裡 `git-sync-gate-test` 有十多項在這台電腦失敗。

## 開發備註（/dev 填寫）

- 實作決策、風險、對應 commit / PR。
