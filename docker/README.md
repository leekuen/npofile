# NPOFile：Docker Compose 部署（LK-14）

一份 `compose.yaml` 跑全部服務。映像檔支援 **linux/arm64（Apple Silicon）** 與 linux/amd64，
每次推送都會在 GitHub Actions 的 x86 與 ARM64 機器上各自整套建起來測一次（`.github/workflows/docker.yml`）。

```
Cloudflare ──tunnel──▶ cloudflared ──▶ nginx:80
                                         ├─ /          → web（Next.js :3000，/api/* 再轉給 backend）
                                         ├─ /admin/    → backend（Django＋gunicorn :8000）
                                         └─ /static/   → static volume（backend 啟動時 collectstatic）
backend ──▶ db（PostgreSQL 16）
scheduler（同 backend 映像檔＋supercronic）──▶ 每天備份、爬蟲、重算揭露指數
```

| 服務 | 映像檔 | 對外 port |
|---|---|---|
| `db` | `postgres:16-alpine` | 無 |
| `backend` | 本 repo `server/Dockerfile` | 無 |
| `web` | 本 repo `web/Dockerfile` | 無 |
| `nginx` | `nginx:1.28-alpine` | 只綁 `127.0.0.1:8080`（本機測試用，外面連不到） |
| `scheduler` | 同 `backend` | 無 |
| `cloudflared` | `cloudflare/cloudflared:2026.11.0` | 無（主動連出去） |
| `updater` | 本 repo `docker/updater.Dockerfile`（`docker:29.8-cli`＋git） | 無 |

**沒有上傳檔案的功能**，要保存的只有資料庫（`PG_DATA_DIR`）；備份與排程紀錄另外各一個資料夾。

## 第一次啟動

```bash
git clone https://github.com/leekuen/npofile.git && cd npofile
git checkout prod
cp .env.example .env
```

編輯 `.env`：

| 變數 | 說明 |
|---|---|
| `DOMAIN` | 對外網址，例 `npofile.com` |
| `OLD_DOMAIN` | 選填：換網域的過渡期，舊網域（不加 https://，例 `npofile.leekuen.com`）也讓後端收（LK-292）。Cloudflare 的舊網址轉址生效後可拿掉 |
| `DJANGO_SECRET_KEY` | `python3 -c "import secrets;print(secrets.token_urlsafe(50))"` |
| `POSTGRES_PASSWORD` | 只用英數與 `-` `_`（會放進連線網址）：`python3 -c "import secrets;print(secrets.token_urlsafe(24))"` |
| `CLOUDFLARE_TUNNEL_TOKEN` | 見下方〈Cloudflare Tunnel〉 |
| `INTERNAL_API_TOKEN` | 建議填：前台伺服器端打 API 帶這串，不算進公開 API 限次。`python3 -c "import secrets;print(secrets.token_urlsafe(32))"`；留空時沒有 `CF-Connecting-IP` 的請求當站內（LK-151） |
| `GOOGLE_CLIENT_ID` | 選填：捐款人用 Google 帳號登入留言（LK-163）的用戶端 ID（公開值）。後端驗證與前台按鈕共用；前台在 build 時寫進去，改了要 `docker compose up -d --build web`。不設＝登入按鈕不顯示、留言暫停 |
| `GA_MEASUREMENT_ID` | 選填：Google Analytics 4 評估 ID（LK-208，公開值，例 `G-ABC123XYZ`）。前台在 build 時寫進去，改了要 `docker compose up -d --build web`。不設＝不載入 GA4。GA4 後台設定見下方〈Google Analytics 4〉 |
| `ADSENSE_CLIENT` | 選填：Google AdSense 發布商 ID（LK-289，公開值，例 `ca-pub-1234567890123456`）。前台 build 時寫進去，改了要 `docker compose up -d --build web`。設了才會產生 `/ads.txt`、CSP 才放寬給廣告。不設＝不載入任何廣告程式 |
| `ADSENSE_SLOT_SEARCH` | 選填：搜尋／組織列表結果最下方那一格的廣告單元 ID（純數字，AdSense 後台「廣告 → 依廣告單元」建一個「多媒體廣告」）。`ADSENSE_CLIENT` 也要有才會出現。**不要開自動廣告**。後台記得封鎖「政治」「賭博」「約會」類別；「公益與慈善募款」**不擋**（版位上已有「捐款前先查詢」提醒） |
| `PORTALY_API_KEY`／`PORTALY_CALLBACK_SECRET` | 選填，**LK-312 起正式機不設**：贊助頁改導到 Portaly 傳送門贊助頁，這兩個只給 LK-295 的網站結帳用（要 Portaly 頂級會員才能用 Payment 串接）。在 Portaly 後台 https://portaly.cc/admin/creator-subscription 建金鑰（測試金鑰開頭 `pcs_test_`、正式 `pcs_live_`），兩個都設才開放贊助，換成正式金鑰程式不用改。**秘密值**：只放在這台的 `.env`，不要貼進對話或 log。改了要 `docker compose up -d backend`。不設＝網站結帳與付款通知關閉，贊助頁不受影響（按鈕連外部傳送門頁） |
| `GOOGLE_LOGIN_REDIRECT` | 選填：設 `1`＝手機一般瀏覽器改用 Google 登入的 redirect 模式（LK-210；電腦版照樣是彈出視窗）。**設之前**要先在 Google Cloud Console 的 OAuth 用戶端「已授權的重新導向 URI」加 `https://<DOMAIN>/api/auth/google/redirect`，否則手機按了會被 Google 擋。前台 build 時寫進去，改了要 `docker compose up -d --build web`。不設＝手機也用彈出視窗 |
| `PG_DATA_DIR` | PostgreSQL 資料夾，例 `/Volumes/外接硬碟/npofile/postgres` |
| `BACKUP_DIR_HOST` | 每天備份放哪，例 `/Volumes/外接硬碟/npofile/backups` |
| `LOG_DIR_HOST` | 排程紀錄放哪，例 `/Volumes/外接硬碟/npofile/logs` |
| `IG_TMP_DIR_HOST` | IG 發布腳本的暫存封面／影片（LK-254），公開在 `https://<DOMAIN>/ig-tmp/r<16 位 hex>/cover.jpg`（或 `video.mp4`），其他路徑一律 404。nginx 唯讀掛載；**先建好、擁有者改成 ssh 登入的帳號**，否則 Docker 會自己建成 root 的、腳本寫不進去：`mkdir -p data/ig-tmp`（`data/` 是 root 的就用 `docker run --rm -v "$PWD/data:/d" alpine sh -c 'mkdir -p /d/ig-tmp && chown 1000:1000 /d/ig-tmp'`，數字換成 `id -u`／`id -g`） |

```bash
docker compose up -d --build
docker compose ps                      # 全部 healthy／running
curl -I http://127.0.0.1:8080/         # 200
docker compose exec -u app backend python manage.py createsuperuser   # 管理後台帳號
```

- `backend` 每次啟動都會 `migrate`＋`collectstatic`，換版不用另外下指令。
- `scheduler` 每次啟動會在背景重算一次組織分類（`/logs/classify.log`）。
- 外接硬碟要在 Docker Desktop → Settings → Resources → File sharing 裡（`/Volumes` 預設就有）。
  硬碟沒掛上時不要啟動 `db`，不然會在空資料夾建一個新的資料庫。

## Cloudflare Tunnel

網域在 Cloudflare（`npofile.com`；2026-12-11 以前是 `npofile.leekuen.com`，舊網址轉址見下方〈換網域〉）。

1. Cloudflare 後台 → Zero Trust → Networks → Tunnels → Create a tunnel → Cloudflared，取名 `npofile`。
2. 安裝步驟那頁會顯示一串 token（`eyJ…`），貼到 `.env` 的 `CLOUDFLARE_TUNNEL_TOKEN`。不用照它的指令裝 cloudflared，compose 裡已經有。
3. Public Hostname：Subdomain 留空、Domain `npofile.com`、Service **HTTP**、URL **`nginx:80`**；再加一筆 Subdomain `www`（由轉址規則轉回 `npofile.com`）。
4. `.env` 保留 `COMPOSE_PROFILES=tunnel,autoupdate`，`docker compose up -d`。

主機不用開任何 port。HTTPS 由 Cloudflare 處理；Django 的登入 cookie 只走 HTTPS（`DJANGO_SECURE_COOKIES=true`），
所以**登入、留言只能從 `https://網域` 測**，`http://127.0.0.1:8080` 看得到頁面但登不進去。

## 後台加一道門：Cloudflare Access（LK-150）

`/admin/` 前面再擋一層：沒通過 Cloudflare 身分確認（寄到管理員信箱的一次性碼）的人，連 Django 的登入頁都看不到。
Django 本身另有「同一個帳號 15 分鐘失敗 5 次就鎖 15 分鐘」，紀錄在後台「後台登入紀錄」。

1. Cloudflare 後台左邊選 **Zero Trust**（第一次會請你取團隊名稱、選方案：選 Free）。
2. **Access → Applications → Add an application → Self-hosted**。
3. 名稱填「NPOFile 後台」；**Session Duration** 選 24 hours；**Public hostname**：domain `npofile.com`、path `admin`（換網域過渡期再加一筆 subdomain `npofile`、domain `leekuen.com`、path `admin`）。
4. **Policy**：名稱「只有管理員」、Action **Allow**、Include 選 **Emails**，填管理員自己的信箱（可多個）。
5. 登入方式用預設的 **One-time PIN**，存檔。
6. 驗證：無痕視窗開 `https://<網域>/admin/`，應該先看到 Cloudflare 要你填信箱的頁面；
   `curl -sI https://<網域>/admin/login/` 應該轉到 `*.cloudflareaccess.com`，不是 Django 的登入頁。

排程、爬蟲、前台都不經過 `/admin/`，不受影響。之後要加管理員，改第 4 步的信箱清單。

## 換網域（LK-292）

2026-12-11 從 `npofile.leekuen.com` 搬到 `npofile.com`。舊連結靠 Cloudflare 轉址保住：

1. 先讓新網域能開：Tunnel 加 Public Hostname（見上）、Access 後台保護加新網域、Google OAuth 用戶端加新網域的 JavaScript 來源與重新導向 URI。
2. `.env` 改 `DOMAIN=<新網域>`、`OLD_DOMAIN=<舊網域>`，`docker compose up -d --build`。
3. 舊網域所在的 zone → Rules → Redirect Rules 建一條：主機名稱等於舊網域 → 動態 `concat("https://<新網域>", http.request.uri.path)`、**保留查詢字串**、狀態碼 **308**
   （不用 301：`/mcp`、API 的 POST 轉址後要維持 POST）。新網域的 zone 另建一條把 `www.<新網域>` 轉到 `<新網域>`。
4. 驗證：`curl -sI https://<舊網域>/orgs/12345678?tab=a` 應回 308、Location 是新網域同路徑同參數。
5. Search Console 新增新網域資源，對舊網址資源用「網址變更」；GA4 串流網址改成新網域。

## Google Analytics 4（LK-208）

1. [analytics.google.com](https://analytics.google.com) → 管理 → 建立資源（時區台北、幣別台幣）→ 資料串流選「網站」，網址填正式網址。
2. 串流頁上的「評估 ID」（`G-` 開頭）填進 `.env` 的 `GA_MEASUREMENT_ID`，`docker compose up -d --build web`。
3. 同一個串流頁的「加強型評估」**保持開啟**，而且「網頁瀏覽 → 依瀏覽器記錄事件計算網頁變化」要勾著：
   本站是站內換頁不重載，前台程式刻意不自己送 page_view（自己送會重複算），靠這個設定算換頁。
   「站內搜尋」的查詢參數加上 `q`（預設已含）；外連點擊、檔案下載保持開啟。
4. 管理 → 資料收集和修改 → 資料保留：改成 14 個月。
5. 管理 → 事件：等 `donate_click` 出現後（有人按過「去官網捐款」，約一天內），把它標成「關鍵事件」。
6. 管理 → 產品連結 → Search Console 連結：連到 `npofile.com` 網域資源，就能在 GA4 看搜尋字詞與落地頁。

前台送的自訂事件：`donate_click`（參數 `org_id` 統編、`location` = `hero` 首屏／`give` 頁面下方捐款區）、
`share`（`method` = `native` 系統分享／`copy_link`／`copy_citation`／`copy_badge`／`copy_press`，`content_type`、`item_id`）。
關掉 Google signals 與廣告個人化；開過 `?notrack=1` 的瀏覽器不載入 GA4。自建的網站流量統計（LK-94）照常並行。

## 匯入既有資料（從舊主機的備份）

舊主機每天的備份是 `pg_dump --format=custom` 的檔案（`npofile-日期.dump`）。放進 `BACKUP_DIR_HOST`，
確認容器裡的 app 帳號（uid 1000）讀得到，再照下面〈從備份還原〉做。

## 自動更新

`.env` 的 `COMPOSE_PROFILES` 有 `autoupdate` 時，`updater` 每 5 分鐘（`AUTO_UPDATE_INTERVAL`）看一次 GitHub 上的
`prod`（`AUTO_UPDATE_BRANCH`）：有新版就 `git` 快轉、`docker compose up -d --build` 重建並重啟其他服務，再清掉舊映像檔。
沒有新版什麼都不做。

- **一定要在 repo 資料夾裡執行 `docker compose`**：`updater` 把 repo 掛在跟主機一樣的路徑（`${PWD}`），
  compose 裡的相對路徑才對得上；在別的資料夾用 `-f` 啟動會掛錯地方。
- 它掛了 `/var/run/docker.sock`，等於能操作這台的 Docker；只拉公開 repo 的 `prod`，不需要任何帳號或 token。
- **有排程工作在跑就先不更新**（LK-44）：`scheduler` 或 `backend` 裡有 `run-job.sh`（每晚爬蟲、備份、重算）
  或 `manage.py crawl`、`run_crawl_requests` 在跑時，重建會把它砍掉，所以延後到下一輪再看，log 寫
  「有新版，但排程工作還在跑，先不更新」。每晚的爬蟲常跑到早上，這段時間推的 `prod` 會等它跑完才上線。
  最多等 12 小時（`AUTO_UPDATE_MAX_WAIT`，秒），超過就照樣更新。正式站壞了要退回、被爬蟲擋住時：手動更新（見下），
  什麼時候可以、之後怎麼補跑，照 `AGENTS.md`〈部署〉的「回滾」；平常不要為了趕上線這樣做（除非使用者明說要）。
- **只部署 CI 綠燈的版本**（LK-202）：
  - 伺服器上的程式檔（CI 會跑的那些路徑）跟要更新到的版本一模一樣（例如只改票、只改文件）→ 不問 GitHub，直接更新。
  - 有差別 → 問 GitHub 這條分支（`prod`）最新一筆 CI 執行紀錄（公開 repo 不用金鑰，每輪問一次）。程式要進 `prod`
    一定是某次推送帶進去的，那次 CI 就跑在 `prod` 上；之後只改票的推送不會再跑。所以最新一筆跑的如果是同一份程式，
    就照它的結果；不是就不更新。合流方向反了（把 `prod` 合進別的提交再推成 `prod`）也一樣（LK-327）。
    功能分支上的綠燈不算。
  - log 寫的話與處理方式：
    - 「CI 還沒跑完，等綠燈再更新」：等。
    - 「CI 沒過，不更新」（取消的也算）：修好推新版，或在 GitHub 重跑通過就會更新（ARM 抓不到套件這類偶發失敗用
      `gh run rerun --failed`）。
    - 「找不到這版程式的 CI 結果」：剛推的等下一輪；一直這樣是這版程式沒在 `prod` 上跑過 CI——在自己電腦
      `gh workflow run docker.yml --ref prod`（或 GitHub 的 Actions → docker → Run workflow），或推一個有改到程式的版本。
    - 「查不到 GitHub 上的 CI 結果」：GitHub 不通，下次再試。
  - 只看 `docker.yml` 這一支雲端檢查；以後加了別的、也要擋部署的，要一起併進判斷。
  - 急用或 GitHub 長時間不通時，`.env` 設 `AUTO_UPDATE_REQUIRE_CI=0` 再 `docker compose up -d updater` 暫時關掉。
- **改了 `docker/auto-update.sh` 要重啟 updater 才生效**：腳本是掛載進去的檔案，自動更新會把磁碟上的換新，但已經在跑的
  行程用的還是舊的，而且它不重啟自己。等紀錄裡沒有正在更新時跑
  `docker compose --profile autoupdate restart updater`（改了 `updater.Dockerfile` 或 compose 的 updater 設定則用
  `docker compose --profile autoupdate up -d --build updater`；只改腳本時映像檔內容沒變，這個指令不保證換掉容器）。
- 看它在做什麼：`docker compose logs -f updater`。
- **不要在這台上直接改程式檔**（`.env` 與資料夾不算）：本機有改過的檔案或跟 `prod` 分岔時，它會停下來不更新、在 log 裡說原因。
  要還原成 GitHub 上的版本：`git fetch origin && git reset --hard origin/prod`。
- 不想自動更新：`COMPOSE_PROFILES` 拿掉 `autoupdate`，`docker compose up -d --remove-orphans`。

手動更新（沒開自動更新時，或上面說的退回被爬蟲擋住時；會中斷正在跑的排程工作，也不會替你看 CI）：

```bash
git pull
docker compose up -d --build
```

## 排程

時間表在 `docker/crontab`（時區 Asia/Taipei），每個工作的輸出在 `LOG_DIR_HOST/<名稱>.log`：

| 時間 | 工作 |
|---|---|
| 02:00 | 備份資料庫到 `BACKUP_DIR_HOST`，留 14 天（`BACKUP_KEEP_DAYS`）；有設異地就加密上傳 R2、留 30 天（見〈異地備份〉） |
| 02:30 | 爬所有啟用中的來源 |
| 05:30 | 清掉近 5 年以外的資料、重算揭露指數 |
| 每分鐘 | 看有沒有後台按的「排入完整爬取」，有就在背景跑完（紀錄在 `crawl-requests.log`；進度看後台「完整爬取請求」） |

手動跑一次：`docker compose exec -u app scheduler /app/deploy/run-job.sh backup /app/deploy/backup-db.sh`
（其他工作換成 `docker/crontab` 上那一行的工作名稱與指令）

**不用下指令也能立即完整爬取**：後台 → 爬蟲來源設定 → 勾選來源 → 動作「排入完整爬取」。scheduler 一分鐘內開始，跑完會清舊資料並重算揭露指數；同一時間只跑一個，排隊中的可以在「完整爬取請求」取消。

失敗通知：`.env` 設 `HEALTHCHECKS_PING_KEY`（healthchecks.io），做法見 `deploy/README.md`〈排程失敗通知〉。

資料回報通知（LK-99）：`.env` 設 `REPORT_NOTIFY_EMAIL`（收件人）與 `EMAIL_HOST`／`EMAIL_HOST_USER`／`EMAIL_HOST_PASSWORD`（Gmail 用 smtp.gmail.com＋應用程式密碼），改完 `docker compose up -d`。沒設就只存後台「資料回報」。

資料來源連續失敗的提醒（LK-342）：每週一 09:30 檢查，有來源連續失敗（每晚跑的 3 晚、每週或每月跑的 2 次、跑過但從沒成功過）才寄一封信到 `REPORT_NOTIFY_EMAIL`；同樣的狀況隨時可以在後台〈爬蟲來源設定〉最上面看到。只看內容、不寄：
`docker compose exec -u app scheduler python manage.py notify_failing_sources --dry-run`。紀錄在 `sourcehealth.log`。

Google 雲端硬碟的報告（LK-337）：雲端硬碟的規則檔不准程式用一般的下載網址，所以改走 Google 官方服務，要一把 API 金鑰（不用付費、不用綁付款方式）。

1. Google Cloud 後台（https://console.cloud.google.com/）選一個專案，到〈API 和服務〉→〈程式庫〉啟用 **Google Drive API**。
2. 〈憑證〉→〈建立憑證〉→〈API 金鑰〉，「API 限制」只勾 **Google Drive API**。不設來源 IP 限制，主機對外 IP 一變就會整批失敗。
3. 主機 `.env` 設 `GOOGLE_DRIVE_API_KEY`，再 `docker compose up -d`。
4. 隔天到後台〈爬蟲執行紀錄〉看「雲端硬碟：下載 N 份」。沒設金鑰會寫「沒設金鑰，用舊方式讀 N 次」；
   金鑰無效或額度用完會寫「下次再試 N（原因）」，那些檔這次不下載、也不改用舊方式，修好後自動再讀。

環境部裁處（`moenv_penalties`）：`.env` 設 `MOENV_API_KEY`（到 data.moenv.gov.tw 免費申請），改完 `docker compose up -d` 讓容器吃到。

AI 整理（財報數字、組織介紹、服務成果、企業夥伴、新聞捐贈、銀行捐贈頁；LK-160）：用 **Anthropic API 金鑰**，照用量付費。
不要用個人 Claude 訂閱的權杖（`CLAUDE_CODE_OAUTH_TOKEN`）跑正式站：消費者條款不允許拿訂閱做自動化服務，
被限制會連你自己日常用的 Claude 一起停。

1. 到 https://platform.claude.com → Settings → Workspaces 開一個 `npofile` workspace。
2. https://platform.claude.com/settings/spend-limits → Workspace limits 選 `npofile`，設 **Monthly spend limit**（建議 50 美元）並開 Email 通知。
   到上限後 API 會拒絕，爬蟲照「沒讀到」處理、隔月或調高上限後接著讀，不會中斷其他抓取。
3. Billing 先儲值（最低 5 美元，可開自動儲值）。
4. 在 `npofile` workspace 裡建 API key（名稱例：`npofile-prod`），貼到主機 `.env` 的 `ANTHROPIC_API_KEY`，
   **同時把 `CLAUDE_CODE_OAUTH_TOKEN=` 那一行刪掉或清空**，然後 `docker compose up -d`。
5. 確認通了：`docker compose exec -u app scheduler claude -p "回答 OK" --tools ""`（印出 OK 就通了）；
   `docker compose exec -u app scheduler claude auth status` 應顯示用 API key。隔天到 Console 的 Usage 看得到 `npofile` 的用量。

每週判讀「搜不到的字」（LK-316）用**另一把**金鑰，設了不影響上面任何 AI 步驟（那些照原本的登入方式）：
在 Console 另開 workspace（例：`npofile-search`）、設每月上限、建金鑰，貼到主機 `.env` 的 `SEARCH_REVIEW_ANTHROPIC_API_KEY`，
再 `docker compose up -d`。每週一 08:00 跑；沒設金鑰就馬上結束。手動跑（在 scheduler 裡）：
`python manage.py review_search_terms --limit 20`（`--dry-run` 只印不寫，照樣花錢；`--limit 0` 不限個數）。
**放金鑰前**：隱私頁要先寫明搜尋字會交給 Claude；而且金鑰一放，下個週一就會自動跑最多 60 個字，要先試跑量單價的話，
同時設 `SEARCH_REVIEW_MAX_PER_RUN=1`（不要設 0，0 是不限），同意費用後再拿掉。
只查 30 天內搜過 2 次以上、不是數字或文號的字；要連冷門字一起補，設 `SEARCH_REVIEW_MIN_SEARCHES=1`。
每個字約 0.05 美元（Sonnet 5.6，2026-12-24 實測；Opus 5.6 約 0.10，換模型設 `SEARCH_REVIEW_MODEL`）。
結果在後台〈搜不到的字判讀〉。`SEARCH_REVIEW_AUTO_APPLY=true` 才會把通過所有檢查的直接設成別名，預設全部等管理員同意。

費用上限靠兩層：Console 的每月上限，以及每次最多處理幾筆（`FINANCIAL_EXTRACT_MAX_PER_RUN` 預設 50 份財報（LK-218）、
`MISSION_SUMMARY_MAX_PER_RUN`、`IMPACT_EXTRACT_MAX_PER_RUN`、`PARTNER_EXTRACT_MAX_PER_RUN`、`NEWS_GIFTS_MAX_PER_RUN`）。
讀出的數字一律進待審核。AI 金鑰只給 scheduler、不給對外的 backend（LK-155），
所以要在 scheduler 裡試；後台「立即試跑」在 backend 跑，不會讀 AI。

記憶體上限（LK-155）：backend、web 各 1g，scheduler 2g（`compose.yaml` 的 `mem_limit`）。
容器被砍會自動重啟；查有沒有被砍：`docker inspect -f '{{.Name}} {{.State.OOMKilled}}' $(docker compose ps -q)`。

## 看紀錄

```bash
docker compose logs -f backend          # Django／gunicorn
docker compose logs -f web              # Next.js
docker compose logs -f scheduler        # 排程（每個工作的完整輸出在 LOG_DIR_HOST）
docker compose logs -f cloudflared
```

## 異地備份（LK-161）

本機備份跟資料庫在同一台機器上：硬碟壞、VM 毀損、被入侵勒索時會一起不見。設好之後，每晚 02:00 本機備份完，
會用 rclone crypt **加密**再上傳一份到 Cloudflare R2（備份含會員 Email 與密碼雜湊），留 30 天。

- 邊讀邊加密直接上傳，主機上不另存加密檔（磁碟不會多佔）；上傳超過 20 分鐘就放棄，不拖到 02:30 的爬蟲。
- 上傳後核對雲端檔案大小；30 天以上的雲端舊檔在上傳成功後才刪。
- 每次結果（成功或失敗在哪一步）記在後台 → **爬蟲執行紀錄**，來源篩「資料庫備份」。
  有設 `HEALTHCHECKS_PING_KEY` 的話失敗另外寄信（`npofile-backup`）。
- 雲端上的檔名是 `db/npofile-日期.dump.bin`（日期看得到，內容加密）；**沒有兩段加密密碼就解不開**。
- 費用：每份約 50MB × 30 份 ≈ 1.5GB，在 R2 每月免費的 10GB 內；下載不收流量費。

### 第一次設定（使用者本人做，約 15 分鐘）

1. Cloudflare 後台 → **R2 Object Storage**（第一次用要啟用 R2，可能要先綁付款方式；10GB 內不收費）。
2. **Create bucket**：名稱 `npofile-backups`，位置選 Automatic。
3. （建議）bucket → Settings → **Bucket lock rules** → Add rule：prefix `db/`、保留 **29 天**。
   萬一主機被入侵、金鑰被偷，對方也刪不掉 29 天內的備份（同一天手動重跑第二次會上傳失敗，屬正常）。
4. R2 首頁 → **Manage API tokens** → Create API token：權限 **Object Read & Write**、
   **只限 `npofile-backups` 這個 bucket**、不設到期。建好畫面上會顯示 Access Key ID、Secret Access Key
   （只顯示一次），R2 首頁右側有 Account ID。
5. 在主機產生兩段加密密碼（各跑一次）：`openssl rand -base64 32`。
6. **把 R2 的三個值與兩段密碼一起存進你的密碼管理器**：主機整台壞掉時，只有它們能把備份拿回來、解開。
7. 編輯主機的 `.env`（`~/npofile/.env`）填上：
   ```
   BACKUP_R2_ACCOUNT_ID=…
   BACKUP_R2_ACCESS_KEY_ID=…
   BACKUP_R2_SECRET_ACCESS_KEY=…
   BACKUP_CRYPT_PASSWORD=…（第 5 步第一段）
   BACKUP_CRYPT_SALT=…（第 5 步第二段）
   ```
   存檔後 `docker compose up -d`（新版映像檔才有 rclone：要等這版上 prod、自動更新換好之後）。
8. 手動跑一次確認：
   `docker compose exec -u app scheduler /app/deploy/run-job.sh backup /app/deploy/backup-db.sh`
   → 最後印「已加密上傳」；後台爬蟲執行紀錄「資料庫備份」多一筆成功；Cloudflare 的 bucket 裡看得到 `db/npofile-今天.dump.bin`。

只設了位置、沒設兩段密碼：**不上傳、記成失敗**（不會把沒加密的備份傳出去），本機備份照常。
不用 R2 時可以改設 `BACKUP_RCLONE_REMOTE`（自己用 rclone 設好的位置），一樣會先加密。

### 從異地拿回備份

```bash
docker compose exec -u app scheduler /app/deploy/backup-db.sh list                         # 雲端有哪幾天
docker compose exec -u app scheduler /app/deploy/backup-db.sh fetch latest /backups/restore  # 或指定檔名 npofile-2026-12-02.dump
# 檔案在 $BACKUP_DIR_HOST/restore/ 底下（容器裡是 /backups/restore/），已解密並確認讀得出組織資料；接著照下面〈從備份還原〉
```

**整台機器沒了**：在新機器照本文件裝好 repo，`.env` 填回密碼管理器裡的 R2 三個值與兩段密碼，然後
（備份檔在手上的話，放進 `BACKUP_DIR_HOST` 就好，不用 `fetch`）：

```bash
docker compose up -d --wait db
docker compose build backend      # scheduler 用的是同一個映像檔，新機器要先建
docker compose run --rm --no-deps -T -e RUN_CLASSIFY=0 scheduler /app/deploy/backup-db.sh fetch latest /backups/restore
docker compose run --rm --no-deps -T -e RUN_CLASSIFY=0 scheduler /app/deploy/backup-db.sh restore /backups/restore/npofile-日期.dump npofile   # 新機器的 npofile 還是空的，直接還原進去
docker compose up -d --build
```

最後一行之前不要啟動 `backend`：它一啟動就會在 `npofile` 建資料表，之後就不是空的了（已經啟動過就照〈從備份還原〉換名）。

### 還原演練（每季一次，還原到另一個空資料庫，不碰正式的）

```bash
docker compose exec -T scheduler ls -lh /backups                 # 挑一份，下面的「日期」換掉
docker compose run --rm --no-deps -T -e RUN_CLASSIFY=0 scheduler /app/deploy/backup-db.sh restore /backups/npofile-日期.dump npofile_restore_test
docker compose exec -T db dropdb -U npofile npofile_restore_test   # 看完就刪，不然一直佔磁碟
```

- 第二行會自己建資料庫、還原、逐表核對筆數，最後印「跟備份檔完全相同」才算過。筆數是跟**備份檔**比，
  不是跟正式站現在比：備份之後正式站還在增減，本來就會不一樣。
- 磁碟要多留一份資料庫的空間（2026-12-26 正式站約 1.4GB）。避開 02:00 備份與 02:30 爬蟲。
- 有設機器外備份時，也要演練從機器外拿回來的那份：先照上面 `fetch latest /backups/restore`，
  檔案路徑改成 `/backups/restore/npofile-日期.dump`，做完再 `docker compose exec -T -u app scheduler rm -r /backups/restore`。
- 每次推送 GitHub 也會用真的容器把這裡與〈從備份還原〉的指令跑一遍（`.github/workflows/docker.yml`）。

2026-12-26 演練紀錄（LK-341，本機 PostgreSQL 16.16＋17.12 版工具）：正式站當天 02:00 的備份（358MB，下載後雜湊值相同）
用 `backup-db.sh restore` 還原到新資料庫，**83 張表、2,130,758 筆，逐表跟備份檔完全相同**，在 Windows 開發機花 6 分 24 秒。
其中組織 102,385、捐款紀錄 758,077、捐款人 55,667、審核佇列 312,598、帳號 28。接著套用備份之後才上線的 2 個資料庫更新，
後端 `/api/stats` 正常回應；索引與限制都有效、捐款紀錄的流水號接得上。備份檔與演練資料庫已刪除。
文件裡的 `docker compose` 指令（含停服務換名字）是在 GitHub 的 x86 與 ARM64 機器上用測試資料跑過，沒有在正式站跑。

2026-12-02 演練紀錄（LK-161，本機）：43MB 的備份加密上傳到假的雲端位置（rclone local）→ 刪掉本機那份 →
`fetch latest` 下載解密 → 還原到新資料庫，組織 102,079、捐款紀錄 7,750、捐款人 1,894、審核佇列 216,739、帳號 3，
與原資料庫完全相同；錯的密碼解不開；雲端上的檔案開頭是 `RCLONE`（加密），不是 PostgreSQL 的 `PGDMP`。

## 從備份還原

先還原到新的資料庫、核對過筆數，再跟正式的換名字。還原失敗時正式的完全沒被動到；換上去才發現不對，也能換回來。

```bash
# 1. 還原到 npofile_restore（網站照常開著）。最後要看到「跟備份檔完全相同」，沒看到就停在這裡；
#    失敗要重來，先 docker compose exec -T db dropdb -U npofile npofile_restore
docker compose exec -T scheduler ls -lh /backups
docker compose run --rm --no-deps -T -e RUN_CLASSIFY=0 scheduler /app/deploy/backup-db.sh restore /backups/npofile-日期.dump npofile_restore

# 2. 停掉會連資料庫的服務，換名字
docker compose stop backend web scheduler
docker compose exec -T db psql -U npofile -d postgres -v ON_ERROR_STOP=1 --single-transaction \
  -c "alter database npofile rename to npofile_before_restore" \
  -c "alter database npofile_restore rename to npofile"
docker compose up -d --wait backend web scheduler

# 3. 網站看過沒問題，隔幾天再刪掉換下來的那份
docker compose exec -T db dropdb -U npofile npofile_before_restore
```

- 備份那一刻之後的資料（新抓的、留言、審核結果）不在還原後的資料庫裡，都還在 `npofile_before_restore`，要撈就在第 3 步之前撈。
- 換名字時說「is being accessed by other users」：還有東西連著（例如自動更新剛好把服務拉起來），再 `stop` 一次重跑那行。
  兩個改名是同一次交易，不會只換一半。
- 要換回來：一樣先 `stop`，把 `npofile` 改名成別的、`npofile_before_restore` 改回 `npofile`，再 `up`。
- **不要在 `db` 容器裡用 `pg_restore`**：備份是 `scheduler` 的 17 版匯出的，`db` 的 16 版讀不了，會說
  `unsupported version (1.16) in file header`。17 版的 `pg_restore` 直接還原到 16 版也會報一個錯（16 版不認得
  `transaction_timeout`），`backup-db.sh restore` 已經處理掉（LK-341）。
