# 工程流水线（一页纸：命令 · 结果 · 缺口）

> 最后更新：2026-12-07。数字唯一权威源为仓库根 `AGENTS.md` §3；本文与其保持一致。
> 关联文档：`docs/质量门与CI交付说明.md`（质量门设计）、`docs/docker部署验证.md`（镜像取证规范）。

## 0. 一条链

```
push / PR
   │
   ├─► [1] 质量门 quality-gate ── python scripts/ci.py（本地与 CI 同一脚本）
   │     ruff lint + format → mypy → architecture → pytest → coverage
   │        │ 通过后才触发（needs: quality-gate）
   │        ▼
   │   [2] 镜像构建 docker-smoke ── bash scripts/docker_smoke.sh
   │       docker build → docker run（随机端口）→ 轮询 GET /ready
   │       断言：200 + status=ready + engine=real
   │
   ├─► [3] 前端 flutter ────────── cd frontend && flutter analyze && flutter test
   │     与本地同一条口径；当前 0 issue / 4 条 widget 测试
   │
   └─► [4] MLOps 流水线 ────────── .github/workflows/mlops.yml（每周一 02:00 UTC / 手动）
         Postgres + MLflow → 训练注册 challenger → 深入评估 → 晋升门禁 → 导出 champion
         失败开/更新 mlops-alert issue；不发布线上服务
```

| 段 | 入口 | 跑在哪 | 失败意味着 |
|---|---|---|---|
| 质量门 | `python scripts/ci.py` | 本地 / CI job `quality-gate` | 代码、类型、架构或测试不合规；镜像构建不会启动 |
| 镜像 + 健康检查 | `bash scripts/docker_smoke.sh` | CI job `docker-smoke`（本地需 Docker） | 镜像打不出、容器起不来或三表读不到；该 commit 不合入 |
| 前端 | `cd frontend && flutter analyze && flutter test` | 本地 / CI job `flutter` | 前端静态检查或 widget 测试失败 |
| MLOps | `python backend/scripts/mlops_pipeline.py` | 本地 SQLite / CI job `model-pipeline`（Postgres + MLflow） | 候选未过门禁（exit 2）或流水线失败；不影响普通 PR |

质量门与 Docker 两段刻意分离：Docker 引擎不是每台开发机都有（本仓库开发机实测无 docker/podman/wsl），
把它塞进 `ci.py` 会让质量门因环境差异整条变红。CI 侧用 `needs` 串成质量门 → 镜像链，
本地则按需执行第二段；Flutter job 独立并行，不依赖 Docker。

## 1. 命令手册

| 场景 | 命令（仓库根目录） | 前置 | 退出码 |
|---|---|---|---|
| 全量质量门 | `python scripts/ci.py` | Python 3.11+ 与 `backend/requirements.txt` | 0 全绿 / 1 有步骤失败 |
| 快速质量门（跳过覆盖率） | `python scripts/ci.py --skip-coverage` | 同上 | 同上 |
| Docker 构建 + /ready 冒烟 | `bash scripts/docker_smoke.sh` | Docker 引擎可用 | 0 通过 / 1 断言失败 / 2 环境不具备 |
| Docker 人工取证（8 项判据） | `bash scripts/docker_evidence.sh --out docker-evidence.md` | Docker 引擎可用 | 同上口径 |
| 现场演示（本机进程） | `bash scripts/demo.sh` | 已装后端依赖与 Flutter SDK | — |
| 现场演示（Docker） | `docker compose up -d --build` → `curl -s http://127.0.0.1:8000/ready` | Docker 引擎可用 | — |
| 推荐接口延迟基线 | `python scripts/benchmark.py --requests 200` | 后端依赖已装 | 0 成功 / 1 有请求失败 |
| MLOps 全流水线（本地 SQLite） | `python backend/scripts/mlops_pipeline.py` | mlflow 已装（dev 清单） | 0 晋升 / 2 门禁拒绝 / 1 失败 |
| MLOps 平台（Docker） | `docker compose -f docker-compose.mlflow.yml up -d --build` → `python backend/scripts/mlops_pipeline.py --tracking-uri http://127.0.0.1:5000` | Docker 引擎可用 | 同上；平台健康由 `/health` 判定 |
| 注册表列表 / 门禁预演 | `python backend/scripts/list_models.py`；`python backend/scripts/promote_model.py --version N --dry-run` | mlflow 已装 | 0 成功 / 2 拒绝 / 1 环境错误 |
| 导出 champion | `python backend/scripts/export_champion.py --output backend/models_champion` | 已存在 champion 别名 | 0 成功 / 2 无可导出 / 1 失败 |
| CI | push（main / feature/** / hotfix/**）或 PR 到 main 自动触发 | GitHub Actions | 任一 job 红即阻断 |
| MLOps 定时 CI | 每周一 02:00 UTC + 手动 `workflow_dispatch` | GitHub Actions + Docker | 失败开/更新 `mlops-alert` issue；不阻断普通 PR |

冒烟脚本支持环境变量覆盖：`IMAGE`（默认 `careeros-api:ci`）、`CONTAINER`、`WAIT_SECONDS`（默认 120）。
失败时会自动打印容器日志并清理容器；宿主端口用 `-p 127.0.0.1::8000` 随机映射，不占用本机 8000。

## 2. 结果（最近一次实测）

质量门为 2026-12-07 MLOps 批次本机实测（Python 3.14.6 + 临时 venv，装齐 mlflow/shap）；
此前 2026-12-02 收尾批次基线为 370 collected / 2281 stmts / 87%。
[run 47771469863](https://github.com/lvwanze/CareerOS/actions/runs/47771469863) 的
`quality-gate`、`docker-smoke`、`flutter` 三个 job 于 2026-12-07 全绿，其中 Docker 冒烟
job 71 秒（本机仍无 Docker 引擎）；前端 analyze/test 与推荐延迟基线为 2026-12-07 本机实跑
（Flutter 3.29.3 / Python 3.14.6 + 临时 venv）。2026-12-08 MLOps 平台 workflow
首次在 GitHub Actions 实跑通过（[run 47978243236](https://github.com/lvwanze/CareerOS/actions/runs/47978243236)）。

| 段 | 检查 | 实测值 | 结果 |
|---|---|---|---|
| 质量门 | ruff lint + format | 全 backend + `scripts/ci.py` | PASS |
| 质量门 | mypy | `backend/packages` | PASS |
| 质量门 | architecture | 架构约束 + 守门测试 | 9 passed |
| 质量门 | pytest | 全量（380 collected） | 本机 380 passed（mlflow/shap 齐全）；CI 无 mlflow 时 377 passed + 3 skipped |
| 质量门 | coverage | 2421 stmts，不设硬阈值 | 88%（本机含 mlflow 观测值） |
| 镜像 + 健康检查 | docker build + /ready 冒烟 | CI run 47771469863；镜像构建 → 起容器 → `/ready` 三项断言（200 / status=ready / engine=real） | PASS（2026-12-07，job 07:25:34→07:26:45 UTC，71s） |
| 前端 | `flutter analyze` | `frontend/lib` + `frontend/test` | 0 issue（2026-12-07 本地；CI job `flutter` 同日通过） |
| 前端 | `flutter test` | 4 条 widget 用例 | 4 passed（2026-12-07 本地；CI job `flutter` 同日通过） |
| 延迟基线 | `python scripts/benchmark.py --requests 500 --warmup 50` | 进程内 TestClient，500 次 | **p50 74.2 ms / p95 331.7 ms**（mean 125.5 / min 31.7 / max 1984.0；Windows 11 + Python 3.14.6，2026-12-07 实跑，观测值） |
| MLOps（本地 SQLite） | `mlops_pipeline.py` 全链（bootstrap 50） | Python 3.14.6 / sklearn 1.9.1 / mlflow 3.18.0 | **通过**：v1 首次晋升并导出；二次训练 v2（Hit@5 0.9726）过门禁，v1 标 retired；导出清单 sha256 已核对 |
| MLOps 平台（CI） | `mlops.yml` workflow_dispatch | run 47978243236：Docker 构建 Postgres 16 + MLflow 3 → `/health` → bootstrap 300 全链 | **PASS**：v1 challenger → champion → 导出，工件已上传（2026-12-08） |
| MLOps 门禁拒绝 | `promote_model.py --min-metric 0.99` | 同上 | **exit=2**；champion 别名未移动 |

3 条 skip 为未安装 mlflow 时的追踪/注册集成用例（2 条评估追踪 + 1 条注册表集成）；
装齐 `requirements-dev` 后为 380 passed。MLOps 集成用例在装入 mlflow 后真跑：
`test_model_registry.py` 本机 8 passed，其中训练 run + 注册 + challenger 别名一条会建临时
SQLite，约 29 秒。

延迟基线的口径：进程内 ASGI，不含本机回环网络与前端渲染；同一 commit 连跑两次
p50 为 142.0 → 74.2 ms，差异来自文件缓存与 GC，因此报数时必须同时带环境、样本量，
不能拿它当「性能提升」的分子或分母。原始结果见 `reports/benchmark.json`。

## 3. Known gaps / known boundaries

### 3.1 能力边界（面试主动说）

| 边界 | 事实 | 证据 |
|---|---|---|
| 无鉴权 | 所有 API 无登录与权限校验，只适用于单机演示 / 内网环境 | `backend/packages/service/main.py`（无 auth 中间件） |
| 无生产部署 | 没有反向代理、HTTPS、多副本与资源限额；compose 只证明单机可运行 | `docs/docker部署验证.md` §5 |
| 蒸馏模型是离线资产 | 标签来自 matcher-v1 规则教师分（4200 条合成画像），线上推荐仍由 matcher-v1 规则 API 服务 | `docs/distill_model_card.md`、`backend/models/bundle_meta.json` |
| 覆盖率 88% 是观测值 | `scripts/ci.py` 不设覆盖率硬阈值，回退不会让流水线变红 | `scripts/ci.py`、`AGENTS.md` §3 |
| 解释是模型输出层 | SHAP 解释的是 logit，不是校准后的概率，也不构成因果 | `docs/distill_model_card.md` §四 / §五 |

### 3.2 工程缺口

| # | 缺口 | 影响 | 下一步 |
|---|---|---|---|
| 1 | 本机仍无法复跑 Docker 冒烟（无 docker/podman/wsl） | 本地改 Dockerfile 只能等 CI 验证，不能当场取证 | 有 Docker 的机器跑 `bash scripts/docker_smoke.sh` / `docker_evidence.sh`；CI 已由 run 47771469863 覆盖 |
| 2 | 基础镜像未锁 digest，依赖用区间号 | 同一 commit 不同时间重建可能拿到不同依赖 | 需要可复现时锁 `python:3.11-slim` digest，或改用仓库根 `requirements.lock` |
| 3 | 无镜像漏洞扫描与 SBOM | 供应链风险不可见 | 后续在 docker-smoke 后加 trivy / docker scout（先非阻断） |
| 4 | 镜像本身没有 `HEALTHCHECK` 指令 | 健康检查只在 compose 里；上 K8s 无镜像自述探针 | 迁移编排平台时把探针写进 Deployment |
| 5 | ~~容器内 `predictions.jsonl` 不持久~~（2026-12-07 已修） | 容器重建不丢回流记录 | `docker-compose.yml` 已挂 `careeros-predictions` 命名卷；`CAREEROS_PREDICTIONS_FILE` 可覆盖 |
| 6 | `.dockerignore` 数据白名单靠人工同步 | 将来新增读表若未同步，容器内 `/ready` 会 503 | 改数据依赖时同步白名单，以本冒烟作兜底拦截 |
| 7 | coverage 不设硬阈值 | 覆盖率回退不会让流水线变红 | 视情况设下限（如 85%）或改 diff 覆盖 |
| 8 | CI 无定时构建；docker 冒烟不含 compose healthcheck（前端已由 `flutter` job 覆盖） | 基础镜像漂移、编排问题不会主动暴露 | 加 `schedule` 周期跑 docker-smoke；compose 全链仍用 `docker_evidence.sh` 人工取证 |
| 9 | MLflow 平台本机仍无法复跑（无 Docker） | 本地改 Dockerfile 不能当场取证；CI 已覆盖平台构建、`/health` 与全链 | CI [run 47978243236](https://github.com/lvwanze/CareerOS/actions/runs/47978243236) 已实跑通过（2026-12-08）；本地复跑仍需 Docker |
| 10 | MLflow 无认证、artifact 卷无备份策略 | 公网暴露会裸奔；`down -v` 会删数据 | 生产前置认证反向代理 + 定期备份 Postgres/卷；本地仅内网使用 |
