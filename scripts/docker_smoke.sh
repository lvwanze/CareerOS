#!/usr/bin/env bash
# CareerOS 第二段流水线：Docker 构建 + /ready 冒烟
# 链路：scripts/ci.py（质量门）→ 本脚本（镜像构建）→ GET /ready（健康检查）
#
# 为什么单独成脚本、不塞进 scripts/ci.py：
#   质量门要求"任何同学的本机都能一条命令跑完"，而 Docker 引擎不是人人都有
#   （开发机实测无 docker/podman/wsl，见 docs/docker部署验证.md）。把构建塞进
#   ci.py 会让质量门在无 Docker 的机器上整条变红——挡住的是环境差异，不是代码
#   缺陷。所以第二段独立成脚本：本地可选跑，CI 里由 docker-smoke job 在
#   quality-gate 通过之后执行（needs: quality-gate）。
#
# 检查的是真实镜像，不是文件复刻：
#   1) docker build -f backend/Dockerfile ；
#   2) 起容器，宿主端口用随机映射，避免与本机 8000 冲突；
#   3) 轮询 GET /ready 直到 200（最多 WAIT_SECONDS 秒）；
#   4) 断言响应里 status=ready、engine=real——证明三表在镜像里读得到、
#      跑的是真实算法而不是桩数据；
#   5) 失败时打印容器日志，退出时自动删除容器。
#
# 用法（仓库根目录，任何有 Docker 的机器）：
#   bash scripts/docker_smoke.sh
#   IMAGE=careeros-api:dev WAIT_SECONDS=180 bash scripts/docker_smoke.sh
#
# 退出码：0 = 冒烟通过；1 = 构建/启动/断言失败；2 = 环境不具备（无 docker 或引擎未启动）。
# 与 scripts/docker_evidence.sh 的分工：那个是人工取证（8 项判据 + 输出贴文档），
# 这个是流水线守门（少而硬的断言，供 CI 与本地快速自检）。

set -uo pipefail

IMAGE="${IMAGE:-careeros-api:ci}"
CONTAINER="${CONTAINER:-careeros-smoke}"
WAIT_SECONDS="${WAIT_SECONDS:-120}"
READY_FILE="$(mktemp 2>/dev/null || echo /tmp/careeros-ready.json)"
FAILED=()
CODE=""
PORT=""

say() { printf '%s\n' "$*"; }
head2() { printf '\n== %s ==\n' "$*"; }
pass() { say "- [x] $1"; }
fail() { say "- [ ] $1  ← 失败"; FAILED+=("$1"); }

cleanup() {
  docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
  rm -f "$READY_FILE" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

if ! command -v docker >/dev/null 2>&1; then
  say "没有 docker 命令：不满足第二段流水线的前置条件（见 docs/docker部署验证.md §1）。" >&2
  exit 2
fi
if ! docker info >/dev/null 2>&1; then
  say "docker 命令存在但引擎没起来（Docker Desktop 未启动 / 当前用户无权限）。" >&2
  exit 2
fi

head2 "1/3 构建镜像 $IMAGE"
if ! docker build -t "$IMAGE" -f backend/Dockerfile .; then
  say "构建失败：docker build 退出码非零，先看上面的输出定位。" >&2
  exit 1
fi
say "构建 OK"

head2 "2/3 启动容器（随机宿主端口）"
docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
if ! docker run -d --name "$CONTAINER" -p 127.0.0.1::8000 "$IMAGE" >/dev/null; then
  say "容器启动失败。" >&2
  docker logs --tail 50 "$CONTAINER" 2>&1 || true
  exit 1
fi
PORT="$(docker port "$CONTAINER" 8000/tcp 2>/dev/null | head -n 1 | awk -F: '{print $NF}')"
if [ -z "$PORT" ]; then
  say "拿不到容器的 8000 端口映射。" >&2
  docker logs --tail 50 "$CONTAINER" 2>&1 || true
  exit 1
fi
say "容器 $CONTAINER 已启动，宿主端口 $PORT"

head2 "3/3 轮询 GET /ready（最多 ${WAIT_SECONDS}s）"
elapsed=0
while [ "$elapsed" -lt "$WAIT_SECONDS" ]; do
  CODE="$(curl -s -o "$READY_FILE" -w '%{http_code}' "http://127.0.0.1:$PORT/ready" 2>/dev/null || true)"
  [ "$CODE" = "200" ] && break
  # 容器已退出就别空等到超时，直接进断言拿日志
  running="$(docker inspect -f '{{.State.Running}}' "$CONTAINER" 2>/dev/null || echo false)"
  [ "$running" = "true" ] || break
  sleep 3
  elapsed=$((elapsed + 3))
done
say "最后一次 /ready 状态码：${CODE:-无响应}（等待 ${elapsed}s）"
say "响应体：$(cat "$READY_FILE" 2>/dev/null || echo 空)"

if [ "$CODE" = "200" ]; then pass "GET /ready 返回 200"; else fail "GET /ready 返回 200"; fi
if grep -Eq '"status"[[:space:]]*:[[:space:]]*"ready"' "$READY_FILE" 2>/dev/null; then
  pass "响应 status=ready"
else
  fail "响应 status=ready"
fi
if grep -Eq '"engine"[[:space:]]*:[[:space:]]*"real"' "$READY_FILE" 2>/dev/null; then
  pass "响应 engine=real"
else
  fail "响应 engine=real"
fi

if [ ${#FAILED[@]} -gt 0 ]; then
  say ""
  say "容器日志（尾 80 行）：" >&2
  docker logs --tail 80 "$CONTAINER" 2>&1 || true
  say ""
  say "Docker 冒烟失败：${FAILED[*]}" >&2
  exit 1
fi

say ""
say "Docker 冒烟通过：镜像构建成功，/ready=200，engine=real。"
