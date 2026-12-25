#!/usr/bin/env bash
# docker/auto-update.sh 的測試（LK-44、LK-327）：有排程工作在跑時延後更新、等太久照樣更新、
# 每分鐘一下就結束的工作不算忙；要看哪個提交的雲端檢查（含合流方向反了）。不需要 Docker、不連網：
# docker 與 curl 換成假的指令，origin 是本機的 bare repo。
#   bash docker/auto-update-test.sh
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
pass=0 fail=0
ok() { echo "  ✅ $1"; pass=$((pass + 1)); }
bad() { echo "  ❌ $1"; fail=$((fail + 1)); }
check() { if eval "$2"; then ok "$1"; else bad "$1"; fi; }

# auto-update.sh 會改 git 全域設定：指到暫存檔，不動到跑測試的人的設定
export HOME="$work/home" GIT_CONFIG_GLOBAL="$work/gitconfig"
mkdir -p "$HOME"
git config --global user.email test@example.invalid
git config --global user.name test
git config --global init.defaultBranch prod
git config --global core.autocrlf false

# ── 假的 docker：compose top 依序吐 top.1、top.2…（沒有就吐 top）；up 記到 docker.log ──
mkdir -p "$work/bin"
cat >"$work/bin/docker" <<'EOF'
#!/usr/bin/env bash
w=$FAKE_WORK
if [ "$1 $2" = "compose top" ]; then
  n=$(( $(cat "$w/top.count" 2>/dev/null || echo 0) + 1 )); echo "$n" >"$w/top.count"
  if [ -f "$w/top.$n" ]; then cat "$w/top.$n"; elif [ -f "$w/top" ]; then cat "$w/top"; fi
  exit 0
fi
if [ "$1 $2" = "compose config" ]; then printf 'backend\nweb\nscheduler\nupdater\n'; exit 0; fi
echo "$*" >>"$w/docker.log"
exit 0
EOF
chmod +x "$work/bin/docker"
export PATH="$work/bin:$PATH" FAKE_WORK="$work"
# REQUIRE_CI=0：這支測的是「有工作在跑就延後」。origin 是本機資料夾，查不到雲端檢查結果（LK-202）就一律不更新，
# 查的時候還會拿本機路徑去連 GitHub（檔頭說不連網）。要測雲端檢查的情境，在該情境自己覆寫。
export AUTO_UPDATE_BUSY_RECHECK=0 AUTO_UPDATE_STATE="$work/busy-since" AUTO_UPDATE_BRANCH=prod AUTO_UPDATE_REQUIRE_CI=0

# ── origin（bare）有兩個提交；app 停在第一個 ──
setup() {
  rm -rf "$work/origin.git" "$work/seed" "$work/app" "$work"/top* "$work/docker.log" "$AUTO_UPDATE_STATE"
  git init -q --bare "$work/origin.git"
  git init -q "$work/seed"
  (cd "$work/seed" && echo 1 >f && git add f && git commit -qm one && echo 2 >f && git commit -qam two \
    && git remote add origin "$work/origin.git" && git push -q origin prod)
  git clone -q "$work/origin.git" "$work/app"
  (cd "$work/app" && git reset -q --hard HEAD~1)
}
run() { (cd "$work/app" && sh "$here/auto-update.sh" --once) >"$work/out" 2>&1; echo $? >"$work/code"; }
head_msg() { git -C "$work/app" log -1 --format=%s; }
RUNNING_CRAWL='leekuen 123 1 0 02:30 ? 00:10:00 /bin/sh -c /app/deploy/run-job.sh crawl python manage.py crawl all'

echo "auto-update.sh"

setup; echo "$RUNNING_CRAWL" >"$work/top"; run
check "夜間爬蟲在跑：不更新、結束碼 0" '[ "$(cat "$work/code")" = 0 ] && [ "$(head_msg)" = one ]'
check "夜間爬蟲在跑：沒有重建" '[ ! -s "$work/docker.log" ]'
check "夜間爬蟲在跑：紀錄寫明延後與哪個工作" 'grep -q "先不更新" "$work/out" && grep -q "run-job.sh crawl" "$work/out"'
check "夜間爬蟲在跑：記下開始等的時間" '[ -s "$AUTO_UPDATE_STATE" ]'

rm -f "$work/top.count"; run
check "還在跑：再看一次照樣延後、開始等的時間不變" '[ "$(head_msg)" = one ] && grep -q "已等 0 分鐘" "$work/out"'

echo $(( $(date +%s) - 13 * 3600 )) >"$AUTO_UPDATE_STATE"; rm -f "$work/top.count"; run
check "等超過 12 小時：照樣更新" '[ "$(head_msg)" = two ] && grep -q "照樣更新" "$work/out"'
check "等超過 12 小時：有重建、清掉等待紀錄" 'grep -q "compose up" "$work/docker.log" && [ ! -e "$AUTO_UPDATE_STATE" ]'

setup; run
check "沒有工作在跑：直接更新並重建" '[ "$(head_msg)" = two ] && grep -q "compose up" "$work/docker.log"'
check "重建名單不含 updater 自己" '! grep -q "updater" "$work/docker.log"'

setup; echo 'leekuen 9 1 0 13:00 ? 00:00:01 python manage.py run_crawl_requests' >"$work/top.1"; : >"$work/top"; run
check "每分鐘一下就結束的工作（第二次看已經沒了）：照樣更新" '[ "$(head_msg)" = two ]'

setup; echo 'leekuen 9 1 0 13:00 ? 00:30:00 python manage.py crawl swft' >"$work/top"; run
check "手動跑的單一來源爬蟲也算在跑" '[ "$(head_msg)" = one ] && grep -q "manage.py crawl swft" "$work/out"'

setup; echo 'leekuen 1 0 0 02:00 ? 00:00:03 supercronic -passthrough-logs /app/docker/crontab' >"$work/top"; run
check "只有 supercronic 本身：不算忙" '[ "$(head_msg)" = two ]'

setup; (cd "$work/app" && git pull -q --ff-only); echo 123 >"$AUTO_UPDATE_STATE"; echo "$RUNNING_CRAWL" >"$work/top"; run
check "已是最新：什麼都不做、清掉等待紀錄" '[ ! -s "$work/docker.log" ] && [ ! -e "$AUTO_UPDATE_STATE" ]'

# ── 雲端檢查要看哪個提交（LK-202／LK-327）──────────────────────────────
# 假的 curl 扮 GitHub 的 check-runs API：$work/ci/<sha> 有內容就回它，沒有＝那個提交一個檢查都沒有；
# 問過哪些提交記在 curl.log。repo 裡放專案真正的 workflow（程式路徑從它讀），程式在 server/、其他在 tickets/。
cat >"$work/bin/curl" <<'EOF'
#!/usr/bin/env bash
url=${!#}; sha=${url##*/commits/}; sha=${sha%%/*}
echo "$sha" >>"$FAKE_WORK/curl.log"
cat "$FAKE_WORK/ci/$sha" 2>/dev/null || echo '{"total_count": 0, "check_runs": []}'
EOF
chmod +x "$work/bin/curl"
[ "$(command -v curl)" = "$work/bin/curl" ] || { echo "假的 curl 沒有生效，中止（這支測試不連網）"; exit 1; }
export AUTO_UPDATE_CI_SEEN="$work/ci-seen"

sg() { git -C "$work/seed" "$@"; }
# 在目前分支加一個提交、印 sha：mk_commit <檔案> <內容>（切分支後空資料夾會被拿掉，所以每次補建）
mk_commit() { mkdir -p "$work/seed/$(dirname "$1")" && echo "$2" >"$work/seed/$1" && sg add "$1" && sg commit -qm "$1=$2" && sg rev-parse HEAD; }
# 把 $1 合進目前分支（第一個上層＝目前分支、第二個＝$1）、印 sha
mk_merge() { sg merge -q --no-ff -m "merge $1" "$1" && sg rev-parse HEAD; }
# 全新的 origin／seed，prod 停在 C0
ci_repo() {
  rm -rf "$work/origin.git" "$work/seed" "$work/ci" "$work"/top*; mkdir -p "$work/ci"
  git init -q --bare "$work/origin.git"
  git init -q "$work/seed"
  mkdir -p "$work/seed/.github/workflows" "$work/seed/server" "$work/seed/tickets"
  tr -d '\r' <"$here/../.github/workflows/docker.yml" >"$work/seed/.github/workflows/docker.yml"
  sg add .github/workflows/docker.yml
  C0=$(mk_commit server/app.py v1)
  sg remote add origin "$work/origin.git"
}
# 記某個提交的檢查結果：ci <sha> green|red|pending
ci() {
  local st=completed co='"success"'
  [ "$2" = red ] && co='"failure"'
  [ "$2" = pending ] && { st=in_progress; co=null; }
  printf '{"total_count": 1, "check_runs": [{"status": "%s", "conclusion": %s}]}\n' "$st" "$co" >"$work/ci/$1"
}
# 全新的伺服器目錄：停在 $1、origin/prod 是 $2，跑一次 updater
deploy() {
  server=$1 target=$2
  sg push -q -f origin "$target:refs/heads/prod"
  rm -rf "$work/app" "$AUTO_UPDATE_CI_SEEN" "$AUTO_UPDATE_STATE"
  git clone -q "$work/origin.git" "$work/app" && git -C "$work/app" reset -q --hard "$server"
  again
}
# 同一台伺服器下一輪再看一次
again() {
  rm -f "$work/docker.log" "$work/curl.log" "$work/top.count"
  (cd "$work/app" && AUTO_UPDATE_REQUIRE_CI=1 AUTO_UPDATE_REPO=example/repo sh "$here/auto-update.sh" --once) >"$work/out" 2>&1
}
updated() { [ "$(git -C "$work/app" rev-parse HEAD)" = "$target" ] && grep -q "compose up" "$work/docker.log"; }
held()    { [ "$(git -C "$work/app" rev-parse HEAD)" = "$server" ] && [ ! -e "$work/docker.log" ]; }
said()    { grep -q "$1" "$work/out"; }
asked()   { if [ -f "$work/curl.log" ]; then grep -c . "$work/curl.log"; else echo 0; fi; }

# 方向正常：feature（F 改程式）合進 prod（M）
normal() { ci_repo; sg checkout -q -b feature; F=$(mk_commit server/app.py v2); sg checkout -q prod; M=$(mk_merge feature); }
# 方向反了（2026-12-25 的實況）：prod 先合流出 P（程式同 F）；另一條只改票的線 T 把 prod 合進來、
# 再推成 prod（M：第一個上層是 T、第二個才是原本的 prod）
reversed() {
  ci_repo; sg checkout -q -b feature; F=$(mk_commit server/app.py v2); sg checkout -q prod; P=$(mk_merge feature)
  sg checkout -q -b side "$C0"; T=$(mk_commit tickets/t.md d2); M=$(mk_merge prod)
}

echo
echo "雲端檢查看哪個提交：方向正常"
normal; ci "$M" green; deploy "$C0" "$M"
check "合流版本通過：更新" 'updated'
normal; ci "$F" green; ci "$M" red; deploy "$C0" "$M"
check "合流版本沒過（支線綠燈也不算）：不更新" 'held && said "CI 沒過"'
normal; ci "$M" pending; deploy "$C0" "$M"
check "合流版本還在跑：不更新" 'held && said "還沒跑完"'
normal; ci "$M" green; X=$(mk_commit tickets/t.md d2); deploy "$C0" "$X"
check "合流後又推了只改票的提交：用合流版本的結果、更新" 'updated && [ "$(asked)" = 2 ]'
normal; X=$(mk_commit tickets/t.md d2); deploy "$M" "$X"
check "只改票：不用等檢查、不問 GitHub，直接更新" 'updated && [ "$(asked)" = 0 ]'
normal; ci "$F" green; deploy "$C0" "$M"
check "合流版本的檢查還沒排上、支線是綠的：先等一輪" 'held && said "下一輪"'
ci "$M" pending; again
check "下一輪合流版本排上了、還在跑：照它的、不更新" 'held && said "還沒跑完"'
ci "$M" green; again
check "合流版本通過：更新" 'updated'

echo
echo "雲端檢查看哪個提交：合流方向反了"
reversed; ci "$P" green; deploy "$P" "$M"
check "伺服器已經是同一份程式（只差票）：直接更新、不問 GitHub" 'updated && [ "$(asked)" = 0 ]'
reversed; ci "$P" green; deploy "$C0" "$M"
check "有新程式、檢查通過：第一輪先等、最多問 4 次" 'held && said "下一輪" && [ "$(asked)" -le 4 ]'
again
check "檢查通過：下一輪更新" 'updated'
reversed; ci "$P" red; deploy "$C0" "$M"
check "檢查沒過：不更新" 'held && said "CI 沒過"'
reversed; ci "$P" pending; deploy "$C0" "$M"
check "檢查還在跑：不更新" 'held && said "還沒跑完"'
reversed; deploy "$C0" "$M"
check "完全沒有檢查結果：不更新，訊息寫找不到、不寫還沒跑完" 'held && said "找不到" && ! said "還沒跑完"'
again
check "沒有結果時再看一輪也不部署" 'held'
# 當天卡住的形狀：反了之後又推了只改票的合流，支線上也只有改票
reversed; sg checkout -q -b after "$P"; U=$(mk_commit tickets/u.md d3); sg checkout -q side; N=$(mk_merge after)
ci "$P" green; deploy "$C0" "$N"; again
check "反了之後又推只改票的合流：照樣找得到、更新" 'updated'
# 支線上堆了好幾個只改票的提交：真正改到程式的那個要先問，不能被擠到 4 次之外
ci_repo; sg checkout -q -b feature; F=$(mk_commit server/app.py v2); sg checkout -q prod; P=$(mk_merge feature)
mk_commit tickets/a.md 1 >/dev/null; mk_commit tickets/b.md 1 >/dev/null; mk_commit tickets/c.md 1 >/dev/null
sg checkout -q -b side "$C0"; mk_commit tickets/t.md d2 >/dev/null; M=$(mk_merge prod)
ci "$P" green; deploy "$C0" "$M"; again
check "支線堆了好幾個只改票的提交：仍找得到改到程式的那個" 'updated'
# 兩邊都改了程式：合出來的版本兩邊的檢查都沒跑過，只看合流提交自己
ci_repo; sg checkout -q -b feature; F=$(mk_commit server/extra.py v1); sg checkout -q prod; P=$(mk_commit server/app.py v2)
sg checkout -q feature; M=$(mk_merge prod)
ci "$F" green; ci "$P" green; deploy "$C0" "$M"
check "合出沒跑過檢查的新版本（兩邊各自綠燈）：不更新" 'held && said "找不到"'
again
check "再看一輪照樣不更新" 'held'
ci "$M" green; again
check "合流版本自己通過：更新" 'updated'
# 查詢次數上限
normal; for i in 1 2 3 4; do X=$(mk_commit tickets/t.md "x$i"); done; ci "$M" green; deploy "$C0" "$X"
check "查不到時最多問 4 次、不更新" 'held && said "找不到" && [ "$(asked)" = 4 ]'

echo
echo "auto-update-test：通過 ${pass}、失敗 ${fail}"
[ "$fail" -eq 0 ]
