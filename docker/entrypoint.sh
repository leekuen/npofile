#!/usr/bin/env bash
# 後端／排程 container 的進入點：以 root 啟動，把掛進來的資料夾交給 app 帳號，再降權執行。
# RUN_MIGRATIONS=1（backend）：啟動前 migrate＋collectstatic。
# RUN_CLASSIFY=1（scheduler）：啟動後在背景重算一次組織分類（規則寫在程式裡，換版要重算）。
set -euo pipefail

mkdir -p "${BACKUP_DIR:-/backups}" "${LOG_DIR:-/logs}" "${OPEN_DATA_DIR:-/open-data}"
chown app:app "${BACKUP_DIR:-/backups}" "${LOG_DIR:-/logs}" "${OPEN_DATA_DIR:-/open-data}" /app/server/staticfiles 2>/dev/null || true

as_app() { setpriv --reuid=app --regid=app --init-groups "$@"; }

if [ "${RUN_MIGRATIONS:-0}" = "1" ]; then
  as_app python manage.py migrate --noinput
  as_app python manage.py collectstatic --noinput -v 0
  # 上線設定檢查（LK-153）：警告照樣列在 log（不擋啟動：CI 用 http 測，DJANGO_SECURE_COOKIES=false 一定有 W012／W016）；
  # 只有錯誤才擋。不適用的警告寫在 settings.py 的 SILENCED_SYSTEM_CHECKS（附理由），所以正式環境應該印「no issues」。
  echo "[entrypoint] Django 上線設定檢查（check --deploy）：" >&2
  as_app python manage.py check --deploy --fail-level ERROR
fi

if [ "${RUN_CLASSIFY:-0}" = "1" ]; then
  as_app /app/deploy/run-job.sh classify python manage.py classify_orgs &
  # 揭露指數與近 5 年公開募款（LK-20）換版後先算一次，首頁排序不用等每天 05:30 的排程
  as_app /app/deploy/run-job.sh scores python manage.py recompute_scores &
  # 上市櫃公司 ESG（LK-39）：資料表還是空的就先抓一次，不用等週日的排程；有資料就馬上結束
  as_app /app/deploy/run-job.sh esg python manage.py sync_esg --if-empty &
  # 開放資料下載檔（LK-175）：還沒有任何一份就先產生一次，不用等 06:45 的排程；已經有就馬上結束
  as_app /app/deploy/run-job.sh opendata python manage.py export_open_data --if-missing &
fi

exec setpriv --reuid=app --regid=app --init-groups "$@"
