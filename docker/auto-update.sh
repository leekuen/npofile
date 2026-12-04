#!/bin/sh
# 自動更新（compose 的 updater 服務）：每隔一段時間看 GitHub 上的分支有沒有新版，
# 有就 git 快轉、重建並重啟其他服務。沒有新版什麼都不做。
#   AUTO_UPDATE_BRANCH   跟哪條分支（預設 prod）
#   AUTO_UPDATE_INTERVAL 幾秒看一次（預設 300）
#   AUTO_UPDATE_MAX_WAIT 有排程工作在跑時最多延後幾秒（預設 43200＝12 小時；超過就照樣更新）
#   AUTO_UPDATE_BUSY_RECHECK 看到工作在跑後隔幾秒再看一次，兩次都在跑才算（預設 10；
#                            排除每分鐘跑一下就結束的 run_crawl_requests）
#   AUTO_UPDATE_REQUIRE_CI   1（預設）＝新版要在 GitHub 上 CI 全部綠燈才部署（LK-202）；0＝不看 CI
#   AUTO_UPDATE_REPO         GitHub 的 owner/repo（預設從 origin 網址推）
#   auto-update.sh --once  只檢查一次就結束（測試用）
#
# 重建會重啟 scheduler，正在跑的夜間爬蟲會被砍掉、後面的來源整晚沒跑到（LK-44），
# 所以 scheduler 或 backend 裡有排程工作或爬蟲在跑時先不更新，下一輪再看。
set -u

BRANCH="${AUTO_UPDATE_BRANCH:-prod}"
INTERVAL="${AUTO_UPDATE_INTERVAL:-300}"
MAX_WAIT="${AUTO_UPDATE_MAX_WAIT:-43200}"
RECHECK="${AUTO_UPDATE_BUSY_RECHECK:-10}"
REQUIRE_CI="${AUTO_UPDATE_REQUIRE_CI:-1}"
# 記「從什麼時候開始因為有工作在跑而延後」；--once 連跑多次也接得上
STATE="${AUTO_UPDATE_STATE:-/tmp/npofile-auto-update-busy-since}"
# 算「在跑」的程式：排程外殼 run-job.sh（每晚爬蟲、備份、重算）、手動或後台排入的爬取
BUSY_PATTERN='run-job\.sh|manage\.py (crawl|run_crawl_requests)'

log() { echo "[auto-update $(date '+%F %T')] $*"; }

git config --global --add safe.directory '*'

# 印出 scheduler、backend 裡符合 BUSY_PATTERN 的程式（沒有就不印）
busy_jobs() {
  docker compose top scheduler backend 2>/dev/null | grep -E "$BUSY_PATTERN" || true
}

# 隔 RECHECK 秒看兩次都有工作在跑才算忙；忙就印出工作名稱並回 0
busy_now() {
  [ -n "$(busy_jobs)" ] || return 1
  sleep "$RECHECK"
  jobs=$(busy_jobs)
  [ -n "$jobs" ] || return 1
  echo "$jobs" | grep -oE 'run-job\.sh [A-Za-z0-9_-]+|manage\.py (crawl|run_crawl_requests)( [A-Za-z0-9_-]+)*' | sort -u | tr '\n' ' '
  return 0
}

# GitHub 上某個 commit 的 CI 結果（LK-202）：印 green／pending／red／none（一個 check run 都沒有）／unknown（查不到）／notool。
# 公開 repo 不用金鑰（GitHub 每小時 60 次；只在有新版時查）。GitHub Actions 的結果都在 check runs。
commit_ci() {
  sha="$1"
  repo="${AUTO_UPDATE_REPO:-}"
  if [ -z "$repo" ]; then
    repo=$(git remote get-url origin 2>/dev/null | sed -E 's#^(https://github\.com/|git@github\.com:)##; s#\.git$##')
  fi
  case "$repo" in */*) ;; *) echo unknown; return ;; esac
  url="https://api.github.com/repos/$repo/commits/$sha/check-runs?per_page=100"
  if command -v curl >/dev/null 2>&1; then
    body=$(curl -fsSL --max-time 20 -H 'Accept: application/vnd.github+json' "$url" 2>/dev/null) || { echo unknown; return; }
  elif command -v wget >/dev/null 2>&1; then
    body=$(wget -qO- -T 20 --header='Accept: application/vnd.github+json' "$url" 2>/dev/null) || { echo unknown; return; }
  else
    echo notool; return
  fi
  # 不靠 jq：數 "status" 與 "conclusion" 欄位（check run 物件內別的地方沒有這兩個鍵）
  total=$(printf '%s' "$body" | grep -oE '"status": *"[a-z_]+"' | wc -l | tr -d ' ')
  done_n=$(printf '%s' "$body" | grep -oE '"status": *"completed"' | wc -l | tr -d ' ')
  bad=$(printf '%s' "$body" | grep -oE '"conclusion": *"(failure|cancelled|timed_out|action_required|startup_failure|stale)"' | wc -l | tr -d ' ')
  if [ "$total" -eq 0 ]; then echo none
  elif [ "$bad" -gt 0 ]; then echo red
  elif [ "$done_n" -lt "$total" ]; then echo pending
  else echo green
  fi
}

# CI 的 paths 篩選（從 workflow 讀，免得兩邊不同步）轉成 git pathspec
ci_pathspecs() {
  sed -n '/^    paths:/,/^  [a-z_]/p' .github/workflows/docker.yml | sed -n 's/^      - //p' | sed 's/^/:(glob)/'
}

# 這次從 HEAD 更新到 $1，該看哪個 commit 的 CI（LK-202）：印 green／pending／red／unknown／notool。
# - workflow 只在程式相關路徑有改時才跑：這段新提交都沒動到 → 不用等 CI（green）。
# - 一次推好幾個 commit 時，CI 只掛在那次推的最後一個；之後又推了只改票的 commit 就沒有 CI。
#   所以從最新的往回（只走 prod 自己的主線），找到第一個有 CI 的為準，最遠到最後一個動到程式的 commit；
#   都沒有＝CI 還沒排上（pending）。最多查 4 個，免得用完 GitHub 每小時的免費次數。
ci_state() {
  target="$1"
  # shellcheck disable=SC2046
  code=$(git log -1 --first-parent --format=%H "HEAD..$target" -- $(ci_pathspecs))
  [ -n "$code" ] || { echo green; return; }
  n=0
  for c in $(git rev-list --first-parent "HEAD..$target"); do
    n=$((n + 1))
    [ "$n" -le 4 ] || { echo unknown; return; }
    st=$(commit_ci "$c")
    [ "$st" = none ] || { echo "$st"; return; }
    [ "$c" = "$code" ] && break
  done
  echo pending
}

update_once() {
  if ! git fetch -q origin "$BRANCH"; then
    log "抓不到 origin/${BRANCH}（網路？），下次再試"
    return 0
  fi
  local_sha=$(git rev-parse HEAD)
  remote_sha=$(git rev-parse "origin/$BRANCH")
  if [ "$local_sha" = "$remote_sha" ]; then
    rm -f "$STATE"
    return 0
  fi

  if ! git merge-base --is-ancestor HEAD "origin/$BRANCH"; then
    log "本機的程式跟 origin/$BRANCH 分岔了（這台上有人改過程式？），不自動更新。處理方式見 docker/README.md〈自動更新〉"
    return 1
  fi
  if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
    log "這台上有改過、還沒提交的檔案，不自動更新：$(git status --porcelain --untracked-files=no | tr '\n' ' ')"
    return 1
  fi

  if [ "$REQUIRE_CI" = "1" ]; then
    state=$(ci_state "$remote_sha")
    case "$state" in
      green) ;;
      pending) log "有新版 $(git rev-parse --short "$remote_sha")，GitHub 上的 CI 還沒跑完，等綠燈再更新"; return 0 ;;
      red) log "有新版 $(git rev-parse --short "$remote_sha")，但 GitHub 上的 CI 沒過，不更新（修好推新版就會更新）"; return 0 ;;
      notool) log "這台 updater 沒有 curl／wget 查不了 CI，先照舊更新；重建 updater 映像檔就會有（docker/updater.Dockerfile）" ;;
      *) log "查不到 GitHub 上的 CI 結果（網路或 GitHub 暫時不通？），先不更新，下次再試"; return 0 ;;
    esac
  fi

  if names=$(busy_now); then
    now=$(date +%s)
    since=$(cat "$STATE" 2>/dev/null || true)
    case "$since" in
      ''|*[!0-9]*) since=$now; echo "$now" >"$STATE" ;;
    esac
    waited=$((now - since))
    if [ "$waited" -lt "$MAX_WAIT" ]; then
      log "有新版，但排程工作還在跑，先不更新（已等 $((waited / 60)) 分鐘，最多等 $((MAX_WAIT / 60)) 分鐘）：$names"
      return 0
    fi
    log "已經等了 $((waited / 60)) 分鐘工作還沒跑完，照樣更新（正在跑的會被中斷，下次排程再跑）：$names"
  fi
  rm -f "$STATE"

  log "有新版：$(git log -1 --format='%h %s' "origin/$BRANCH")"
  git merge -q --ff-only "origin/$BRANCH" || { log "快轉失敗"; return 1; }

  # 自己（updater）不在這次重啟名單裡，免得重建到一半把自己關掉；config --services 只列啟用中的 profile
  services=$(docker compose config --services | grep -vx updater | tr '\n' ' ')
  log "重建並重啟：$services"
  if docker compose up -d --build --remove-orphans $services; then
    # 保險：nginx.conf 已改成每次請求重新解析，但舊版設定或手動改壞時，重啟 nginx 也能接上新容器的 IP
    docker compose restart nginx >/dev/null 2>&1 || log "重啟 nginx 失敗"
    docker image prune -f >/dev/null 2>&1 || true
    log "更新完成，現在版本：$(git log -1 --format='%h %s')"
  else
    log "重建失敗，網站還是舊版在跑；看上面的錯誤訊息"
    return 1
  fi
}

if [ "${1:-}" = "--once" ]; then
  update_once
  exit $?
fi

log "開始：每 ${INTERVAL} 秒檢查 origin/${BRANCH}（目前 $(git log -1 --format='%h %s')）"
while true; do
  update_once || true
  sleep "$INTERVAL"
done
