#!/usr/bin/env bash
# CareerOS Docker 部署取证脚本（清单 M3 第 6 条「Docker 实跑、留存运行证据」）
#
# 为什么要有这个脚本：
#   本机没有 Docker（docker/podman 均不存在，wsl.exe 被安全策略拉黑），
#   docker compose up 一次都没真正跑过。`docs/docker部署验证.md` 里写着
#   "拿到 healthy 截图之前，文档不得出现「可一键部署」"——所以缺的不是文档，
#   是一次真跑。这个脚本把那一次真跑变成一条命令，并且把每一步的输出都留成
#   可粘贴的 markdown，省得取证的人一边跑一边手抄。
#
# 用法（在仓库根目录，任何有 Docker 的机器）：
#   bash scripts/docker_evidence.sh
#   bash scripts/docker_evidence.sh --out docker-evidence.md   # 同时落盘
#
# 退出码：0 = 全部检查通过；1 = 有检查失败（脚本会指出是哪一步）；2 = 环境不具备。
#
# 设计取舍：
#   * 不用 set -e：一条失败就退出会让后面的检查全部拿不到输出，而"哪一步失败"
#     正是取证最想知道的信息。改成逐项记账、最后汇总。
#   * 不写 --no-cache：默认复用缓存才接近"新人第一次构建"之外的真实场景；
#     要验证全量构建，手动加 DOCKER_BUILD_ARGS="--no-cache"。

set -uo pipefail

PORT="${PORT:-8000}"
CONTAINER="careeros-api"
OUT=""
FAILED=()

while [ $# -gt 0 ]; do
  case "$1" in
    --out) OUT="${2:-}"; shift 2 ;;
    *) echo "未知参数：$1" >&2; exit 2 ;;
  esac
done

say() { printf '%s\n' "$*"; }
head2() { printf '\n## %s\n\n' "$*"; }
run() {
  printf '```console\n$ %s\n' "$*"
  bash -c "$*" 2>&1
  printf '```\n\n'
}
check() {  # check <名称> <命令>
  local name="$1"; shift
  if bash -c "$*" >/dev/null 2>&1; then
    say "- [x] $name"
  else
    say "- [ ] $name  ← **失败**"
    FAILED+=("$name")
  fi
}

# ---------------------------------------------------------------------------
# 环境自检必须放在下面那个大括号/管道之外
# ---------------------------------------------------------------------------
# 踩过的坑（2026-12-01 自测）：把 `exit 2` 写在 `{ ... } | cat` 里面，exit 只退出
# 管道左边的子 shell，主脚本继续往下跑，最后还打印"全部检查通过"、退出码 0。
# 一条"环境不具备"的报告配 0 退出码，是最容易被当成"验过了"的那种假证据。
if ! command -v docker >/dev/null 2>&1; then
  say "本机没有 docker 命令，取证无法进行。请换一台装了 Docker Desktop / docker-ce 的机器。" >&2
  exit 2
fi
if ! docker info >/dev/null 2>&1; then
  say "docker 命令存在但引擎没起来（Docker Desktop 未启动 / 当前用户无权限）。" >&2
  exit 2
fi

{
  say "# CareerOS Docker 部署取证"
  say ""
  say "生成时间：$(date '+%Y-%m-%d %H:%M:%S %Z')"
  say "主机：$(uname -srm 2>/dev/null || echo unknown)"

  head2 "0. 环境"
  run "docker version --format '{{.Server.Version}}'"
  run "docker compose version --short"

  head2 "1. 构建并启动"
  run "docker compose up -d --build"

  head2 "2. 等健康检查变 healthy（最多 120 秒）"
  say '```console'
  status="starting"
  for _ in $(seq 1 40); do
    status="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}no-healthcheck{{end}}' "$CONTAINER" 2>/dev/null || echo missing)"
    printf 'health=%s\n' "$status"
    [ "$status" = "healthy" ] && break
    sleep 3
  done
  say '```'
  say ""

  head2 "3. 容器状态"
  run "docker compose ps"
  run "docker image ls careeros-api --format 'table {{.Repository}}:{{.Tag}}\t{{.Size}}'"

  head2 "4. 镜像内的数据集合规（只应有 processed 三表 + reference）"
  run "docker compose exec -T api ls -1 data"
  run "docker compose exec -T api ls -1 data/processed"

  head2 "5. 探针与业务接口"
  run "curl -s -o /dev/null -w 'GET /ready -> %{http_code}\n' http://127.0.0.1:$PORT/ready"
  run "curl -s http://127.0.0.1:$PORT/ready"
  say ""
  run "curl -s -o /dev/null -w 'GET /health -> %{http_code}\n' http://127.0.0.1:$PORT/health"
  run "curl -s -o /dev/null -w 'GET / -> %{http_code}\n' http://127.0.0.1:$PORT/"

  head2 "6. 发一次真实推荐（顺便验证预测记录在容器里能落盘）"
  BODY='{"profile":{"user_id":"docker-evidence","skills":[{"skill_id":"SKILL-ONET-2.A.1.a","self_level":2}]}}'
  run "curl -s -X POST -H 'Content-Type: application/json' -d '$BODY' http://127.0.0.1:$PORT/api/v1/recommendations"
  run "docker compose exec -T api sh -c 'wc -l predictions.jsonl'"

  head2 "7. 判据汇总"
  check "compose 启动成功（容器在运行）" "docker compose ps --status running --services | grep -qx api"
  check "健康检查为 healthy" "[ \"\$(docker inspect -f '{{.State.Health.Status}}' $CONTAINER)\" = healthy ]"
  check "/ready 返回 200" "[ \"\$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:$PORT/ready)\" = 200 ]"
  check "/ready 的 engine 字段为 real" "curl -s http://127.0.0.1:$PORT/ready | grep -q '\"engine\":\"real\"'"
  check "镜像内 data/processed 恰为三表" "[ \"\$(docker compose exec -T api sh -c 'ls -1 data/processed | grep -c csv')\" = 3 ]"
  check "镜像内不含 data/raw" "! docker compose exec -T api test -d data/raw"
  check "推荐返回 200" "[ \"\$(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' -d '$BODY' http://127.0.0.1:$PORT/api/v1/recommendations)\" = 200 ]"
  check "预测记录已落盘（容器内 predictions.jsonl 非空）" "docker compose exec -T api test -s predictions.jsonl"

  head2 "8. 收尾"
  run "docker compose down"
} | if [ -n "$OUT" ]; then tee "$OUT"; else cat; fi

if [ ${#FAILED[@]} -gt 0 ]; then
  printf '\n有 %d 项检查未通过：%s\n' "${#FAILED[@]}" "${FAILED[*]}" >&2
  exit 1
fi
printf '\n全部检查通过。把上面的输出（或截图）贴进 docs/docker部署验证.md 的「实测记录」一节。\n'
