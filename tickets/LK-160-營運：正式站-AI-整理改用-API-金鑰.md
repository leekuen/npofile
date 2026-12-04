---
id: LK-160
title: 營運：正式站 AI 整理改用 API 金鑰
status: 開發中        # 待開發 | 開發中 | 完成 | 作廢
roles: [管理員]
owner: claude-LK-160
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-01
updated: 2026-12-02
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

## 數字口徑

不適用：費用估算只寫在票裡給管理員決定上限，網站上不新增也不改任何數字。

## 這次可能會弄壞什麼

- W1 組織理念 AI 整理（orgsite_mission，LK-97 只顯示 AI 整理過的）
- W2 AI 讀財報（financials）
- W3 其他 `claude -p` 使用點（開發時 `git grep` 列全）

## 驗收標準

- [x] 費用估算給使用者並取得同意（使用者 2026-12-02 派工時：「所有需要確認的部分依循你的建議直接繼續執行」→ 照建議上限）
- [ ] W1 組織介紹用 API 金鑰跑一筆成功（金鑰由使用者貼進 prod，看換金鑰隔天的紀錄）
- [ ] W2 財報讀數字用 API 金鑰跑一筆成功（同上）
- [ ] W3 企業夥伴／新聞捐贈／銀行捐贈頁的 `claude -p` 用 API 金鑰跑一筆成功（同上）
- [ ] prod 換金鑰後隔天夜間 AI 步驟成功、Console 看得到用量

## 邊界（明確不做什麼）

- 不換模型、不改提示詞。
- 金鑰由使用者本人建立與貼上，agent 不經手。

## 開發備註（/dev 填寫）

- 稽核證據：`docs/SPEC.md` 239 行、`.env.example` 56 行、`compose.yaml` 28-29 行。

### 呼叫點盤點（2026-12-02，`git grep "claude -p\|anthropic"`）

| 呼叫點 | 排程 | 讀法 | 模型 | 每次上限 | 改之前只設 API 金鑰時 |
|---|---|---|---|---|---|
| W2 官網財報 PDF（`orgsite_targets.extractor`） | 每晚 02:30 | API（SDK）優先，否則 `claude -p` | Opus 5.5 | `FINANCIAL_EXTRACT_MAX_PER_RUN`=10 | 可用，但**API 版沒套上限**（一晚可讀幾百份）→ 補上 |
| W1 組織介紹（`mission_targets.summarizer`） | 週日 07:00 | API 優先，否則 `claude -p` | Haiku 5.5 | 500 家 | 可用 |
| W3 服務成果（`impact_targets.extractor`） | 週日 11:00 | API 優先，否則 `claude -p` | Opus 5.5 | 40 家 | 可用 |
| W3 企業夥伴（`partner_targets.extractor`） | 週日 13:30 | 只有 `claude -p` | Opus 5.5 | 40 家 | **跳過**（只認權杖）→ 修 |
| W3 新聞捐贈（`news.gifts.reader_from_settings`） | 每天 23:45 | 只有 `claude -p` | Haiku 5.5 | 200 則 | **跳過** → 修 |
| W3 銀行捐贈頁（`bank_targets.reader`） | crawl all | 只有 `claude -p` | Haiku 5.5 | 後台勾選的頁 | **跳過** → 修 |

- 實作：新增 `server/npofile/ai.py`（`claude_cli()`：`ANTHROPIC_API_KEY` 或 `CLAUDE_CODE_OAUTH_TOKEN` 其一有設、而且找得到 `claude` 指令才回路徑），
  六個呼叫點的 `claude -p` 分支都改用它；兩個都沒設時照舊回 None 跳過（`npofile/tests_ai.py` 逐一驗）。
  `financials.ClaudeExtractor` 加 `max_calls`，API 版也照 `FINANCIAL_EXTRACT_MAX_PER_RUN` 停（`0`＝不限，跟其他上限一致）。
- `claude -p` 在環境裡兩把都有時用 `ANTHROPIC_API_KEY`，`-p` 模式不會跳出確認（Claude Code 文件〈Authentication〉優先順序：
  `ANTHROPIC_AUTH_TOKEN` → `ANTHROPIC_API_KEY` → `apiKeyHelper` → `CLAUDE_CODE_OAUTH_TOKEN` → 訂閱登入）。財報子行程的 `cli_env()` 早已帶 `ANTHROPIC_API_KEY`。
- 不換模型、不改提示詞（邊界）。

### 條款查證（2026-12-02 讀取）

- Anthropic Consumer Terms（2025-10-08 生效）第 3 條：不得用 bot、script 等自動化方式存取服務，例外是「透過 Anthropic API 金鑰」或 Anthropic 明確允許。
  Pro／Max 屬消費者條款；API 金鑰與 Console 屬商業條款。
- Claude Code〈Legal and compliance〉：訂閱的用量額度以一般、個人使用為前提；開發「與 Claude 互動的產品或服務」應該用 Console 的 API 金鑰；
  Anthropic 可不另通知直接執行這些限制。
- 結論：用個人訂閱權杖跑公開網站的夜間自動化，條款上站不住；改 API 金鑰後，用量算在 NPOFile 專用 workspace，與個人帳號分開。
  `CLAUDE_CODE_OAUTH_TOKEN` 只留給本機開發。
- 來源：https://www.anthropic.com/legal/consumer-terms 、https://code.claude.com/docs/en/legal-and-compliance 、https://code.claude.com/docs/en/authentication

### 費用估算（prod 最近 30 天；正式機 11-27 才搬到 Docker，實際有資料的是 11-28～12-02）

價格（https://platform.claude.com/docs/en/about-claude/pricing ，2026-12-02）：Opus 5.5 輸入 $4／輸出 $20、Haiku 5.5 $0.10／$0.50（每百萬 token）。
實測一筆組織介紹（prod scheduler 跑 `claude -p`，Haiku）：Claude Code 本身約 4.4k token 開銷＋1.5k 輸出 = **$0.0016**。

| 項目 | 最近 30 天實際筆數 | 每筆估 | 上限全用滿的月費 | 估計月費（積壓消化期 → 之後） |
|---|---|---|---|---|
| 財報 PDF（Opus 讀 PDF，約 15 頁） | 85 份（5 天，含手動重跑） | ≈ $0.18 | 10 份 × 30 晚 ≈ **$54** | $30～54 → 約 $10 |
| 組織介紹（Haiku） | 1,422 家 | ≈ $0.0016 | 500 × 4.3 週 ≈ $3.5 | $2 → < $1 |
| 服務成果（Opus，網頁文字） | 39 家 | ≈ $0.12 | 40 × 4.3 ≈ $21 | $5 → $2 |
| 企業夥伴（Opus，`claude -p`） | 0（還沒跑過） | ≈ $0.18 | 40 × 4.3 ≈ $31 | 首月最多 $31 → $5 |
| 新聞捐贈、銀行捐贈頁（Haiku） | 0 則、4 家 | < $0.01 | ≈ $1 | < $1 |
| **合計** | | | **≈ $110** | **首月約 $40～90 → 之後約 $15～20** |

- 建議 Console：開 `npofile` 專用 workspace，**每月上限 $60**、開 Email 通知；Billing 先儲值 $20 並開自動儲值。
  到上限時 API 回錯、各呼叫點照「沒讀到」跳過，下次照常接著讀，不影響其他抓取。
- 首月偏高是積壓：財報還有很多份沒讀過；想再壓低就把 prod `.env` 的 `FINANCIAL_EXTRACT_MAX_PER_RUN` 改 5（財報那列減半）。
- Max 方案每月附的 $100 API 額度不能用在 Claude Code（`claude -p`），只能抵直接打 API 的財報／介紹／成果；不另外設計。

### 走查

⚠️ 走查未完成
· 沒走的是：W1 組織介紹、W2 財報讀數字、W3 企業夥伴／新聞捐贈／銀行捐贈頁（用 API 金鑰實跑）
· 為什麼：  API 金鑰由使用者本人建立、agent 不經手；本機沒有金鑰也沒裝 Claude Code。程式路徑已用假用戶端單元測試逐一驗過（`npofile/tests_ai.py`、`crawler/tests/test_orgsite.py`）
· 誰該補走：使用者把金鑰貼進 prod `.env` 後的隔天，agent 看 prod 夜間紀錄（orgsite 執行紀錄的財報 AI 筆數、週日 mission／impact／partners、23:45 newsgifts）與 Console Usage
