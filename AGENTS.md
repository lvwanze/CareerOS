# CareerOS 仓库协作规范（AGENTS.md）

> 本文件与 `scripts/ci.py` 配套：
> **下面写的构建与测试命令，与质量门脚本实际执行的命令逐字一致**，改脚本 must 同步改这里。

## 1. 仓库结构

```
backend/
├── packages/
│   ├── core/         契约层：schemas.py、name_text.py
│   ├── training/     算法层：matcher.py、inference.py、model_config.py（参数注册表）、evaluation.py（matcher-v1 加权规则 + 离线评估）、
│   │                 distill.py / explain.py（蒸馏与 SHAP）、attribution.py（可加性归因）、
│   │                 deep_eval.py / explain_audit.py（X2 深入评估 / X4 解释审计）
│   └── service/      服务层：main.py + routers/{health,occupations,recommend}.py
├── data/
│   ├── manifest.json   M1 冻结包元数据（status=frozen, v0.5.0, 28/35/492 行 + sha256）
│   ├── processed/      occupations.csv / skills.csv / occupation_skill.csv
│   ├── eval/           relevance_cases.json（20 例弱标注，离线评估用，见 model_card 6.5）
│   └── reference/      中英映射两表（28 + 35 行）
├── configs/            feature_catalog.yaml（特征目录三表列名，M1 已交付）+ monitor.json（PSI 阈值/基线模式，X12）
├── scripts/            数据构建 / 清洗 / 校验 / 监控 / 训练与推理脚本（23 个 .py，含 monitor.py、drill.py、
│                       build_profile_baseline.py——训练画像基线、predict.py、train.py——M2 收尾的
│                       pointwise 实现、train_distill.py——M5 蒸馏入口、evaluate_deep.py——X2 深入评估、
│                       attribute.py——可加性归因 CLI、pack_bundle.py——模型包导出、
│                       promote_model.py / export_champion.py / list_models.py——MLOps 晋升/导出/列表、
│                       mlops_pipeline.py——训练→评估→晋升→导出编排等）
└── tests/
    ├── acceptance/     六层验收测试（M5 交付；67 个 test_ 函数 / 参数化展开 92 条）
    │   └── reference/  契约模型、参考算法、stub、真实数据加载
    ├── architecture/   架构测试 9 条（4 条分层/路径约束 + 5 条规则守门 test_guardrails.py，X16）+ baseline.py 放行清单
    └── test_*.py       后端原有单元与 smoke 测试
frontend/               Flutter 三页 + models + services
docs/                   契约、数据卡、模型卡、ADR、测试报告
scripts/ci.py           唯一质量门（本文件第 3 节）
scripts/docker_smoke.sh 第二段：Docker 镜像构建 + /ready 冒烟
scripts/benchmark.py    推荐接口 p50/p95 延迟基线
scripts/demo.sh         一键演示（后端 + Flutter Web）
scripts/wait_for_mlflow.py MLflow /health 轮询（流水线/CI 用）
deploy/mlflow/Dockerfile 平台化 MLflow Tracking Server 镜像（Postgres + artifact 卷）
docker-compose.mlflow.yml MLflow 治理面编排（与 docker-compose.yml 的 API 可同时起）
docs/mlops.md           MLOps 平台化说明：Registry / 晋升门禁 / 导出 / 定时流水线 / 边界
.pre-commit-config.yaml 提交前快速检查（X18：ruff lint/format + mypy，与质量门前两步同命令）
pyproject.toml          ruff / mypy / pytest / coverage 统一配置
.github/workflows/ci.yml GitHub Actions，调用同一个 scripts/ci.py
.github/workflows/mlops.yml 每周/手动训练-评估-晋升流水线（失败开 mlops-alert issue）
```

## 2. 环境准备

- Python 3.11+（CI 用 3.11；本地实测 3.13）。依赖：`backend/requirements.txt`。
- 需要额外工具：`ruff`、`mypy`、`coverage`（本仓库 PyPI 官方源可装；清华源缺 ruff 时换官方源）。
- 本地推荐建 `backend/.venv` 并装好依赖；仓库根运行用该 venv 的 python。
- 提交前钩子（X18）：装 `pre-commit` 后执行 `backend/.venv/Scripts/pre-commit install`；
  之后每次 git commit 自动跑 ruff lint / ruff format --check / mypy（与质量门前两步同命令）。
  手动全量检查用 `backend/.venv/Scripts/pre-commit run --all-files`（需 venv 在 PATH 里）。
  注意：钩子只是快速子集，**全量 pytest + coverage 仍以 `python scripts/ci.py` 为准**。
- Windows 若 `core.autocrlf=true`，CSV 会被检出成 CRLF：`.gitattributes` 已固定数据 CSV 为 LF；
  验收测试的数据校验读 git blob 规范字节，不受影响，不要手动改工作区 CSV。

## 3. 构建与测试命令（与 ci.py 逐字一致）

**唯一质量门——一条命令跑全部五步**（仓库根目录执行）：

```bash
python scripts/ci.py
```

它依次执行（可用 `python scripts/ci.py --skip-coverage` 只跑前四步）：

| 步骤 | 实际命令（cwd=仓库根） | 配置位置 |
|---|---|---|
| 1 ruff 静态检查 + 格式检查 | `python -m ruff check backend scripts/ci.py`；`python -m ruff format --check backend scripts/ci.py` | `pyproject.toml [tool.ruff]` |
| 2 mypy 类型检查 | `python -m mypy backend/packages` | `pyproject.toml [tool.mypy]` |
| 3 architecture 架构测试 | `python -m pytest backend/tests/architecture -q` | `backend/tests/architecture/` |
| 4 pytest 全量测试 | `python -m pytest backend/tests -q` | `pyproject.toml [tool.pytest]` |
| 5 coverage 覆盖率 | `python -m coverage erase` → `python -m coverage run --source=backend/packages -m pytest backend/tests -q` → `python -m coverage report` | `pyproject.toml [tool.coverage]` |

任一步失败，`scripts/ci.py` 以非零码退出。本地与 GitHub Actions 调用同一个脚本，
CI 的 workflow 见 `.github/workflows/ci.yml`（push/PR 到 main、feature、hotfix 分支触发）。
架构测试采用「基线 + 显式放行清单」：现状越界在 `backend/tests/architecture/baseline.py`
登记放行，新增越界即构建失败；详见 `docs/架构测试交付说明.md`。

**第二段——Docker 构建 + /ready 冒烟**（2026-12-07 接入；不在 `ci.py` 内，需 Docker 引擎，本地可选、CI 必跑）：

```bash
bash scripts/docker_smoke.sh
```

CI 中由独立 job `docker-smoke` 在 `quality-gate` 通过后执行（`needs: quality-gate`），
链路为「质量门 → 镜像构建 → 健康检查」：构建 `backend/Dockerfile` 镜像 → 随机端口起容器 →
轮询 `GET /ready`，断言 200、`status=ready`、`engine=real`，失败打印容器日志。
退出码 0 通过 / 1 断言失败 / 2 环境不具备（无 docker 或引擎未启动）。
命令、结果与已知缺口见 `docs/engineering.md`；人工 8 项取证仍用 `scripts/docker_evidence.sh`。
首次 CI 已于 2026-12-07 通过（run 47771469863，三个 job 全绿，Docker job 71s）。

**第三段——Flutter analyze + test**（2026-12-07 接入）：独立 job `flutter` 在 `frontend/`
跑 `flutter pub get` → `flutter analyze` → `flutter test`，与本地同一条口径；
当前 analyze 0 issue、4 条 widget 测试通过；首次 CI 同日通过。质量门与镜像链路不变。

**第四段——MLOps 流水线**（2026-12-07 接入，不在 `ci.py` 内）：`.github/workflows/mlops.yml`
每周一 02:00 UTC + 手动触发，起 `docker-compose.mlflow.yml`（Postgres + MLflow 3）→
`backend/scripts/mlops_pipeline.py` 串「数据指纹预检 → 训练注册 challenger → 深入评估 →
晋升门禁 → 导出 champion」；失败开/更新 `mlops-alert` issue，产物上传 Actions artifact。
本地不依赖 Docker 的跑法用默认 SQLite：`train_distill.py --register` →
`promote_model.py` → `export_champion.py`。**线上服务仍读 `backend/models/` 的 matcher
文件包，不 import mlflow，也不自动发布 champion**；规则、回滚与未验证边界见 `docs/mlops.md`。
2026-12-08 首次手动实跑通过（run 47978243236）：平台构建、`/health`、bootstrap 300
全链晋升导出均 PASS；本机仍无 Docker，平台复跑仍需 CI 或具备 Docker 的机器。

实测基线（2026-12-07 MLOps 批次，本地临时 venv 实跑；Python 3.14.6 / mlflow 3.18.0 / shap 0.54.1）：
ruff lint + format PASS / mypy PASS / architecture **9 passed** / pytest **380 passed, 0 skipped**
（`380 collected`）/ coverage **88%**（2421 stmts，观测值，`ci.py` 不设硬阈值）→ 质量门全绿。
CI 只装 `requirements.txt`（无 mlflow）时为 **377 passed + 3 skipped**（2 条评估追踪 + 1 条注册表集成），
按 `requirements-dev` 装齐后为 380 passed。
记录集数：全仓 `backend/tests` 下 `def test_` **329** 个函数，参数化展开后 380 条；
其中 acceptance **67** 个函数展开为 **92** 条。本轮 MLOps 新增 10 个函数
（`test_model_registry.py` 8 + `test_settings.py` 2）；此前 2026-12-02 收尾批次为 319 函数 / 370 条，
2026-12-01 为 267 条 / 1691 stmts，2026-12-02 上午 main `157dc1b` 为 286 条 / 1712 stmts。
历史数字只作对照；引数前以本节实测为准。

## 4. 验收测试的两种模式（重要口径）

`backend/tests/acceptance/` 是 M5 的 92 条验收测试：

- **真实后端模式**（仓库内自带 `packages/service`，或设 `CAREEROS_ROOT`）：
  接口与端到端用例正常执行 → **92 passed / 0 skipped**。
- **自检模式**（无后端，独立数据包）：依赖 `client` 的接口/端到端用例**一律 skip** → **59 passed / 33 skipped**（TC-EX-10 加入后由 30 增至 31，M8 小表 e2e 2 条加入后增至 33）。
  这是组长清单 P0-2「关闭假绿灯」的要求：不再退回 `reference/stub_app.py` 对自身断言产出通过状态。
  stub 只作参考实现保留，不作为验收通过依据；数据版本/映射/契约/算法/推荐层仍对 M1 真实数据执行。

**报告口径**：接口与端到端的验收结论一律以真实后端 92 passed 为准；自检模式的接口 skip 不算通过。

## 5. 提交前检查

1. 在仓库根跑 `python scripts/ci.py`，确认五步全 PASS。
2. 不要改动他人文件（生产代码 `packages/*`、数据 `data/*`）；若 ruff/mypy 报他人存量问题，
   在 `pyproject.toml` 按文件精确豁免并注明归属，不要用 `--fix` 自动改他人代码。
3. 报问题时附 commit hash，便于区分版本问题与环境问题。
4. 提交作者与负责人对应关系已用仓库根 `.mailmap` 归一（M5 P1，已交付）：
   `git log --format='%aN' | sort -u` 实测 5 个名字，与 README 分工一一对应；
   逐人映射与「代提交」说明见 `docs/提交作者与负责人对照表.md`。
