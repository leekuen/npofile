#!/usr/bin/env bash
# dev-db.sh — 本機開發的 PostgreSQL 資料庫：每棵工作樹一個，從同一份範本複製（LK-75）。
#
# 前提：server/.env 的 DATABASE_URL 寫成 postgres://<帳號>:<密碼>@localhost:5432/npofile_{worktree}
#       （settings.py 會把 {worktree} 換成這棵樹的代號：.claude/worktrees/LK-75 → lk_75，主目錄 → main），
#       帳號要有 CREATEDB 權限，範本庫 npofile_template 的擁有者是同一個帳號。
#
#   scripts/dev-db.sh                 # = create：這棵樹的資料庫還沒有就從範本複製一份（幾秒），有了就不動
#   scripts/dev-db.sh reset           # 丟掉這棵樹的資料庫，重新從範本複製
#   scripts/dev-db.sh drop            # 收工作區前：丟掉這棵樹的資料庫
#   scripts/dev-db.sh template <檔>   # 用 pg_dump -Fc 的檔案重建範本庫（例：正式機匯出的那份）
#   scripts/dev-db.sh list            # 列出本機所有 npofile_* 資料庫與大小
#
# 正式機匯出（唯讀，要自己能 ssh 進正式機）：
#   ssh <正式機> 'cd ~/npofile && docker compose exec -T db pg_dump -U npofile -d npofile -Fc --no-owner \
#     --no-privileges --exclude-table-data=django_cache --exclude-table-data=django_session' > prod.dump
#
# 第一次裝好 PostgreSQL（Windows）要用管理員 postgres 做一次：把 template1 換成跟正式機一樣的排序規則，
# 不然 Django 測試建的 test_* 資料庫會照筆畫排中文，排序類的測試跟 CI 結果不同：
#   UPDATE pg_database SET datistemplate=false WHERE datname='template1'; DROP DATABASE template1;
#   CREATE DATABASE template1 ENCODING 'UTF8' LOCALE 'C' LOCALE_PROVIDER icu ICU_LOCALE 'en-US' TEMPLATE template0;
#   UPDATE pg_database SET datistemplate=true WHERE datname='template1';
#   CREATE ROLE npofile LOGIN CREATEDB PASSWORD '<密碼>';
set -euo pipefail

ROOT="$(git rev-parse --show-toplevel)"
ENV_FILE="$ROOT/server/.env"
TEMPLATE="npofile_template"

die() { echo "[dev-db] ❌ $*" >&2; exit 1; }

# 找 psql：PATH 裡的，沒有就找 Windows 預設安裝位置
PG_BIN=""
if command -v psql >/dev/null 2>&1; then
  PG_BIN="$(dirname "$(command -v psql)")"
else
  for d in "/c/Program Files/PostgreSQL"/*/bin; do [ -x "$d/psql.exe" ] && PG_BIN="$d"; done
fi
[ -n "$PG_BIN" ] || die "找不到 psql：請先裝 PostgreSQL（Windows：winget install PostgreSQL.PostgreSQL.16）"

[ -f "$ENV_FILE" ] || die "沒有 server/.env：從主目錄複製一份（make worktree 會自動帶）"
url="$(grep -E '^DATABASE_URL=' "$ENV_FILE" | tail -1 | cut -d= -f2- | tr -d "\"'" || true)"
case "$url" in
  postgres://*|postgresql://*) ;;
  *) die "server/.env 的 DATABASE_URL 不是 postgres://（現在用 SQLite？）" ;;
esac
case "$url" in *"{worktree}"*) ;; *) die "DATABASE_URL 要以 npofile_{worktree} 結尾，每棵工作樹才會各用各的資料庫" ;; esac

# 和 settings.py 的 dev_db_slug 同一個規則
slug="main"
case "$ROOT" in */.claude/worktrees/*) slug="${ROOT##*/.claude/worktrees/}"; slug="${slug%%/*}" ;; esac
slug="$(printf '%s' "$slug" | tr '[:upper:]' '[:lower:]' | LC_ALL=C sed 's/[^a-z0-9]/_/g')"

rest="${url#*://}"; cred="${rest%%@*}"; hostpart="${rest#*@}"
export PGUSER="${cred%%:*}" PGPASSWORD="${cred#*:}"
hostport="${hostpart%%/*}"; export PGHOST="${hostport%%:*}"
case "$hostport" in *:*) export PGPORT="${hostport##*:}" ;; *) export PGPORT=5432 ;; esac
db_tmpl="${hostpart#*/}"; db_tmpl="${db_tmpl%%\?*}"
DB="${db_tmpl//\{worktree\}/$slug}"

psql_q() { "$PG_BIN/psql" -d postgres -v ON_ERROR_STOP=1 -Atq "$@"; }
exists() { [ "$(psql_q -c "select 1 from pg_database where datname='$1'")" = "1" ]; }

create() {
  if exists "$DB"; then echo "[dev-db] ✅ $DB 已經有了（要重來：scripts/dev-db.sh reset）"; return; fi
  exists "$TEMPLATE" || die "沒有範本庫 ${TEMPLATE}：先 scripts/dev-db.sh template <pg_dump 檔>"
  psql_q -c "CREATE DATABASE \"$DB\" TEMPLATE \"$TEMPLATE\" OWNER \"$PGUSER\"" \
    || die "複製失敗：範本庫正被連著時不能複製（關掉連到 $TEMPLATE 的 psql／DBeaver 再試）"
  echo "[dev-db] ✅ 已從 $TEMPLATE 複製出 ${DB}；接著跑 migrate 補上這條分支的資料庫更新"
}

drop() {
  exists "$DB" || { echo "[dev-db] $DB 本來就沒有"; return; }
  psql_q -c "DROP DATABASE \"$DB\" WITH (FORCE)"
  echo "[dev-db] 🗑️ 已丟掉 $DB"
}

case "${1:-create}" in
  create) create ;;
  reset) drop; create ;;
  drop) drop ;;
  template)
    f="${2:-}"; [ -f "$f" ] || die "用法：scripts/dev-db.sh template <pg_dump -Fc 的檔案>"
    # 先確認讀得了再丟舊的範本庫：正式機每晚的備份是 17 版匯出的，16 版的 pg_restore 讀不了（LK-341）
    "$PG_BIN/pg_restore" --list "$f" >/dev/null \
      || die "這份檔本機的 $("$PG_BIN/pg_restore" --version) 讀不了，範本庫沒動。每晚的備份檔不能直接用，請照這支腳本開頭的指令從正式機匯出"
    exists "$TEMPLATE" && psql_q -c "DROP DATABASE \"$TEMPLATE\" WITH (FORCE)"
    # 排序規則照正式機（en_US.utf8）：Windows 預設的「Chinese (Traditional)_Taiwan」按筆畫排，中文名稱的順序會跟線上不一樣
    psql_q -c "CREATE DATABASE \"$TEMPLATE\" OWNER \"$PGUSER\" ENCODING 'UTF8' LOCALE 'C' LOCALE_PROVIDER icu ICU_LOCALE 'en-US' TEMPLATE template0"
    "$PG_BIN/pg_restore" -d "$TEMPLATE" --no-owner --no-privileges -j 4 "$f"
    echo "[dev-db] ✅ 範本庫 $TEMPLATE 已重建（已經複製出去的各棵樹不受影響，要換新資料各自 reset）"
    ;;
  list) psql_q -F ' ' -c "select datname, pg_size_pretty(pg_database_size(datname)) from pg_database where datname like 'npofile%' order by 1" ;;
  *) die "不認得的指令：$1（create／reset／drop／template／list）" ;;
esac
