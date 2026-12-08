---
id: LK-254
title: IG 發布用的公開暫存資料夾 /ig-tmp/
status: 完成
roles: [管理員]
owner: claude-cc-LK-254
depends: []
spec: docs/SPEC.md#3-功能細節
created: 2026-12-08
updated: 2026-12-08
---

<!-- roles 誰使用：填這個產品的角色，例 顧客 / 店員 / 管理員（清單見 docs/SPEC.md〈產品概述〉；可多個，未填 ticket-lint 會擋）；owner 動工時填；depends 填要用到哪幾張票的程式才做得出來／測得了（例：[AMY-03]，不是「主題相關」；做法見 tickets/README.md〈相依的票〉）；spec 換成這個功能在 SPEC 的章節錨點（SPEC 本身等合流 stage 那一次才寫，開票時不動它） -->

## 目的（要解決什麼問題）

NPOFile 的 IG 帳號用腳本（`tools/publish_ig.py`，在另一個工作區）一鍵發 Reels；IG API 的自訂封面 `cover_url` 只收公開網址，
所以要在正式站開一個只放固定檔名、用完就刪的公開暫存資料夾 `https://npofile.leekuen.com/ig-tmp/`。

## 使用角色與情境

- 管理員（站長本人）在自己電腦跑發布腳本：腳本先 `ssh my-vps mkdir -p <dir>/r<16 位 hex>`、`scp` 封面上去，
  把公開網址交給 IG，IG 抓完後腳本 `rm -rf` 那個子資料夾。一般訪客不會看到也不會用到。

## 逼問紀錄

- 不適用：需求與做法由發起的 session 與使用者談定（使用者已同意），本票只照做；做法差異寫在〈需求細節〉。

## 需求細節

- `compose.yaml` 的 `nginx` 加唯讀掛載 `${IG_TMP_DIR_HOST:-./data/ig-tmp}:/ig-tmp:ro`（`/data/` 已在 .gitignore，不進版控、updater 不會因此停）。
- `docker/nginx.conf`：只有 `^/ig-tmp/r[0-9a-f]{16}/(cover\.jpg|video\.mp4)$` 這個格式會讀檔；其餘 `/ig-tmp…` 一律 404，不列目錄。
  - 用一個一般前綴 `location /ig-tmp { return 404; }` 兜底，正規式 location 優先於一般前綴，所以合格的路徑會走正規式那條
    （不用 `^~`，用了正規式就不會被比對）。
  - 只收 GET／HEAD（`limit_except GET`，其他方法 403）；`autoindex off`；回應帶 `X-Robots-Tag: noindex, nofollow`、
    `Cache-Control: no-store`（前面有 Cloudflare，不能被快取，刪了就要真的拿不到）、`X-Content-Type-Options: nosniff`。
- 主機資料夾：`data/` 是 root 的，若讓 Docker 自動建掛載點會變 root 擁有、登入帳號寫不進去，
  所以上線前先在主機建好 `~/npofile/data/ig-tmp`、擁有者改成登入帳號（leekuen），權限 755；nginx 容器只要讀得到。
- `.env.example`、`docker/README.md` 補 `IG_TMP_DIR_HOST` 說明。
- 欄位權限：不涉及（不動資料庫與 API）。

## 條件確認

不適用：不動任何資料，沒有會讓資料出現／消失的條件。

## 這次可能會弄壞什麼

- W1 全站其他路徑：nginx 設定改了，`/`、`/admin/`、`/static/`、`/api/*` 要照舊。
- W2 nginx 容器啟動：掛載點不存在或設定寫錯，nginx 起不來＝整站掛。

## 驗收標準

- [x] W1 正式站首頁、`/api/` 一個端點、`/static/admin/` 一個檔照舊 200。
- [x] W2 本機 `nginx -t` 通過；上線後 `docker compose ps nginx` 是 running。
- [x] 主機放 `r0123456789abcdef/cover.jpg` 測試檔：外部 `curl -I` 200、`image/jpeg`、有 noindex 與 no-store 標頭。
- [x] `/ig-tmp/`、`/ig-tmp/r0123456789abcdef/`、`/ig-tmp/x.txt`、`/ig-tmp` 都 404；測完刪測試檔。

## 邊界（明確不做什麼）

- 不做上傳介面、不做自動過期清理（由發布腳本發完自己刪）。不碰 IG 腳本與它的設定檔。

## 開發備註（/dev 填寫）

- 純基礎設施設定，使用者看不到也按不到 → 不需要走查畫面；W1／W2 以 curl 驗證。
- nginx 正規式含 `{16}` 一定要加引號，否則 `nginx -t` 失敗（`unknown directive "16}/…"`）——第一次沒加，在主機上用一次性容器測出來才改。
- 縮小走查（四題全否）：純設定，以一次性 nginx:1.28-alpine 容器在正式主機上實測（2026-12-08）。
- 走查（HTTP 腳本）W1 全站其他路徑：既有 location 未改動、`nginx -t` 通過；上線後以正式站首頁、`/api/`、`/static/admin/` 複驗。
- 走查（HTTP 腳本）W2 nginx 容器啟動：一次性容器正常啟動；主機掛載點上線前先建好（擁有者 leekuen），上線後看 `docker compose ps nginx`。
- 走查（HTTP 腳本）新路徑：`r0123456789abcdef/cover.jpg` 200、`image/jpeg`、帶 X-Robots-Tag／Cache-Control: no-store／nosniff；`/ig-tmp`、`/ig-tmp/`、`/ig-tmp/r…/`、`/ig-tmp/x.txt`、大寫 hex、`cover.jpgx`、`../`、`%2e%2e` 都 404；POST 403。
- 上 prod：合流 commit `1bb97968`，自動更新 2026-12-08 11:59:43（台北）部署完成，nginx 重建正常。
- 正式站驗收（2026-12-08 12:00，外部 curl）：測試檔 `/ig-tmp/r0123456789abcdef/cover.jpg` HEAD 200、`image/jpeg`、`Cache-Control: no-store`、`x-robots-tag: noindex, nofollow`、`nosniff`、`cf-cache-status: BYPASS`；用 facebookexternalhit UA 也 200（Cloudflare 沒擋）。`/ig-tmp`、`/ig-tmp/`、`/ig-tmp/r0123456789abcdef/`、`/ig-tmp/x.txt` 都 404；首頁、`/api/orgs`、`/static/admin/css/base.css` 照舊 200（W1）。測試檔已刪，刪後 404。
- 給發布腳本：`IG_SCP_TARGET=my-vps:/home/leekuen/npofile/data/ig-tmp`、`IG_PUBLIC_BASE=https://npofile.leekuen.com/ig-tmp`（主機資料夾擁有者 leekuen、755）。
