---
id: LK-160
title: 營運：正式站 AI 整理改用 API 金鑰
status: 待開發        # 待開發 | 開發中 | 完成 | 作廢
roles: [管理員]
owner:
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-01
updated: 2026-12-01
---

## 目的（要解決什麼問題）

`docs/SPEC.md`（約 239 行）與 `.env.example` 寫明：正式站的 AI 整理（組織理念摘要、財報讀取等 `claude -p` 呼叫）用 `CLAUDE_CODE_OAUTH_TOKEN`，也就是使用者個人 Claude 訂閱的登入權杖。
用個人訂閱驅動一個公開網站的自動化服務，**可能不符合 Anthropic 消費者方案的使用條款**（開發時先查最新條款確認），風險是帳號被限制或停權——連帶使用者自己日常用的 Claude 也受影響；而且這個做法寫在公開 repo 裡。
改用 `ANTHROPIC_API_KEY`（照用量付費）是給服務用的正規方式，也讓費用與個人帳號分開。

## 使用角色與情境

- 管理員（使用者本人）：在 Anthropic Console 建一把只給 NPOFile 用的 API 金鑰、設每月花費上限，填進 prod `.env`；AI 整理照常。

## 逼問紀錄

- 問：上線前要不要做資安與對外風險檢查並開票／答：使用者 2026-12-01「確認目前頁面會不會有資安風險，或任何不利我的部分，檢查出來後開票解決」／因此：開本票；做法由 agent 依稽核結果決定（使用者偏好 agent 自己判斷），條件仍逐條列給他勾。
- 問：在哪一頁、給誰用／答（agent 依稽核判斷）：不在頁面上，是正式主機的 AI 呼叫設定／因此：程式只需確認 API key 路徑可用，主要是設定與費用估算。

## 需求細節

- 盤點所有 `claude -p` 與 Anthropic SDK 呼叫點，確認都能用 `ANTHROPIC_API_KEY` 執行。
- 估每月費用：用 prod 最近 30 天 AI 呼叫次數 × 平均 token，列給使用者決定（含建議的 Console 每月上限）。
- 使用者填好金鑰後，prod `.env` 移除 `CLAUDE_CODE_OAUTH_TOKEN`；SPEC、`.env.example`、deploy 文件改寫成以 API 金鑰為主。
- 程式在兩者都沒設時照現在跳過 AI 步驟。
- 欄位權限：不涉及。

## 條件確認

不適用：不改哪些資料會被整理或顯示，只換驗證方式。

## 這次可能會弄壞什麼

- W1 組織理念 AI 整理（orgsite_mission，LK-97 只顯示 AI 整理過的）
- W2 AI 讀財報（financials）
- W3 其他 `claude -p` 使用點（開發時 `git grep` 列全）

## 驗收標準

- [ ] 費用估算給使用者並取得同意
- [ ] W1–W3 用 API 金鑰在本機各跑一筆成功
- [ ] prod 換金鑰後隔天夜間 AI 步驟成功、Console 看得到用量

## 邊界（明確不做什麼）

- 不換模型、不改提示詞。
- 金鑰由使用者本人建立與貼上，agent 不經手。

## 開發備註（/dev 填寫）

- 稽核證據：`docs/SPEC.md` 239 行、`.env.example` 56 行、`compose.yaml` 28-29 行。
