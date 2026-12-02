---
id: LK-163
title: 留言改用 Google 帳號登入
status: 完成
roles: [公眾／捐款人, 管理員／編輯]
owner: claude-lk163
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-01
updated: 2026-12-02
---

## 目的（要解決什麼問題）

LK-04 做的留言用「Email＋密碼」註冊，沒有寄信驗證，任何人隨手填個假 Email 就能開帳號灌留言；捐款人也要多記一組密碼。使用者 2026-12-01 指示：**留言要登入 Google 會員**。改成用 Google 帳號登入後才能留言，Email 由 Google 驗證過、捐款人不用記密碼，網站也不用保存捐款人密碼。

## 使用角色與情境

- 公眾／捐款人：在組織頁留言區按「用 Google 登入」→ Google 跳出帳號選擇 → 回到原本的組織頁，就能留言。第一次登入時確認要公開的「顯示名稱」。
- 管理員／編輯：照舊在後台審核留言；後台帳號清單看得到這個帳號是 Google 登入的；管理員自己仍用帳號密碼登入 Django 後台（不受影響）。

## 逼問紀錄

<!-- 使用者 2026-12-01 指示「留言要登入 GOOGLE 會員，開票跟我說怎麼串」；以下為 agent 代決，使用者 2026-12-01 回「條件全部同意」。 -->

- 問：入口在哪一頁、給誰用？／答：組織頁最下方的留言區（未登入時）、頁首右上角「登入」與 `/login` 頁；給要留言的捐款人／因此：不新增頁面，只換登入方式。
- 問（agent 代決）：Email＋密碼註冊還要留嗎？／答：前台不再開放 Email 註冊，`/register` 導到 `/login`；只留「用 Google 登入」。管理員的 Django 後台密碼登入不動／因此：推翻 LK-04「Email＋密碼」的做法與 LK-04 邊界「不做第三方登入」。
- 問（agent 代決）：已經用 Email 註冊的舊帳號怎麼辦？／答：Google 回傳的 Email 已驗證（`email_verified`）且跟舊帳號同一個 Email 時，自動綁到舊帳號（留言紀錄保留）；舊帳號不能再用密碼從前台登入／因此：見〈條件確認〉第 2 條。
- 問（agent 代決）：留言上顯示 Google 的真名嗎？／答：不直接顯示。第一次登入時用 Google 名字預填「顯示名稱」，捐款人可改（1～30 字）；Google 大頭貼不存、不顯示／因此：避免捐款人沒注意就把真名公開在組織頁。
- 問（agent 代決）：用哪種串法？／答：Google Identity Services 的「用 Google 登入」按鈕，前端拿到 Google 簽發的 ID token，送給後端驗證後建立登入 session（沿用 LK-04 的 Django session）；只要 `openid email profile`，不用 client secret、不用 Google 審核／因此：不加 django-allauth 這類大套件，後端只加 `google-auth` 驗證 token。
- 問：誰看得到、誰能改？／答：照下表（agent 代決，延續 LK-04 的欄位權限）。

  | 角色 | 看得到嗎 | 能改嗎 |
  |---|---|---|
  | 公眾／捐款人 | 自己的顯示名稱、Email、「Google 登入」狀態（登入後）；別人只看得到顯示名稱 | 能改自己的顯示名稱；能刪自己的留言 |
  | 非營利組織 | 跟一般訪客一樣，只看得到已核准留言的顯示名稱 | 不能 |
  | 管理員／編輯 | 帳號的顯示名稱、Email、是否 Google 登入、建立時間；看不到 Google 的 `sub` 以外的任何 Google 資料（本來就不存） | 能停用帳號、審核／刪除留言（同 LK-04） |

## 需求細節

- **前台**
  - `/login` 頁與留言區（未登入時）顯示 Google 官方樣式的「用 Google 登入」按鈕（依 Google 品牌規範，不自己畫）；按下後登入，回到原本那一頁。
  - 第一次登入：跳出「設定顯示名稱」一步（預填 Google 名字，可改，1～30 字），存好才能留言；說明「這個名字會公開顯示在留言上，Email 不會公開」。
  - 頁首右上角照舊顯示顯示名稱與登出（LK-04）。
  - `/register` 導到 `/login`；`/login` 拿掉 Email＋密碼表單。
- **後端（`server/community/`）**
  - 新增 `POST /api/auth/google`：收 ID token → 用 `google.oauth2.id_token.verify_oauth2_token` 驗簽章、`aud` 等於 `GOOGLE_CLIENT_ID`、`iss` 是 Google、未過期、`email_verified` 為真 → 依 Google `sub` 找帳號（沒有就用 Email 找舊帳號綁定，再沒有就新建）→ Django `login()`。照 LK-04 手動檢查 CSRF，並加每 IP 次數限制。
  - 新增 `GoogleAccount`（帳號 ↔ Google `sub`，`sub` 唯一）；只存 `sub` 與 Email，不存 Google 名字以外的個資、不存大頭貼、不存 Google 的 access token。
  - 前台 Email 註冊與密碼登入 API（`auth/register`、`auth/login`）關掉（回 410 或移除）；後台 `/admin/` 密碼登入不受影響。
  - 留言 API 只收「有綁 Google 帳號」的使用者（管理員除外）。
  - 設定值：`GOOGLE_CLIENT_ID`（後端 `server/.env`）、`NEXT_PUBLIC_GOOGLE_CLIENT_ID`（前端，同一個值；Client ID 本來就公開，不是密碼）；沒設時登入按鈕不顯示、留言區顯示「留言功能暫停」，不報錯。
- **欄位權限**：
  - Google `sub`：新的 → 只存在資料庫，任何 API 都不回傳；管理員後台只顯示「Google 登入：是／否」。
  - 捐款人 Email、顯示名稱：同 LK-04（Email 只有本人與管理員看得到，從不出現在公開 API）。
- **誰能改**：捐款人改自己的顯示名稱；其餘同 LK-04。

## 要使用者在 Google 那邊做的事（開工前，約 15 分鐘）

1. 到 Google Cloud Console（console.cloud.google.com）用你的 Google 帳號開一個專案，名稱例如 `npofile`。
2. 「Google Auth Platform → 品牌（OAuth 同意畫面）」：使用者類型選「外部」；應用程式名稱「非營利檔案 NPOFile」、支援 Email、標誌（`brand/` 的 O 字標）、首頁 `https://npofile.leekuen.com`、隱私權政策網址（LK-157 做好後填）；授權網域填 `leekuen.com`。
3. 「資料存取（範圍）」只留 `openid`、`email`、`profile`（都是非敏感範圍，不用送 Google 審查）。
4. 「目標對象」按「發布應用程式」改成「正式版」（測試模式只有加進名單的人能登入）。
5. 「用戶端 → 建立用戶端 → 網頁應用程式」：「已授權的 JavaScript 來源」填 `https://npofile.leekuen.com` 和 `http://localhost:3000`（本機測試用）；重新導向 URI 可以不填（這個做法不用）。
6. 把產生的「用戶端 ID」（`xxxx.apps.googleusercontent.com`）貼給 agent；**用戶端密碼不需要，也不要貼**。agent 寫進正式機 `.env` 的 `GOOGLE_CLIENT_ID`／`NEXT_PUBLIC_GOOGLE_CLIENT_ID`。

## 條件確認

| 條件（含分母） | 符合 | 擋掉 | 狀態 | 回答日 |
|---|---|---|---|---|
| 只有 Google 登入的帳號能送出留言；舊的 Email＋密碼帳號要先用同 Email 的 Google 帳號登入才能留言（分母：prod 非管理員帳號） | 查不到：本機連不到正式站資料庫（11-28 驗收時 prod 只有 1 個管理員帳號、0 則留言） | 查不到：同左 | 已確認 | 2026-12-01 |
| Google 回傳的 Email 已驗證且跟舊帳號相同時自動綁定，不另開新帳號（分母：prod 非管理員帳號） | 查不到：同上 | 查不到：同上 | 已確認 | 2026-12-01 |
| 前台不再開放 Email＋密碼註冊與登入，`/register` 導到 `/login`（分母：所有前台登入／註冊動作） | 查不到：尚未上線 | 查不到：尚未上線 | 已確認 | 2026-12-01 |

## 數字口徑

不適用：不新增任何數字。

## 這次可能會弄壞什麼

- W1 組織頁留言區與分頁（LK-04、LK-162 常見問答）：未登入／登入後兩種狀態都要正常，四個分頁照常。
- W2 頁首登入狀態（LK-04）：登入、登出、換頁都正確；手機版（<768px）頁首不跑版。
- W3 Django 後台 `/admin/`：管理員密碼登入、留言審核、帳號停用照常。
- W4 資安標頭（LK-153）：若先上線了 CSP／COOP，要放行 `https://accounts.google.com/gsi/`（script、frame、connect、style），COOP 用 `same-origin-allow-popups`，否則 Google 按鈕出不來。
- W5 其他免登入表單（LK-61 資料有誤回報、LK-106 組織貼連結、捐款回報）：照舊不用登入。

## 驗收標準

- [x] 本機用 `http://localhost:3000` 按「用 Google 登入」→ 選帳號 → 回到原組織頁，頁首顯示顯示名稱。
- [x] 第一次登入要先設定顯示名稱（預填 Google 名字、可改），之後再登入不再問。
- [x] 送出留言 → 自己看到「審核中」；未登入瀏覽器看不到；後台核准後看得到（同 LK-04）。
- [x] 後端拒絕：假的／過期的／`aud` 不是本站的 ID token、`email_verified` 為假（自動化測試，用測試金鑰簽的 token）。
- [x] 舊 Email 帳號用同 Email 的 Google 登入 → 綁到同一個帳號，不新增帳號（自動化測試）。
- [x] 公開留言 API 與 `auth/me` 以外的回應不含 Email、Google `sub`（自動化測試）。
- [x] `/register` 導到 `/login`；`auth/register`、`auth/login` 前台 API 不能用。
- [x] 沒設 `GOOGLE_CLIENT_ID` 時頁面不報錯、留言區顯示暫停說明。
- [x] W1 組織頁留言區：未登入看到 Google 按鈕、登入後能送出留言；四個分頁照常切換（手機寬度也看）。
- [x] W2 頁首：登入後顯示顯示名稱、登出後變回「登入」、換頁狀態不跑掉；手機版（<768px）頁首不跑版。
- [x] W3 Django 後台 `/admin/`：管理員密碼登入、留言審核、帳號停用照常；捐款人清單看得到「Google 登入」欄。
- [x] W4 資安標頭：LK-153 的 CSP（目前 Report-Only）放行 `https://accounts.google.com/gsi/`，登入頁 console 沒有 CSP 回報。
- [x] W5 免登入表單（資料有誤回報、組織貼連結、捐款回報）：未登入照樣送得出去。
- [x] 正式站 `https://npofile.leekuen.com` 用真的 Google 帳號登入一次（使用者本人操作，agent 不代輸入帳密）。

## 邊界（明確不做什麼）

- 不做 Facebook、LINE、Apple 登入。
- 不存 Google 大頭貼、不讀聯絡人或其他 Google 資料、不用 Google 寄信。
- 不改留言審核規則、字數與次數限制（同 LK-04）。
- 不讓組織帳號用 Google 登入認領組織（組織認領另議）。
- 不動 AGY-01 社群推薦小卡（免登入，不受這張影響）。

## 開發備註（/dev 填寫）

- 跟 AGY-01（社群推薦小卡，另一個 agent 負責）同時進行時：兩張都會動組織頁（`web/components/org-detail.tsx` 一帶；AGY-01 動頁首操作列與 `share.png` 相關路由，這張動最下方留言區與頁首登入狀態），也會跟 LK-162（常見問答，已有分支）碰同一個檔案。各自在自己的工作區開發，後合的人負責 rebase 解衝突；這張不改 AGY-01 的檔案、也不提交它還沒提交的票檔。
- 這張會新增 `community` migration；AGY-01 不動資料庫，不會撞號，但合流前仍要看 stage 最新 migration 號。
- 動 `web/*.tsx` 前先套 `ui-design` skill；登入按鈕用 Google 官方 GIS 按鈕（`https://accounts.google.com/gsi/client`），不自己畫。
- LK-157 隱私權政策要補一段「用 Google 登入時收集哪些資料（Email、名字、Google 帳號識別碼）、用途、怎麼刪除」，這張上 prod 前要一起上或先補。
- 2026-12-02 開發（claude-lk163）：
  - Google 用戶端 ID（公開值，不是密碼）：`671691694665-cgp8mu3skpsh6uu91mc1fjkmdrl1fj68.apps.googleusercontent.com`。本機寫在 `server/.env` 的 `GOOGLE_CLIENT_ID` 與 `web/.env.local` 的 `NEXT_PUBLIC_GOOGLE_CLIENT_ID`（`web/.env.local` 加進 `WORKTREE_COPY_GLOBS`，開工作區會帶過去）；`.env.example` 只放空值。**正式機兩個都要設，而且前台要重新 build**（`NEXT_PUBLIC_*` 在 build 時寫進程式）。Google 專案目前是「測試」狀態，只有測試使用者能登入。
  - 後端：`community/google_login.py`（`verify_oauth2_token` 驗簽章／aud／iss／期限，再自己檢查 `email_verified`）；`POST /api/auth/google`（手動 CSRF、`AuthThrottle` 每 IP 每分鐘 10 次）、`POST /api/auth/profile`（顯示名稱 1～30 字）；`auth/register`、`auth/login` 回 410。新表 `GoogleAccount`（migration `community/0007`）。Google 名字只放 session 給第一次預填，不進資料庫。
  - **管理員帳號不能用 Google 登入**（is_staff／superuser 回 403）：前台與後台共用 Django session，放行等於繞過後台密碼與 LK-150 的鎖定。票上沒寫，agent 代決。
  - 一個帳號只綁一個 Google 帳號；同 Email 的舊帳號已綁別的 Google 帳號時回 409，不搶。Google 那邊改 Email 時跟著 sub 走、更新存的 Email。
  - LK-151 的「前台密碼登入失敗 5 次鎖帳號」隨密碼登入一起拿掉（測試改成 Google 登入每 IP 限次）。
  - 前台：`google-sign-in.tsx`（GIS 官方按鈕，`ux_mode: popup`）、`display-name-form.tsx`、`login-panel.tsx`；`auth-form.tsx`、`app/register/page.tsx` 刪除，`/register` 用 `next.config.ts` redirect 到 `/login`（帶 `?next=`）。頁首只剩「登入」一顆；還沒設名字時顯示「設定名稱」。
  - W4：LK-153 的 CSP 目前是 Report-Only，已放行 `https://accounts.google.com/gsi/`（script／style／connect／frame）；沒有設 COOP 標頭，不用改。改成正式 CSP 時要記得保留。
  - 依賴：`server/requirements.txt` 加 `google-auth[requests]`（正式機 deploy.sh 會 `pip install -r`）。
- 走查（真人眼看）W1 組織頁留言區（本機 3163，`next start`）：未登入看到 Google 按鈕＋「用 Google 帳號登入後才能留言」；用 Google 測試帳號的 session 進來 → 先出「設定顯示名稱」（預填 Google 名字）→ 儲存後出現留言框 → 送出顯示「審核中」；登出後看不到；後台核准後未登入看得到。手機寬 375 按鈕 311px 在卡片內。
- 走查（真人眼看）W2 頁首：未登入只剩「登入」一顆；還沒設名字顯示「設定名稱」、設好後顯示名稱＋登出；`/register?next=…` 轉到 `/login?next=…`；手機寬 375 `/login` 頁首不跑版（整頁不橫向捲動）。
- 走查（真人眼看）W3 後台 `/admin/`：本機測試管理員密碼登入成功；捐款人清單有「Google 登入」欄（測試帳號是、兩個舊帳號否）；留言「核准」動作成功（「已核准 1 則留言」）。
- 走查（HTML 檢查）W4 `/login` 載入 Google 按鈕後 console 沒有任何 Content Security Policy 回報。
- 走查（HTTP 腳本）W5 未登入 `POST /api/reports` 回 201；另外 `POST /api/auth/login` 回 410「請改用 Google 帳號登入」。
- 正式站是 Docker Compose：根目錄 `.env` 的 `GOOGLE_CLIENT_ID` 一個值，`compose.yaml` 同時給 backend／scheduler 環境變數與 web build 參數 `NEXT_PUBLIC_GOOGLE_CLIENT_ID`（`web/Dockerfile` 收 ARG）；`docker/README.md` 與 `.env.example` 補說明。
- 2026-12-02 上線：prod `899bb15`（功能＋Docker 帶入用戶端 ID）、`7aa79da`（管理員頁首名稱修正）；正式機 `.env` 已設 `GOOGLE_CLIENT_ID`。使用者 2026-12-02 正式站實測：「登入測試成功，LK-163 標完成」。
