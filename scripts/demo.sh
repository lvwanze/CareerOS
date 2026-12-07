#!/usr/bin/env bash
# CareerOS 一键演示：起 FastAPI → 等 /ready → 起 Flutter Web
#
# 用法（仓库根目录，Git Bash / Linux / macOS）：
#   bash scripts/demo.sh
#   API_PORT=8010 WEB_PORT=8090 bash scripts/demo.sh   # 改端口时同步 frontend/.env
#
# 前置：后端依赖已按 README「本地启动」装好（优先用 backend/.venv），Flutter SDK 在 PATH。
# 退出（Ctrl-C）时脚本会停掉它启动的后端进程；Flutter 由 flutter run 自己收尾。

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
API_PORT="${API_PORT:-8000}"
WEB_PORT="${WEB_PORT:-8090}"
FLUTTER="${FLUTTER:-flutter}"
FLUTTER_DEVICE="${FLUTTER_DEVICE:-chrome}"
LOG_FILE="$ROOT/reports/demo-backend.log"

PYTHON="${PYTHON_BIN:-}"
if [ -z "$PYTHON" ]; then
  for candidate in \
    "$ROOT/backend/.venv/Scripts/python.exe" \
    "$ROOT/backend/.venv/bin/python" \
    "$ROOT/.venv/Scripts/python.exe" \
    "$ROOT/.venv/bin/python"; do
    if [ -x "$candidate" ]; then
      PYTHON="$candidate"
      break
    fi
  done
fi
if [ -z "$PYTHON" ]; then
  PYTHON="$(command -v python || command -v python3 || true)"
fi
if [ -z "$PYTHON" ]; then
  echo "找不到 Python。请先按 README「本地启动」建好 backend/.venv。" >&2
  exit 1
fi

if ! command -v "$FLUTTER" >/dev/null 2>&1; then
  echo "找不到 flutter。请把 Flutter SDK 加进 PATH，或设 FLUTTER=/path/to/flutter。" >&2
  exit 1
fi

mkdir -p "$ROOT/reports"

echo "[1/3] 启动后端 http://127.0.0.1:$API_PORT（日志：reports/demo-backend.log）"
(
  cd "$ROOT"
  PYTHONPATH=backend "$PYTHON" -m uvicorn packages.service.main:app \
    --host 127.0.0.1 --port "$API_PORT"
) >"$LOG_FILE" 2>&1 &
API_PID=$!

cleanup() {
  if kill -0 "$API_PID" 2>/dev/null; then
    kill "$API_PID" 2>/dev/null || true
    wait "$API_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

echo "[2/3] 等待 /ready（最多 60 秒）"
READY=0
for ((attempt = 0; attempt < 60; attempt++)); do
  if "$PYTHON" - "$API_PORT" <<'PY'
import json
import sys
import urllib.request

port = sys.argv[1]
try:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/ready", timeout=2) as response:
        payload = json.load(response)
    if response.status == 200 and payload.get("status") == "ready" and payload.get("engine") == "real":
        print(json.dumps(payload, ensure_ascii=False))
        raise SystemExit(0)
except Exception:
    pass
raise SystemExit(1)
PY
  then
    READY=1
    break
  fi
  sleep 1
done

if [ "$READY" -ne 1 ]; then
  echo "后端未就绪。日志末尾：" >&2
  tail -n 30 "$LOG_FILE" >&2 || true
  exit 1
fi

echo "[3/3] 启动 Flutter Web http://127.0.0.1:$WEB_PORT（设备：$FLUTTER_DEVICE）"
cd "$ROOT/frontend"
"$FLUTTER" run -d "$FLUTTER_DEVICE" --web-port="$WEB_PORT"
