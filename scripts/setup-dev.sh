#!/usr/bin/env bash
# setup-dev.sh — make setup-dev 的兩個步驟（LK-88）。邏輯放這裡、不放 Makefile：
# 這台 Windows 的 make 跑多行 recipe 會 unexpected EOF。
#
#   scripts/setup-dev.sh venv       # server/.venv 還沒有就建：挑一個裝得起所有必要套件的 Python
#   scripts/setup-dev.sh ocr-hint   # venv 裡沒有 OCR 套件時印一行白話提示（不算失敗）
#
# 挑 Python 的順序：3.12（OCR 套件 rapidocr 只支援到 3.12，跟正式機 Docker 同版）→ 3.13 → 3.14。
# Django 6 要 3.12 以上，所以 3.11 以前不用。Windows 用 py 啟動器找，其他平台找 python3.X。
# 已經有 server/.venv 就不動（舊的工作區、主目錄不用重建）。
set -euo pipefail

ROOT="$(git rev-parse --show-toplevel)"
VENV="$ROOT/server/.venv"
VERSIONS=(3.12 3.13 3.14)

venv_python() {
  for p in "$VENV/Scripts/python.exe" "$VENV/bin/python"; do
    [ -x "$p" ] && { echo "$p"; return 0; }
  done
  return 1
}

# 印出可用來執行的指令（例：「py -3.13」「python3.12」）；找不到回 1
find_python() {
  local v cmd
  for v in "${VERSIONS[@]}"; do
    for cmd in "py -$v" "python$v" "python3" "python"; do
      # shellcheck disable=SC2086
      if $cmd -c "import sys; sys.exit(0 if '%d.%d' % sys.version_info[:2] == '$v' else 1)" >/dev/null 2>&1; then
        echo "$cmd"; return 0
      fi
    done
  done
  return 1
}

case "${1:-}" in
  venv)
    if existing=$(venv_python); then
      echo "[setup-dev] 已經有 server/.venv（$("$existing" --version 2>&1)），不重建"
      exit 0
    fi
    if ! cmd=$(find_python); then
      echo "[setup-dev] ❌ 找不到 Python 3.12、3.13 或 3.14。" >&2
      echo "[setup-dev]    請到 https://www.python.org/downloads/ 安裝 Python 3.12（跟正式機同版，掃描檔辨識也裝得起來），裝完重跑 make setup-dev。" >&2
      exit 1
    fi
    echo "[setup-dev] 用 ${cmd}（$(${cmd} --version 2>&1)）建 server/.venv"
    # shellcheck disable=SC2086
    $cmd -m venv "$VENV"
    ;;
  ocr-hint)
    py=$(venv_python) || { echo "[setup-dev] ❌ 沒有 server/.venv，先跑 make setup-dev" >&2; exit 1; }
    if "$py" -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('rapidocr_onnxruntime') else 1)"; then
      echo "[setup-dev] ✅ 掃描檔辨識（OCR）已安裝"
    else
      echo "[setup-dev] 提示：這台電腦沒裝 OCR，掃描檔財報不會被讀（文字版財報照常讀；正式機有裝）。要裝就用 Python 3.12 重建 server/.venv。"
    fi
    ;;
  *)
    echo "用法：scripts/setup-dev.sh venv | ocr-hint" >&2
    exit 2
    ;;
esac
