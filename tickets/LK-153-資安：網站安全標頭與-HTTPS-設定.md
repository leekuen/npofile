---
id: LK-153
title: 資安：網站安全標頭與 HTTPS 設定
status: 待開發        # 待開發 | 開發中 | 完成 | 作廢
roles: [公眾／捐款人]
owner:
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
- [ ] W1–W5 在 prod 各走一次

## 邊界（明確不做什麼）

- HSTS preload 名單不申請（撤不掉，等穩定後另議）。

## 開發備註（/dev 填寫）

- 稽核證據：prod 回應標頭（2026-12-01 實測）、`docker/nginx.conf` 24、32 行、`docker/entrypoint.sh`。
