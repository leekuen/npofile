#!/usr/bin/env bash
# run-job.sh 與 backup-db.sh 的測試（LK-12）。不需要 PostgreSQL、不連外網：
# 通知送到本機假的 Healthchecks，pg_dump／pg_restore／rclone 換成假的指令。
#   bash deploy/jobs-test.sh
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'kill "$srv" 2>/dev/null; rm -rf "$work"' EXIT
pass=0 fail=0
ok() { echo "  ✅ $1"; pass=$((pass + 1)); }
bad() { echo "  ❌ $1"; fail=$((fail + 1)); }
check() { if eval "$2"; then ok "$1"; else bad "$1"; fi; }

PY=$(command -v python3 || command -v python)

# ── 假的 Healthchecks：每個請求記一行「路徑 內容」 ──
port_file="$work/port"
"$PY" - "$work/pings" "$port_file" <<'EOF' &
import http.server, sys
log, port_file = sys.argv[1], sys.argv[2]
class H(http.server.BaseHTTPRequestHandler):
    def _rec(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n).decode("utf-8", "replace").replace("\n", "|")
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"{self.path} {body}\n")
        self.send_response(200); self.end_headers(); self.wfile.write(b"OK")
    do_GET = do_POST = _rec
    def log_message(self, *a): pass
s = http.server.HTTPServer(("127.0.0.1", 0), H)
open(port_file, "w").write(str(s.server_port))
s.serve_forever()
EOF
srv=$!
for _ in $(seq 50); do [ -s "$port_file" ] && break; sleep 0.1; done
export HEALTHCHECKS_BASE="http://127.0.0.1:$(cat "$port_file")"
export LOG_DIR="$work/logs" APP_ENV="$work/.env"
: >"$work/pings"

echo "run-job.sh"
printf 'HEALTHCHECKS_PING_KEY="abc123"\n' >"$APP_ENV"

bash "$here/run-job.sh" demo bash -c 'echo 抓到 5 筆'
code=$?
check "成功：結束碼 0" '[ "$code" -eq 0 ]'
check "成功：先回報開始（並自動建立 check）" 'grep -q "^/abc123/npofile-demo/start?create=1 " "$work/pings"'
check "成功：回報 /0 並附上輸出" 'grep -q "^/abc123/npofile-demo/0 抓到 5 筆" "$work/pings"'
check "成功：輸出寫進紀錄檔" 'grep -q "抓到 5 筆" "$LOG_DIR/demo.log"'

: >"$work/pings"
bash "$here/run-job.sh" demo bash -c 'echo 連線逾時 >&2; exit 3'
code=$?
check "失敗：結束碼照指令的（3）" '[ "$code" -eq 3 ]'
check "失敗：回報 /3，錯誤訊息（stderr）在通知內容裡" 'grep -q "^/abc123/npofile-demo/3 連線逾時" "$work/pings"'
check "失敗：紀錄檔記下結束碼" 'grep -q "結束碼 3" "$LOG_DIR/demo.log"'

: >"$work/pings"
rm -f "$APP_ENV"
bash "$here/run-job.sh" quiet bash -c 'exit 1'
code=$?
check "沒設 key：照樣跑、結束碼照傳" '[ "$code" -eq 1 ]'
check "沒設 key：不送任何通知" '[ ! -s "$work/pings" ]'
check "沒設 key：紀錄檔提醒這次失敗沒人知道" 'grep -q "不會通知任何人" "$LOG_DIR/quiet.log"'

printf 'HEALTHCHECKS_PING_KEY=abc123\n' >"$APP_ENV"
HEALTHCHECKS_BASE="http://127.0.0.1:1" bash "$here/run-job.sh" offline bash -c 'exit 0' 2>/dev/null
code=$?
check "通知送不出去：工作本身不算失敗" '[ "$code" -eq 0 ]'
check "通知送不出去：紀錄檔留一行" 'grep -q "通知送不出去" "$LOG_DIR/offline.log"'

echo "backup-db.sh"
bin="$work/bin"
mkdir -p "$bin"
# 假的 pg_dump：記下收到的參數，寫一個假備份檔；EMPTY_DB=1 時備份裡沒有組織資料
cat >"$bin/pg_dump" <<'EOF'
#!/usr/bin/env bash
echo "$@" >>"$FAKE_LOG"
for a in "$@"; do case $a in --file=*) out=${a#--file=} ;; esac; done
if [ -n "${EMPTY_DB:-}" ]; then echo "x" >"$out"; else echo "TABLE DATA public orgs_organization" >"$out"; fi
EOF
cat >"$bin/pg_restore" <<'EOF'
#!/usr/bin/env bash
# --list：印檔案內容當目錄；--data-only：兩張表的資料（一筆長得像結尾、一筆長得像開頭）；其他：整份還原用的 SQL
case "$*" in
  *--list*) cat "$2"; echo "; TABLE DATA public crawling_crawlrun" ;;
  *)
    [ -z "${TRUNCATED:-}" ] || { echo "could not read from input file: end of file" >&2; exit 1; }
    case "$*" in *--data-only*) ;; *) printf 'SET lock_timeout = 0;\nSET transaction_timeout = 0;\n' ;; esac
    printf '%s\n' 'COPY public.orgs_organization (id, name) FROM stdin;' '1	a' '2	\\.' '3	COPY public.x (id) FROM stdin;' '\.' \
      'COPY public.empty_table (id) FROM stdin;' '\.' ;;
esac
EOF
# 假的 psql：記下參數；送進來的 SQL 存到 SQL_LOG；RESTORED 是還原後核對時要回的筆數
cat >"$bin/psql" <<'EOF'
#!/usr/bin/env bash
echo "psql $*" >>"$FAKE_LOG"
case "$*" in
  *pg_database*) echo "${DB_EXISTS:-0}" ;;
  *pg_tables*) echo "${TABLES:-0}" ;;
  *--file=-*) cat >"$SQL_LOG" ;;
  *count.sql*) printf '%s\n' "public.orgs_organization ${RESTORED:-3}" "public.empty_table 0" ;;
esac
EOF
# 假的 rclone：記下參數與加密層設定；obscure 讀 stdin；size 回報 FAKE_SIZE_FILE 的大小（FAKE_SIZE 可以故意給錯）
cat >"$bin/rclone" <<'EOF'
#!/usr/bin/env bash
echo "rclone $* | crypt=${RCLONE_CONFIG_NPOFILECRYPT_REMOTE:-} fn=${RCLONE_CONFIG_NPOFILECRYPT_FILENAME_ENCRYPTION:-} r2=${RCLONE_CONFIG_NPOFILER2_ENDPOINT:-}" >>"$FAKE_LOG"
case $1 in
  obscure) echo "obscured-$(cat | wc -c)" ;;
  size) echo "{\"count\":1,\"bytes\":${FAKE_SIZE:-$(wc -c <"$FAKE_SIZE_FILE" | tr -d ' ')},\"sizeless\":0}" ;;
esac
EOF
# 假的後台紀錄：記下收到的參數
cat >"$bin/record" <<'EOF'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$RECORD_LOG"
EOF
chmod +x "$bin"/*
export PATH="$bin:$PATH" FAKE_LOG="$work/fake.log"
bdir="$work/backups"
printf 'DATABASE_URL=postgres://npofile:p@ss&w0rd@localhost:5432/npofile\nBACKUP_DIR=%s\nBACKUP_KEEP_DAYS=3\n' "$bdir" >"$APP_ENV"
mkdir -p "$bdir"
touch -d "10 days ago" "$bdir/npofile-2000-01-01.dump"
touch -d "1 day ago" "$bdir/npofile-2000-01-09.dump"

out=$(bash "$here/backup-db.sh" 2>&1)
code=$?
today="$bdir/npofile-$(date +%F).dump"
check "備份：成功" '[ "$code" -eq 0 ]'
check "備份：今天的檔案在，沒有殘留 .partial" '[ -s "$today" ] && ! ls "$bdir"/*.partial >/dev/null 2>&1'
check "備份：密碼有特殊字元也原封不動交給 pg_dump" 'grep -q -- "--dbname=postgres://npofile:p@ss&w0rd@localhost:5432/npofile" "$FAKE_LOG"'
check "備份：超過保留天數的舊檔刪掉" '[ ! -e "$bdir/npofile-2000-01-01.dump" ]'
check "備份：保留天數內的舊檔留著" '[ -e "$bdir/npofile-2000-01-09.dump" ]'
check "備份：沒設機器外位置時提醒" 'grep -q "只在這台機器上" <<<"$out"'
check "備份：沒設機器外位置就不呼叫 rclone" '! grep -q rclone "$FAKE_LOG"'

rm -f "$today"
out=$(EMPTY_DB=1 bash "$here/backup-db.sh" 2>&1)
code=$?
check "空資料庫：算失敗" '[ "$code" -ne 0 ]'
check "空資料庫：不留下不算數的備份" '[ ! -e "$today" ] && ! ls "$bdir"/*.partial >/dev/null 2>&1'

export RECORD_LOG="$work/record.log" BACKUP_RECORD_CMD="record" FAKE_SIZE_FILE="$today"
base_env=$(cat "$APP_ENV")
printf '%s\nBACKUP_RCLONE_REMOTE=spaces:bk/db\n' "$base_env" >"$APP_ENV"
: >"$FAKE_LOG"; : >"$RECORD_LOG"
out=$(bash "$here/backup-db.sh" 2>&1)
code=$?
check "機器外沒設加密密碼：算失敗（含會員 Email，不加密不上傳）" '[ "$code" -ne 0 ] && grep -q "不加密不上傳" <<<"$out"'
check "機器外沒設加密密碼：不上傳" '! grep -q "rclone copy" "$FAKE_LOG"'
check "機器外沒設加密密碼：本機備份照樣留著" '[ -s "$today" ]'
check "機器外沒設加密密碼：後台記一筆失敗，寫出卡在哪一步" 'grep -q -- "--status failed --note 失敗在「加密設定」" "$RECORD_LOG"'

printf '%s\nBACKUP_RCLONE_REMOTE=spaces:bk/db\nBACKUP_CRYPT_PASSWORD=pw-秘密-1\nBACKUP_CRYPT_SALT=salt-秘密-2\n' "$base_env" >"$APP_ENV"
: >"$FAKE_LOG"; : >"$RECORD_LOG"
bash "$here/backup-db.sh" >/dev/null 2>&1
code=$?
check "機器外：成功" '[ "$code" -eq 0 ]'
check "機器外：經過加密層上傳今天的檔案（加密層接在 spaces:bk/db 上，檔名不加密）" 'grep -q "rclone copy .* $today npofilecrypt: | crypt=spaces:bk/db fn=off" "$FAKE_LOG"'
check "機器外：密碼不出現在 rclone 的參數裡" '! grep -q "秘密" "$FAKE_LOG"'
check "機器外：上傳後核對大小" 'grep -q "rclone size --json --include npofile-$(date +%F).dump npofilecrypt:" "$FAKE_LOG"'
check "機器外：刪掉機器外 30 天以上的" 'grep -q "rclone delete --min-age 30d --include npofile-\*.dump npofilecrypt:" "$FAKE_LOG"'
check "機器外：後台記一筆成功，寫出上傳了哪個檔" 'grep -q -- "--status success --note .*已加密上傳 npofile-$(date +%F).dump（留 30 天）" "$RECORD_LOG"'

: >"$FAKE_LOG"; : >"$RECORD_LOG"
FAKE_SIZE=1 bash "$here/backup-db.sh" >/dev/null 2>&1
code=$?
check "機器外大小對不上：算失敗" '[ "$code" -ne 0 ]'
check "機器外大小對不上：不刪機器外的舊備份" '! grep -q "rclone delete" "$FAKE_LOG"'
check "機器外大小對不上：後台記失敗在「確認機器外的檔案」" 'grep -q "失敗在「確認機器外的檔案」" "$RECORD_LOG"'

: >"$FAKE_LOG"
BACKUP_RECORD_CMD="false" bash "$here/backup-db.sh" >/dev/null 2>&1
check "後台紀錄寫不進去：備份本身照樣算成功" '[ $? -eq 0 ]'

printf '%s\nBACKUP_R2_ACCOUNT_ID=acct123\nBACKUP_R2_ACCESS_KEY_ID=k\nBACKUP_R2_SECRET_ACCESS_KEY=s\nBACKUP_CRYPT_PASSWORD=p\nBACKUP_CRYPT_SALT=q\n' "$base_env" >"$APP_ENV"
: >"$FAKE_LOG"
bash "$here/backup-db.sh" >/dev/null 2>&1
check "R2：設了帳號 ID 就上傳到 R2 的 npofile-backups/db（經過加密層）" 'grep -q "rclone copy .*npofilecrypt: | crypt=npofiler2:npofile-backups/db fn=off r2=https://acct123.r2.cloudflarestorage.com" "$FAKE_LOG"'

: >"$FAKE_LOG"
bash "$here/backup-db.sh" list >/dev/null 2>&1
check "還原：list 列出機器外的備份" 'grep -q "rclone lsl --include npofile-\*.dump npofilecrypt:" "$FAKE_LOG"'
unset BACKUP_RECORD_CMD

echo "backup-db.sh restore（LK-341）"
printf 'DATABASE_URL=postgres://npofile:p@ss&w0rd@localhost:5432/npofile?sslmode=disable\n' >"$APP_ENV"
export SQL_LOG="$work/restore.sql"
restore() { : >"$FAKE_LOG"; rm -f "$SQL_LOG"; out=$(bash "$here/backup-db.sh" restore "$today" "${1-restore_test}" 2>&1); code=$?; }
restore
check "還原：成功，印出跟備份檔相同" '[ "$code" -eq 0 ] && grep -q "2 張表、共 3 筆，跟備份檔完全相同" <<<"$out"'
check "還原：沒有這個資料庫就建" 'grep -q "create database \"restore_test\"" "$FAKE_LOG"'
check "還原：寫進指定的資料庫、整份一次交易" 'grep -q -- "--dbname=postgres://npofile:p@ss&w0rd@localhost:5432/restore_test?sslmode=disable --single-transaction --file=-" "$FAKE_LOG"'
check "還原：拿掉 16 版不認得的 transaction_timeout，其他原封不動" '! grep -q transaction_timeout "$SQL_LOG" && grep -q "SET lock_timeout" "$SQL_LOG" && [ "$(wc -l <"$SQL_LOG")" -eq 8 ]'
RESTORED=2 restore
check "還原：筆數對不上算失敗" '[ "$code" -ne 0 ] && grep -q "筆數對不上" <<<"$out"'
DB_EXISTS=1 TABLES=40 restore npofile
check "還原：已經有資料表就拒絕，什麼都不寫" '[ "$code" -ne 0 ] && [ ! -e "$SQL_LOG" ] && ! grep -q "create database" "$FAKE_LOG"'
TRUNCATED=1 restore
check "還原：備份檔讀到一半斷掉，動資料庫之前就停" '[ "$code" -ne 0 ] && ! grep -q psql "$FAKE_LOG"'
restore 'x"; drop database npofile; --'
check "還原：奇怪的資料庫名不收" '[ "$code" -eq 2 ] && ! grep -q psql "$FAKE_LOG"'
restore ""
check "還原：沒給資料庫名就停" '[ "$code" -eq 2 ]'

printf 'DATABASE_URL=\n' >"$APP_ENV"
bash "$here/backup-db.sh" >/dev/null 2>&1
check "沒設 DATABASE_URL（還在用 SQLite）：算失敗" '[ $? -ne 0 ]'

echo
echo "通過 ${pass}、失敗 ${fail}"
[ "$fail" -eq 0 ]
