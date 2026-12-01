---
id: LK-153
title: 資安：網站安全標頭與 HTTPS 設定
status: 開發中        # 待開發 | 開發中 | 完成 | 作廢
roles: [公眾／捐款人]
owner: claude-cc-LK-153
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-01
updated: 2026-12-01
---

## 目的（要解決什麼問題）

2026-12-01 對 prod 實測：前台頁面回應**沒有任何安全標頭**（沒有 HSTS、CSP、X-Frame-Options、X-Content-Type-Options、Referrer-Policy），還多送一個 `x-powered-by: Next.js`。
登入頁可以被別人的網站用 iframe 包起來做點擊劫持；資安掃描工具（很多記者、合作單位會用）會直接給低分。
後端：`settings.py` 沒設 `SECURE_PROXY_SSL_HEADER`，Django 永遠以為是 http；nginx 把訪客自帶的 `X-Forwarded-Proto` 原樣轉送；
`entrypoint.sh` 的 `check --deploy` 用 `--fail-level ERROR`，警告全被吞掉。
另外 API 分頁的 `next` 連結寫成 `http://backend:8000/api/orgs?page=2`，把內部主機名露給外界、連結也點不開。

## 使用角色與情境

- 所有訪客：看不出差別；瀏覽器多了保護（強制 HTTPS、不能被嵌入、不亂猜檔案類型）。

## 逼問紀錄

- 問：上線前要不要做資安與對外風險檢查並開票／答：使用者 2026-12-01「確認目前頁面會不會有資安風險，或任何不利我的部分，檢查出來後開票解決」／因此：開本票；做法由 agent 依稽核結果決定（使用者偏好 agent 自己判斷），條件仍逐條列給他勾。
- 問：在哪一頁、給誰用／答（agent 依稽核判斷）：全站回應標頭，對象是所有訪客／因此：在 Next（前台）與 Django（/admin、/api）各自設定。

## 需求細節

- Next（`web/next.config.ts` 的 `headers()`，全站）：`Strict-Transport-Security: max-age=31536000; includeSubDomains`（先不加 preload）、`X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`＋CSP `frame-ancestors 'none'`、`Referrer-Policy: strict-origin-when-cross-origin`、`Permissions-Policy: camera=(), microphone=(), geolocation=()`；`poweredByHeader: false`。
- CSP 其他指令先用 `Content-Security-Policy-Report-Only` 跑一週（只回報不擋），確認沒有誤擋（組織動態的嵌入影片 iframe、Turnstile、字型）再改成正式。
- Django：`SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")`、`SECURE_HSTS_SECONDS`、`SECURE_CONTENT_TYPE_NOSNIFF`；nginx 改成固定送 `X-Forwarded-Proto https`（不轉送訪客自帶的）並帶正確 Host，讓分頁連結變成 `https://npofile.leekuen.com/api/...`。
- `check --deploy` 改成警告也要列出；確認後把仍不適用的警告用 `SILENCED_SYSTEM_CHECKS` 明列。
- 欄位權限：不涉及。

## 條件確認

不適用：只加回應標頭與設定，不讓任何資料出現或消失、不擋任何送出。

## 這次可能會弄壞什麼

- W1 組織頁「組織動態」裡嵌入的影片（`org-updates.tsx` 的 iframe）仍能播放
- W2 社群分享預覽圖（LK-95，FB/LINE 抓 og:image）照常出現
- W3 組織徽章頁 `/orgs/<統編>/kit` 給組織貼在自家網站的圖片仍能顯示
- W4 後台 /admin 登入與表單送出（CSRF）照常
- W5 前台用到 API 分頁 `next` 欄位的地方（查資料庫翻頁）照常

## 驗收標準

- [ ] `curl -I https://npofile.leekuen.com/` 看得到上述標頭、沒有 x-powered-by
- [ ] `curl https://npofile.leekuen.com/api/orgs` 的 next 是 https 正式網址
- [ ] CSP Report-Only 一週沒有正常功能的違規回報後改正式
- [ ] W1 prod 組織頁「做了什麼」按「載入 YouTube 最新影片」能播放，console 沒有 CSP 違規
- [ ] W2 prod 組織頁分享到 FB／LINE 預覽圖照常出現（share.png 200）
- [ ] W3 prod 徽章 `badge.svg` 貼在外站 `<img>` 仍顯示
- [ ] W4 prod 後台 /admin 登入與存檔照常（沒有 CSRF 403）
- [ ] W5 prod 查資料庫翻頁照常；`/api/orgs` 的 next 是 https 正式網址

## 邊界（明確不做什麼）

- HSTS preload 名單不申請（撤不掉，等穩定後另議）。

## 開發備註（/dev 填寫）

- 稽核證據：prod 回應標頭（2026-12-01 實測）、`docker/nginx.conf` 24、32 行、`docker/entrypoint.sh`。
- 做法（2026-12-01，claude-cc-LK-153）：
  - `web/next.config.ts`：`headers()` 全站加 HSTS（一年、includeSubDomains、不 preload）、nosniff、X-Frame-Options DENY＋CSP `frame-ancestors 'none'`、
    Referrer-Policy、Permissions-Policy；`poweredByHeader: false`。其餘 CSP 放 `Content-Security-Policy-Report-Only`：
    `default-src 'self'; script-src 'self' 'unsafe-inline' https://challenges.cloudflare.com; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self' https://challenges.cloudflare.com; frame-src https://www.youtube-nocookie.com https://challenges.cloudflare.com; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'`
    （next dev 另加 `'unsafe-eval'`）。script 只能 `'unsafe-inline'`：RSC 資料是內嵌 script，cacheComponents 的頁面先產好、不能每次換 nonce。
    Turnstile（LK-152）先放進 script/connect/frame。prod 沒有 Cloudflare Web Analytics 等外部 script（12-01 抓首頁 HTML 確認）。
  - Next 的 `headers()` 不會加到 rewrites 轉給 Django 的 `/api/*` 回應上（實測），那些由 Django 自己的 SecurityMiddleware 送，沒有重複標頭。
  - Django `settings.py`：`SECURE_PROXY_SSL_HEADER`、`USE_X_FORWARDED_HOST`（Next 轉 /api 時把 Host 換成 backend:8000，原網域放在 x-forwarded-host，
    不信它分頁 next 就會是 backend）、HSTS 一年＋includeSubDomains（只加在 https 回應）、nosniff、Referrer-Policy 與前台一致。
    沒開 `SECURE_SSL_REDIRECT`：healthcheck 與 Next 伺服器端打 backend 都是站內 http，開了會轉圈；http→https 轉址 Cloudflare 已做。
    `SILENCED_SYSTEM_CHECKS = [security.W008（SSL 轉址，理由同上）, security.W021（不 preload）]`；正式環境的設定跑 `check --deploy` 為「no issues」。
  - `docker/nginx.conf`：`X-Forwarded-Proto` 固定 `https`、加 `X-Forwarded-Host $host`（都蓋掉訪客自帶的）。CI 用 http://127.0.0.1:8080 打：
    CSRF 那步帶 `Origin: https://npofile.example`（在 trusted origins 裡，有 Origin 就不查 Referer）、`DJANGO_SECURE_COOKIES=false`，不受影響；
    Host 127.0.0.1 在 ALLOWED_HOSTS。本機 dev（next dev → runserver）不經 nginx，照舊 http。`deploy/nginx.conf`（非 docker 舊部署）本來就用 `$scheme`、TLS 在那台 nginx 結束，不用改。
  - `docker/entrypoint.sh`：`check --deploy` 前印標題；警告本來就會列在 log，仍用 `--fail-level ERROR`（CI 關 secure cookie 必有 W012／W016，改 WARNING 會讓 CI 起不來）。
  - 測試：`server/npofile/tests_https.py` 6 條（X-Forwarded-Proto→is_secure、http 不是；正式網址組法；分頁 next＝`https://npofile.example/api/orgs?page=2`；https 回應有 HSTS／nosniff／Referrer-Policy／X-Frame-Options；http 沒 HSTS；陌生 X-Forwarded-Host 回 400）。
  - Report-Only 沒有設回報網址（report-to）：違規只出現在瀏覽器 console。要「跑一週看回報」得在 prod 用瀏覽器開主要頁面看 console，或另開票加收集端點。
- 走查（HTTP 腳本＋HTML 檢查，本機 `next build && next start`＋runserver，2026-12-01）：
  - 首頁 `curl -I`：七個標頭都在、沒有 x-powered-by；模擬 nginx（Host＋X-Forwarded-Proto: https）打 `/api/orgs`，next＝`https://localhost/api/orgs?page=2`；直接 http 打則是 `http://127.0.0.1:3153/...`（本機 dev 正常）。
  - 走查（HTML 檢查）W1 組織頁「做了什麼」：內建瀏覽器開 00968923、按「載入 YouTube 最新影片」，iframe（youtube-nocookie）載入，`securitypolicyviolation` 0 筆、console 無 CSP 違規（故意塞 example.com iframe 有報，證明有在聽）。
  - 走查（HTTP 腳本）W2 分享預覽圖：以 facebookexternalhit UA 抓 `/orgs/00968923/share.png` 200、image/png；組織頁 og:image 照常輸出。
  - 走查（HTML 檢查）W3 徽章頁 `/orgs/00968923/kit`：徽章 SVG 載入（naturalWidth 142），`badge.svg` 回應仍有 `Cross-Origin-Resource-Policy: cross-origin`，X-Frame-Options 不影響 `<img>` 嵌入；console 無違規。
  - 走查（HTTP 腳本）W4 後台登入：模擬 nginx 標頭（https）GET `/admin/login/` 拿 csrftoken → 帶 Origin `https://localhost` POST 錯誤帳密，回 200＋錯誤訊息（不是 CSRF 403）；回應有 HSTS、X-Frame-Options DENY。
  - 走查（HTML 檢查）W5 查資料庫翻頁：`/?mode=db&page=2` 正常列出第 2 頁組織、console 無違規；前台不讀 API 的 `next` 欄位（分頁自己用 count 算）。

```
⚠️ 走查未完成
· 沒走的是：W1–W5 在 prod 各走一次（驗收第 4 條）、驗收第 1–2 條（prod 的 curl）、W4 真人在瀏覽器登入後台、W3 徽章貼在外站
· 為什麼：本機只能模擬 Cloudflare／nginx 標頭，沒有正式網域與 docker nginx；feature 分支不上 prod
· 誰該補走：合流 stage／上 prod 後由 agent 用 curl 驗收 1–2 條並走 W1–W5；案主實機登入後台一次
```
