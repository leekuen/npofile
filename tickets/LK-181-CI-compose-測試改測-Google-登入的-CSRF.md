---
id: LK-181
title: CI compose 測試改測 Google 登入的 CSRF
status: 作廢        # 待開發 | 開發中 | 完成 | 作廢
roles: [dev]
owner: claude-lk181
depends: [LK-163]
spec: docs/SPEC.md
created: 2026-12-02
updated: 2026-12-02
---

<!-- roles 誰使用：填這個產品的角色，例 顧客 / 店員 / 管理員（清單見 docs/SPEC.md〈產品概述〉；可多個，未填 ticket-lint 會擋）；owner 動工時填；depends 填要用到哪幾張票的程式才做得出來／測得了（例：[AMY-03]，不是「主題相關」；做法見 tickets/README.md〈相依的票〉）；spec 換成這個功能在 SPEC 的章節錨點（SPEC 本身等合流 stage 那一次才寫，開票時不動它） -->

## 目的（要解決什麼問題）

LK-163 把前台密碼登入關掉（`/api/auth/login` 回 410 gone）後，`docker` workflow 的 compose 測試「登入流程的 CSRF」仍打密碼登入、找 `invalid_credentials`，stage 與 prod 的 CI 在 x86 與 ARM 都紅（例：run 46841517947、46837835389）。改成測 LK-163 之後仍需 CSRF 的登入端點。

## 使用角色與情境

- 工程師：推 stage／prod 時看 CI 綠燈判斷映像檔能上線。

## 逼問紀錄

- 不適用：CI 測試修正，不改產品行為；由 LK-177 session 發現後派工。

## 需求細節

- 步驟改名「登入流程的 CSRF（Google 登入）」，改打 `POST /api/auth/google`：
  - 帶 csrftoken＋Origin：不能是 403（CSRF 過關），回應要是 `google_disabled`（CI 沒設 GOOGLE_CLIENT_ID）或 `invalid_token`（有設時假 credential）。
  - 不帶 token：必須 403。
- 另驗密碼登入 `POST /api/auth/login` 回 410 且 code 為 `gone`（確認沒被加回來）。
- 「自動更新」步驟：CI 兩次呼叫 updater 都加 `AUTO_UPDATE_MAX_WAIT=0`。原因：scheduler 啟動就背景跑 `sync_esg --if-empty`／`run_crawl_requests`，updater 照 LK-44 設計看到排程工作在跑就延後更新，測試時快時慢地失敗（CSRF 修好後才露出來，x86 與 ARM 都碰過）。等待邏輯本身由 `docker/auto-update-test.sh` 測。
- 欄位權限：不涉及。

## 條件確認

不適用：只改 CI 測試，不影響任何資料的出現或消失。

## 這次可能會弄壞什麼

不適用：只改 `.github/workflows/docker.yml` 的一個測試步驟，不動產品程式碼。

## 驗收標準

- [ ] stage CI `docker` workflow 的 compose job 在 x86 與 ARM 都綠。
- [ ] 步驟仍會在 CSRF 失效時變紅（不帶 token 要 403；帶 token 不得 403）。

## 邊界（明確不做什麼）

- 不把密碼登入加回來；不改後端登入程式；不改 updater 正式站的等待行為（只改 CI 呼叫參數）。

## 開發備註（/dev 填寫）

- 選 `/api/auth/google`：它在 `_enforce_csrf` 之後才檢查 GOOGLE_CLIENT_ID，所以 CI 不需 Google 金鑰也能驗 CSRF。
- 作廢（2026-12-02）：與 feature/LK-163-ci 撞工，協調由它收，已合進 stage（3d5a939）。本分支的 MAX_WAIT=0 版本（499ad8b）兩架構也全綠（run 46847765766），未合 stage，留作備案。
