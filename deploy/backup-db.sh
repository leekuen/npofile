#!/usr/bin/env bash
# 資料庫每日備份：pg_dump 成一個檔 → 檢查讀得回來 → 刪掉太舊的 →（有設的話）加密後複製一份到機器外。
# 由 crontab 透過 run-job.sh 每天跑；手動跑：sudo -iu npofile ~/app/deploy/backup-db.sh
#   Docker 模式：docker compose exec -u app scheduler /app/deploy/run-job.sh backup /app/deploy/backup-db.sh
#
# 另外三個用法（還原用，LK-161、LK-341）：
#   backup-db.sh list                       列出機器外的備份（解密後的檔名與大小）
#   backup-db.sh fetch <檔名|latest> <資料夾>   從機器外下載一份、解密到資料夾裡（之後用 restore 還原）
#   backup-db.sh restore <備份檔> <資料庫名>    還原到同一台資料庫主機上「空的」資料庫（沒有就建），再逐表核對筆數；
#                                           裡面已經有資料表就拒絕，所以不會蓋掉正在用的。換成正式的見 docker/README.md
#
# 設定讀環境變數，沒有再讀 server/.env（只有 DATABASE_URL 是必填）：
#   BACKUP_DIR=/home/npofile/backups      本機備份放哪
#   BACKUP_KEEP_DAYS=14                   本機留幾天
#   機器外（LK-161，備份含會員 Email 與密碼雜湊，一律先加密再上傳；沒設密碼就不上傳、算失敗）：
#   BACKUP_R2_ACCOUNT_ID / BACKUP_R2_ACCESS_KEY_ID / BACKUP_R2_SECRET_ACCESS_KEY / BACKUP_R2_BUCKET
#                                         Cloudflare R2；設了帳號 ID 就用 R2（路徑 <bucket>/db）
#   BACKUP_RCLONE_REMOTE=remote:路徑       不用 R2 時：自己在 rclone 設好的位置
#   BACKUP_CRYPT_PASSWORD / BACKUP_CRYPT_SALT   rclone crypt 的兩段密碼（原文；遺失就解不開，另存在密碼管理器）
#   BACKUP_REMOTE_KEEP_DAYS=30            機器外留幾天
#   BACKUP_RECORD_CMD                     每次結果要交給誰記錄（Docker 模式：寫進後台「爬蟲執行紀錄」，來源「資料庫備份」）
set -euo pipefail
umask 077

APP_ENV="${APP_ENV:-/home/npofile/app/server/.env}"

env_get() {
  [ -f "$APP_ENV" ] || return 0
  sed -n "s/^[[:space:]]*$1[[:space:]]*=//p" "$APP_ENV" | tail -n 1 | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e "s/^[\"']//" -e "s/[\"']\$//"
}
setting() { local v="${!1:-}"; [ -n "$v" ] || v=$(env_get "$1"); echo "${v:-$2}"; }

db_url=$(setting DATABASE_URL "")
dir=$(setting BACKUP_DIR "$HOME/backups")
keep=$(setting BACKUP_KEEP_DAYS 14)
remote=$(setting BACKUP_RCLONE_REMOTE "")
remote_keep=$(setting BACKUP_REMOTE_KEEP_DAYS 30)
record_cmd=$(setting BACKUP_RECORD_CMD "")
upload_timeout=$(setting BACKUP_UPLOAD_TIMEOUT 20m)  # 02:30 爬蟲開始前一定要收手（W3）

# ── 機器外位置：R2 與加密層都用環境變數設定 rclone，不用設定檔 ──
r2_account=$(setting BACKUP_R2_ACCOUNT_ID "")
if [ -n "$r2_account" ]; then
  export RCLONE_CONFIG_NPOFILER2_TYPE=s3
  export RCLONE_CONFIG_NPOFILER2_PROVIDER=Cloudflare
  export RCLONE_CONFIG_NPOFILER2_ENDPOINT="https://${r2_account}.r2.cloudflarestorage.com"
  RCLONE_CONFIG_NPOFILER2_ACCESS_KEY_ID=$(setting BACKUP_R2_ACCESS_KEY_ID "")
  RCLONE_CONFIG_NPOFILER2_SECRET_ACCESS_KEY=$(setting BACKUP_R2_SECRET_ACCESS_KEY "")
  export RCLONE_CONFIG_NPOFILER2_ACCESS_KEY_ID RCLONE_CONFIG_NPOFILER2_SECRET_ACCESS_KEY
  export RCLONE_CONFIG_NPOFILER2_NO_CHECK_BUCKET=true  # 金鑰只給這個 bucket 的權限，不能建 bucket
  remote="npofiler2:$(setting BACKUP_R2_BUCKET npofile-backups)/db"
fi
target=""
crypt_ready() {
  local pw salt
  pw=$(setting BACKUP_CRYPT_PASSWORD "")
  salt=$(setting BACKUP_CRYPT_SALT "")
  if [ -z "$pw" ] || [ -z "$salt" ]; then
    echo "設了機器外位置（${remote}）卻沒設 BACKUP_CRYPT_PASSWORD／BACKUP_CRYPT_SALT：備份含會員 Email，不加密不上傳" >&2
    return 1
  fi
  export RCLONE_CONFIG_NPOFILECRYPT_TYPE=crypt
  export RCLONE_CONFIG_NPOFILECRYPT_REMOTE="$remote"
  # 檔名不加密（雲端後台看得到每天一份 npofile-日期.dump.bin），內容加密；密碼從 stdin 給，不出現在行程清單
  export RCLONE_CONFIG_NPOFILECRYPT_FILENAME_ENCRYPTION=off
  RCLONE_CONFIG_NPOFILECRYPT_PASSWORD=$(printf '%s' "$pw" | rclone obscure -)
  RCLONE_CONFIG_NPOFILECRYPT_PASSWORD2=$(printf '%s' "$salt" | rclone obscure -)
  export RCLONE_CONFIG_NPOFILECRYPT_PASSWORD RCLONE_CONFIG_NPOFILECRYPT_PASSWORD2
  target="npofilecrypt:"
}

# ── 還原用：list／fetch ──
case "${1:-}" in
  list | fetch)
    [ -n "$remote" ] || { echo "沒設機器外位置（BACKUP_R2_ACCOUNT_ID 或 BACKUP_RCLONE_REMOTE）" >&2; exit 1; }
    crypt_ready
    if [ "$1" = list ]; then
      rclone lsl --include 'npofile-*.dump' "$target" | sort -k4
      exit 0
    fi
    name=${2:-}; dest=${3:-}
    [ -n "$name" ] && [ -n "$dest" ] || { echo "用法：backup-db.sh fetch <檔名|latest> <資料夾>" >&2; exit 2; }
    if [ "$name" = latest ]; then
      name=$(rclone lsf --files-only --include 'npofile-*.dump' "$target" | sort | tail -n 1)
      [ -n "$name" ] || { echo "機器外沒有任何備份" >&2; exit 1; }
    fi
    mkdir -p "$dest"
    rclone copy --include "$name" "$target" "$dest"
    [ -s "$dest/$name" ] || { echo "下載不到 $name" >&2; exit 1; }
    pg_restore --list "$dest/$name" | grep -q "TABLE DATA public orgs_organization" \
      || { echo "$name 解密後讀不出組織資料（密碼不對或檔案壞了）" >&2; exit 1; }
    echo "$dest/$name"
    exit 0
    ;;
  restore)
    file=${2:-}; name=${3:-}
    [ -n "$file" ] && [ -n "$name" ] || { echo "用法：backup-db.sh restore <備份檔> <資料庫名>" >&2; exit 2; }
    [[ "$name" =~ ^[a-z_][a-z0-9_]*$ ]] || { echo "資料庫名只能用小寫英數與底線：$name" >&2; exit 2; }
    [ -r "$file" ] || { echo "讀不到備份檔：$file" >&2; exit 1; }
    case "$db_url" in
      postgres://* | postgresql://*) ;;
      *) echo "DATABASE_URL 沒設或不是 PostgreSQL（${APP_ENV}），不知道要還原到哪台" >&2; exit 1 ;;
    esac
    query=""; case "$db_url" in *\?*) query="?${db_url#*\?}" ;; esac
    base=${db_url%%\?*}
    target_url="${base%/*}/${name}${query}"
    run_sql() { psql --no-psqlrc --quiet --tuples-only --no-align --set=ON_ERROR_STOP=1 "$@"; }
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT

    # 先把整份讀完再動資料庫：壞檔在這裡就停；順便數出每張表該有幾筆，還原後拿來核對
    echo "==> 檢查備份檔 $file"
    pg_restore --list "$file" >"$tmp/list"
    grep -q "TABLE DATA public orgs_organization" "$tmp/list" \
      || { echo "備份檔裡找不到 orgs_organization 的資料，不還原" >&2; exit 1; }
    pg_restore --data-only --file=- "$file" | LC_ALL=C awk '
      t != "" { if ($0 == "\\.") { print t, n; t = "" } else n++; next }
      /^COPY .* FROM stdin;$/ { t = $2; n = 0 }' | LC_ALL=C sort >"$tmp/want"
    [ -s "$tmp/want" ] || { echo "備份檔裡讀不出任何資料表的內容，不還原" >&2; exit 1; }

    if [ "$(run_sql --dbname="$db_url" --command="select count(*) from pg_database where datname = '$name'")" = 0 ]; then
      echo "==> 建立資料庫 $name"
      run_sql --dbname="$db_url" --command="create database \"$name\""
    fi
    if [ "$(run_sql --dbname="$target_url" --command="select count(*) from pg_tables where schemaname = 'public'")" != 0 ]; then
      echo "資料庫 $name 裡已經有資料表，不覆蓋：換一個名字，或確定不要了先 dropdb" >&2
      exit 1
    fi

    # 備份工具是 17 版、資料庫是 16 版：17 版會在開頭寫 SET transaction_timeout，16 版不認得這個設定，
    # 直接用 pg_restore 還原會報錯，所以先拿掉那一行（只看開頭的設定區，不碰資料）再交給 psql。
    # 整份一次交易：SQL 出錯就全部不算。pg_restore 自己中途死掉時 psql 分不出來、會留下半份，
    # 但 pipefail 會讓這裡以失敗結束；重跑前要先把那個資料庫 dropdb
    echo "==> 還原到 $name"
    pg_restore --no-owner --no-privileges --file=- "$file" \
      | LC_ALL=C sed '1,60{/^SET transaction_timeout = 0;$/d;}' \
      | run_sql --dbname="$target_url" --single-transaction --file=- >/dev/null
    run_sql --dbname="$target_url" --command="analyze"

    echo "==> 逐表核對筆數"
    while read -r table _; do
      echo "select '$table', count(*) from $table;"
    done <"$tmp/want" >"$tmp/count.sql"
    run_sql --dbname="$target_url" --field-separator=' ' --file="$tmp/count.sql" | LC_ALL=C sort >"$tmp/got"
    if ! diff "$tmp/want" "$tmp/got" >"$tmp/diff"; then
      echo "筆數對不上（< 備份檔、> 還原後），這個資料庫不能用：" >&2
      cat "$tmp/diff" >&2
      exit 1
    fi
    cat "$tmp/got"
    echo "==> 完成：$(wc -l <"$tmp/got" | tr -d ' ') 張表、共 $(awk '{ s += $2 } END { print s }' "$tmp/got") 筆，跟備份檔完全相同"
    exit 0
    ;;
  "") ;;
  *) echo "用法：backup-db.sh [list | fetch <檔名|latest> <資料夾> | restore <備份檔> <資料庫名>]" >&2; exit 2 ;;
esac

# ── 每日備份 ──
step="開始"
summary=""
record_result() {  # 結果交給 BACKUP_RECORD_CMD（後台看得到）；記錄失敗不影響備份本身的結束碼
  [ -n "$record_cmd" ] || return 0
  $record_cmd "$@" >/dev/null 2>&1 || echo "!!! 寫不進後台紀錄（${record_cmd}）" >&2
}
finish() {
  local code=$?
  rm -f "${partial:-}"
  if [ "$code" -eq 0 ]; then
    record_result --status success --note "$summary"
  else
    record_result --status failed --note "失敗在「${step}」（結束碼 ${code}）；${summary}"
  fi
}
trap finish EXIT

case "$db_url" in
  postgres://* | postgresql://*) ;;
  *) step="讀設定"; echo "DATABASE_URL 沒設或不是 PostgreSQL（${APP_ENV}），沒有東西可備份" >&2; exit 1 ;;
esac

mkdir -p "$dir"
file="$dir/npofile-$(date +%F).dump"
partial="$file.partial"

step="本機備份"
echo "==> 備份到 $file"
pg_dump --format=custom --no-owner --no-privileges --dbname="$db_url" --file="$partial"

# 檢查：檔案讀得回來，而且真的有組織資料表的內容（避免連到空的資料庫也算成功）
listing=$(pg_restore --list "$partial")
if ! grep -q "TABLE DATA public orgs_organization" <<<"$listing"; then
  echo "備份檔裡找不到 orgs_organization 的資料，可能連錯資料庫，這份不算數" >&2
  exit 1
fi
mv -f "$partial" "$file"
size=$(wc -c <"$file" | tr -d ' ')
echo "    大小 $(du -h "$file" | cut -f1)，含 $(grep -c 'TABLE DATA' <<<"$listing") 張表的資料"
summary="本機 $(du -h "$file" | cut -f1)（留 ${keep} 天）"

step="刪本機舊備份"
echo "==> 刪除本機超過 $keep 天的備份"
find "$dir" -maxdepth 1 -name 'npofile-*.dump' -mtime +"$((keep - 1))" -print -delete

if [ -z "$remote" ]; then
  echo "    沒設機器外位置：備份只在這台機器上，機器整台壞掉就一起沒了"
  summary="${summary}；機器外：沒設定（只有本機）"
  echo "==> 完成"
  exit 0
fi

step="加密設定"
crypt_ready
name=$(basename "$file")
step="上傳到機器外"
echo "==> 加密後複製到機器外：${remote}（rclone crypt，邊讀邊加密，不另存加密檔）"
# 上傳中斷會自己重試；超過 BACKUP_UPLOAD_TIMEOUT 就放棄（算失敗），不拖到 02:30 的爬蟲
timeout "$upload_timeout" rclone copy --retries 3 --low-level-retries 10 --stats-one-line --stats 0 "$file" "$target"

step="確認機器外的檔案"
remote_size=$(rclone size --json --include "$name" "$target" | sed -n 's/.*"bytes":\([0-9]*\).*/\1/p')
if [ "$remote_size" != "$size" ]; then
  echo "機器外的 ${name} 大小（${remote_size:-沒有}）跟本機（${size}）對不上" >&2
  exit 1
fi
echo "    機器外 $name 大小對得上（$size bytes）"

step="刪機器外舊備份"
echo "==> 刪除機器外超過 $remote_keep 天的備份"
rclone delete --min-age "${remote_keep}d" --include 'npofile-*.dump' "$target"
summary="${summary}；機器外：已加密上傳 ${name}（留 ${remote_keep} 天）"
echo "==> 完成"
