---
id: LK-210
title: 手機與 IG／LINE 內建瀏覽器無法用 Google 登入
status: 完成        # 待開發 | 開發中 | 完成 | 作廢
roles: [公眾／捐款人]
owner: claude-lk210
depends: [LK-163]
spec: docs/SPEC.md#3-功能細節
created: 2026-12-04
updated: 2026-12-05
---

<!-- roles 誰使用：填這個產品的角色，例 顧客 / 店員 / 管理員（清單見 docs/SPEC.md〈產品概述〉；可多個，未填 ticket-lint 會擋）；owner 動工時填；depends 填要用到哪幾張票的程式才做得出來／測得了（例：[AMY-03]，不是「主題相關」；做法見 tickets/README.md〈相依的票〉）；spec 換成這個功能在 SPEC 的章節錨點（SPEC 本身等合流 stage 那一次才寫，開票時不動它） -->

## 目的（要解決什麼問題）

手機上沒人登入得了 Google（LK-163）：IG／LINE 等 App 內建瀏覽器被 Google 擋（disallowed_useragent），一般手機瀏覽器的 popup 模式常拿不回登入結果。自然流量大多是從 IG 個人簡介連進來的手機使用者，留言、認領都卡在登入。

## 使用角色與情境

- 公眾／捐款人：在 IG、LINE、Threads、FB 點連結進站，用 App 內建瀏覽器開 /login、組織頁留言區、組織認領頁。
- 公眾／捐款人：用手機 Chrome／Safari 開站要登入。
- 電腦版使用者：維持原本 popup 登入，不變。

## 逼問紀錄

- 問：手機登入到底壞在哪？／答（agent 決策，依 prod nginx 2026-12-04 00:49–00:55 台灣時間）：Android Chrome（Pixel 8）、iPhone IG 內建瀏覽器（UA 含 Instagram）、iPhone Chrome（CriOS）、iPhone LINE 內建瀏覽器（UA 含 Line/）都載入了 /login，但沒有一個送出 POST /api/auth/google；只有 Mac Chrome 成功（200）／因此：確認不是後端驗 token 出錯，而是前端拿不到 credential。
- 問：IG／LINE 內建瀏覽器能不能硬做到可登入？／答（agent 決策）：不能，Google 政策禁止嵌入式 WebView 登入（disallowed_useragent）／因此：App 內不顯示 Google 按鈕，改成引導用外部瀏覽器開啟（LINE 加 openExternalBrowser=1、Android 用 intent 開 Chrome、iOS 複製連結＋提示「⋯→用外部瀏覽器開啟」）。
- 問：一般手機瀏覽器怎麼修？／答（agent 決策）：改 GIS redirect 模式（Google 用 form_post 把 credential 送回 login_uri），後端新端點驗 g_csrf_token 雙重提交後沿用 LK-163 驗 token 邏輯；電腦版維持 popup／因此：需要使用者在 Google Cloud Console 加「已授權的重新導向 URI」，加好前用環境變數 NEXT_PUBLIC_GOOGLE_LOGIN_REDIRECT 開關，預設關。
- 問：使用者關掉 Google 視窗或 Google 回報失敗時？／答（agent 決策）：顯示看得懂的提示（再按一次、或用瀏覽器開啟），不再安靜沒反應。

## 需求細節

- App 內建瀏覽器偵測（UA）：Instagram、FBAN／FBAV／FB_IAB（Facebook、Messenger）、Line/、Threads（Barcelona）、Twitter、TikTok（musical_ly／BytedanceWebview）、微信、KakaoTalk、Snapchat、Pinterest、LinkedIn App、Android WebView（; wv)）。命中 → GoogleSignIn 不載入 Google 按鈕，改顯示說明＋按鈕：
  - LINE：用「目前網址＋openExternalBrowser=1」重開（LINE 會改用外部瀏覽器）。
  - Android：intent://…#Intent;scheme=https;package=com.android.chrome;S.browser_fallback_url=…;end 開 Chrome。
  - iOS（及其他）：「複製連結」＋提示點右上角「⋯」→「用外部瀏覽器開啟」。
  - /login、留言區、組織認領頁都用同一個 GoogleSignIn，行為一致。不需開關，直接生效。
- 一般手機瀏覽器（UA 為手機、或 iPadOS）且 NEXT_PUBLIC_GOOGLE_LOGIN_REDIRECT=1：GIS ux_mode=redirect、login_uri=<站台網址>/api/auth/google/redirect；按鈕出現時先存回跳頁 cookie（npofile_login_next，10 分鐘，https 用 SameSite=None; Secure，因為 Google 送回來是跨站 POST）。電腦版維持 popup。
- 後端 POST /api/auth/google/redirect（只有這一個端點 CSRF 豁免；改用 Google 的 g_csrf_token 雙重提交：cookie 與 body 都要有且相同）：沿用 verify_credential／login_user_for（管理員、停用帳號照樣擋）→ 建 Django session → 302 回 npofile_login_next（只收站內路徑，否則回 /）；失敗 302 到 /login?next=<原頁>&google_error=<代碼>，前端顯示對應訊息。限次沿用 AuthThrottle。路由：nginx 的 / 全給 Next.js，Next rewrites 把 /api/* 轉給 Django，不用改 nginx。
- 錯誤提示：popup 被關掉（視窗回到前景卻沒拿到登入結果）→「還沒完成登入…」；redirect 失敗代碼 → 對應中文訊息。
- 欄位權限：沒有欄位出現在新地方或開給新角色（這張票改了登入方式與 App 內引導；新端點回應只有 302，不帶任何帳號欄位）

## 條件確認

不適用：沒有新增會讓資料出現／消失／被擋的資料條件；App 內瀏覽器不顯示按鈕是因 Google 本來就擋，屬平台限制。

## 這次可能會弄壞什麼

- W1 電腦版 /login 的 Google 登入（popup）
- W2 組織頁留言區的登入（未登入、舊密碼帳號兩種狀態）
- W3 組織認領頁的登入區

## 驗收標準

- [x] W1 電腦版 Chrome 開 /login：照樣顯示 Google 按鈕、popup 模式、登入成功回原頁
- [x] W2 組織頁留言區：模擬 IG／LINE UA 顯示「用瀏覽器開啟」引導，不顯示 Google 按鈕；桌機照舊
- [x] W3 組織認領頁：模擬 IG UA 顯示同款引導
- [x] 模擬 LINE UA 的按鈕網址帶 openExternalBrowser=1；Android IG UA 的按鈕是 intent:// 開 Chrome；iOS IG UA 有「複製連結」與「⋯→外部瀏覽器」提示
- [x] 後端 /api/auth/google/redirect：缺 g_csrf_token、cookie 與 body 不符、token 無效 → 不登入、302 到 /login?google_error=；成功 → 登入並 302 回站內原頁；回跳網址是外站或 // 開頭 → 回 /
- [x] 上線前：Google Cloud Console 的 OAuth 用戶端「已授權的重新導向 URI」加 https://npofile.leekuen.com/api/auth/google/redirect，再設 NEXT_PUBLIC_GOOGLE_LOGIN_REDIRECT=1 重建 web；沒設前手機一般瀏覽器維持 popup

## 邊界（明確不做什麼）

- 不改電腦版 popup 流程；不改 nginx；不做 Google 以外的登入方式。
- 不嘗試在 App 內建瀏覽器內完成 Google 登入（Google 政策禁止）。
- 不寫 SPEC（合流 stage 時寫）。

## 開發備註（/dev 填寫）

- 走查級別：全清單（改到登入流程＝狀態流程與權限相關）。
- 後端：`server/community/views.py` 新增 `google_auth_redirect`（`POST /api/auth/google/redirect`，`urls.py` 登記）。只這一個 `@csrf_exempt`，改驗 `g_csrf_token` cookie 與表單相同（`hmac.compare_digest`）；沿用 `verify_credential`／`login_user_for`；限次沿用 `AuthThrottle`（`ratelimit.check`）。回跳頁讀 `npofile_login_next` cookie（`_safe_next`：只收 `/` 開頭、非 `//`、無反斜線與控制字元、`url_has_allowed_host_and_scheme`），失敗一律 302 `/login?next=…&google_error=<代碼>`，用完清 cookie。實測經 Next rewrites 轉送，302 與相對 Location 原樣回到瀏覽器，nginx 不用改。
- 前端：`web/lib/in-app-browser.ts`（偵測 App 內建瀏覽器、手機判斷、LINE／Android intent 網址；`in-app-browser.test.mts` 6 條）；`web/components/google-sign-in.tsx` 依裝置分三種：App 內 → 「Google 不允許在 App 內登入」引導（LINE「用瀏覽器開啟」、Android「用 Chrome 開啟」＋複製連結、iOS「複製連結」＋「⋯→用外部瀏覽器開啟」提示；剪貼簿 API 不給就退回 execCommand，再不行顯示網址請長按複製）；手機一般瀏覽器且 `NEXT_PUBLIC_GOOGLE_LOGIN_REDIRECT=1` → GIS redirect＋login_uri；其餘 popup（不變）。popup 模式偵測「按了 Google 按鈕、回到本頁 2 秒內沒拿到登入結果」→ 提示再按一次；redirect 失敗代碼對應中文訊息。/login、留言區、認領頁共用同一元件。
- 設定：`compose.yaml`（`GOOGLE_LOGIN_REDIRECT` → build arg `NEXT_PUBLIC_GOOGLE_LOGIN_REDIRECT`）、`web/Dockerfile`、`.env.example`、`docker/README.md`。
- **上線前使用者要做**：Google Cloud Console → API 和服務 → 憑證 → 本站 OAuth 用戶端 →「已授權的重新導向 URI」加 `https://npofile.leekuen.com/api/auth/google/redirect`（「已授權的 JavaScript 來源」保持 `https://npofile.leekuen.com`），再在伺服器 `.env` 設 `GOOGLE_LOGIN_REDIRECT=1` 並 `docker compose up -d --build web`。沒加之前不要設，手機一般瀏覽器維持 popup；App 內引導不需開關。
- 測試：後端 `community.tests.test_google_redirect`（11 條：成功、缺 cookie、缺 body、不符、token 無效／偽造、管理員、外站回跳 5 種、無回跳、GET 405、未設定、其他端點仍要 CSRF）＋ community、npofile 全部 136 條 OK；前台 test-web 128 條全過、tsc、eslint、`next build`（開 redirect）綠燈。
- 走查（真人眼看）W1 本機 3010 電腦版 /login：照樣出現 Google 官方按鈕（iframe、popup 模式），帶 `google_error=csrf` 顯示中文錯誤。
- 走查（真人眼看）W2 本機 3010 以 JS 覆寫 navigator.userAgent 模擬 iOS IG：組織頁留言區顯示「用瀏覽器開啟」引導＋複製連結（剪貼簿被擋時顯示網址備援），沒有 Google 按鈕；LINE UA 的 /login 按鈕網址帶 openExternalBrowser=1。
- 走查（真人眼看）W3 本機 3010 模擬 Android IG UA：認領頁顯示「用 Chrome 開啟」（intent://…package=com.android.chrome）＋複製連結。
- 沒走的是：真機（IG／LINE App、手機 Chrome／Safari）上實際跳出到外部瀏覽器、redirect 模式完整走一趟 Google 登入、popup 關掉後的提示／為什麼：本機沒有實機與 App，redirect 模式需先在 Google Cloud Console 加網址才走得通，popup 提示在共用瀏覽器分頁無法模擬點 Google iframe／誰該補走：使用者上 stage／prod 後用手機 IG、LINE 與手機 Chrome 各點一次。
- 正式站驗收（2026-12-05）：伺服器 `.env` 有 `GOOGLE_LOGIN_REDIRECT=1`，web 容器在改設定後重建，打包後的 clientMode 手機走 redirect；手機模擬點 /login 的 Google 按鈕進到 Google 登入頁（redirect_uri＝本站 /api/auth/google/redirect，沒出現 redirect_uri_mismatch）。使用者用手機實測 LINE（走「用瀏覽器開啟」）與 Safari（redirect 模式）都登入成功。後端與 App 內引導的兩項由 `test_google_redirect`（11 條）與 `in-app-browser.test.mts` 驗證。註：直接開 /api/auth/google/redirect 會 405，是正常的（只收 Google 的 POST）。
