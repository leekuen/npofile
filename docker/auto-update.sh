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

# 跟隨分支最新一筆雲端檢查（.github/workflows/docker.yml）的執行紀錄（LK-202／LK-327），印 GitHub 回的 JSON；
# 查不到印 unknown、沒有查詢工具印 notool，兩種都回 1。
# 公開 repo 不用金鑰（GitHub 每小時 60 次；只在有程式要部署時查，每輪一次）。
latest_run() {
  repo="${AUTO_UPDATE_REPO:-}"
  if [ -z "$repo" ]; then
    repo=$(git remote get-url origin 2>/dev/null | sed -E 's#^(https://github\.com/|git@github\.com:)##; s#\.git$##')
  fi
  case "$repo" in */*) ;; *) echo unknown; return 1 ;; esac
  url="https://api.github.com/repos/$repo/actions/workflows/docker.yml/runs?branch=$BRANCH&per_page=1"
  if command -v curl >/dev/null 2>&1; then
    body=$(curl -fsSL --max-time 20 -H 'Accept: application/vnd.github+json' "$url" 2>/dev/null) || { echo unknown; return 1; }
  elif command -v wget >/dev/null 2>&1; then
    body=$(wget -qO- -T 20 --header='Accept: application/vnd.github+json' "$url" 2>/dev/null) || { echo unknown; return 1; }
  else
    echo notool; return 1
  fi
  printf '%s' "$body"
}

# 從那筆紀錄取欄位（不靠 jq：只有一筆紀錄時這幾個鍵各只出現一次）：run_field <JSON> <鍵>
run_field() {
  printf '%s' "$1" | grep -oE "\"$2\": *\"[a-z0-9_]+\"" | head -n 1 | sed 's/^[^:]*: *"//; s/"$//'
}

# CI 的 paths 篩選（從 workflow 讀，免得兩邊不同步）轉成 git pathspec
ci_pathspecs() {
  sed -n '/^    paths:/,/^  [a-z_]/p' .github/workflows/docker.yml | sed -n 's/^      - //p' | sed 's/^/:(glob)/'
}

# 兩個提交的程式檔（$paths，即 CI 的 paths 篩選）是不是一模一樣；git 比不出來就當作不一樣
same_code() {
  # shellcheck disable=SC2086
  git diff --quiet "$1" "$2" -- $paths 2>/dev/null
}

# 這次從 HEAD 更新到 $1，要部署的程式有沒有通過 CI（LK-202）：印 green／pending／red／missing／unknown／notool。
# - CI 只在程式相關路徑有改時才跑：伺服器上的程式檔跟 $1 一模一樣就沒有程式要部署 → green（不問 GitHub）。
# - 有差別：只看跟隨分支最新一筆執行紀錄。程式要進這條分支一定是某次推送帶進去的，GitHub 會替那次推送在
#   這條分支上跑一次；之後只改票的推送不會再跑。所以最新一筆就是目前這份程式的結果，跟合流方向無關（LK-327）。
#   功能分支上的綠燈不算：同一份程式在 prod 上沒過或還在跑時，不能靠它放行。
# - missing＝最新一筆跑的不是這份程式（剛推還沒排上，或這版沒跑過 CI），或一筆紀錄都沒有。
ci_state() {
  target="$1"
  set -f   # 路徑樣式的 * 交給 git 比對，不讓 shell 展開（只在 $(ci_state) 的子程序裡，影響不到外面）
  paths=$(ci_pathspecs)
  same_code HEAD "$target" && { echo green; return; }

  run=$(latest_run) || { echo "$run"; return; }
  sha=$(run_field "$run" head_sha)
  { [ -n "$sha" ] && same_code "$sha" "$target"; } || { echo missing; return; }
  [ "$(run_field "$run" status)" = completed ] || { echo pending; return; }
  if [ "$(run_field "$run" conclusion)" = success ]; then echo green; else echo red; fi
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
      missing) log "有新版 $(git rev-parse --short "$remote_sha")，但找不到這版程式的 CI 結果，不更新（剛推的等下一輪就有；一直這樣就是這版沒跑過 CI，做法見 docker/README.md〈自動更新〉）"; return 0 ;;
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
