# CareerOS

[![CI](https://github.com/lvwanze/CareerOS/actions/workflows/ci.yml/badge.svg)](https://github.com/lvwanze/CareerOS/actions/workflows/ci.yml)

> **个人能力画像与动态职业发展路径推荐系统**
>
> 机器学习项目实训 · 第一阶段 MVP

## 一、项目介绍

### 1.1 项目背景

传统职业测评工具通常存在三个问题：

- **重兴趣、轻能力：** 更多关注兴趣和性格，缺乏对实际技能储备的量化分析。
- **缺乏市场数据支撑：** 职业推荐与真实就业市场需求脱节。
- **推荐结果静态固定：** 无法根据个人能力变化和市场需求变化提供持续更新的建议。

CareerOS 希望将个人能力画像、职业技能知识库和就业市场数据结合起来，构建一个面向个人职业发展的智能推荐系统。

### 1.2 核心功能

用户填写个人特征和技能水平后，系统完成以下工作：

| 功能模块 | 功能说明 |
|---|---|
| 个人能力画像 | 记录用户技能、掌握程度及个人特征 |
| 职业方向推荐 | 计算个人能力与职业要求的匹配程度，输出 Top-5 职业 |
| 能力差距分析 | 对比当前能力与目标职业要求，识别能力短板 |
| 职业发展路径 | 根据技能差距生成可交互的职业发展树 |
| 市场需求分析 | 结合招聘数据分析职业及技能的市场需求 |

### 1.3 项目技术路线

项目采用 Flutter + Python 技术体系。

- **Flutter：** 用户交互、能力填报、职业推荐展示和发展树可视化。
- **Python：** 数据处理、职业匹配算法、能力差距分析。
- **FastAPI：** 提供后端接口，连接前端与算法模块。
- **Pandas / NumPy：** 数据清洗与数值计算。
- **Pydantic：** 统一数据模型与接口校验。
- **Pytest：** 自动化测试。

数据来源：

- O*NET：职业信息及职业技能要求。
- 招聘市场数据：根据实际可获取的数据源，采集或整理岗位及技能需求信息。

### 1.4 工程证据（一页速览）

> 口径：质量门与测试数字为 2026-12-02 收尾批次实测，唯一权威源为 `AGENTS.md` §3；
> Docker 冒烟与 Flutter CI 于 2026-12-07 接入；首次 CI（run 47771469863）三个 job 全绿，Docker job 71 秒。
> 面试时按「命令 → 输出」现场指认，不背无出处的数字；边界与缺口见 `docs/engineering.md` §3。

| 证据 | 命令（仓库根） | 最新实测 |
|---|---|---|
| 唯一质量门（六项） | `python scripts/ci.py` | ruff lint/format、mypy、architecture、pytest、coverage 六项全 PASS |
| 全量测试 | 同上 | 380 collected：本机装齐 mlflow/shap 为 380 passed；CI 无 mlflow 为 377 passed + 3 skipped（2 条评估追踪 + 1 条注册表集成） |
| 六层验收 | `python -m pytest backend/tests/acceptance -q` | 92 passed / 0 skipped（真实后端模式） |
| 架构守门 | `python -m pytest backend/tests/architecture -q` | 9 passed（分层/路径约束 + 5 条规则守门） |
| 覆盖率 | `python scripts/ci.py` | 88%（2421 stmts，观测值；`ci.py` 不设硬阈值） |
| 破坏实验 | 改坏 SHAP 加和 → 复原 | `2 failed` → 复原后 `6 passed`，sha256 与破坏前一致（`docs/self-assessment.md` §M8） |
| 镜像 + `/ready` | `bash scripts/docker_smoke.sh` | CI job `docker-smoke` 实跑通过：构建镜像 → 起容器 → 断言 200 + `status=ready` + `engine=real`（run 47771469863，71s；本机无 Docker） |
| 前端 | `cd frontend && flutter analyze && flutter test` | analyze 0 issue；4 条 widget 测试全过（2026-12-07 本地 + CI 均通过） |
| 训练复现 | `python backend/scripts/train_distill.py` | 固定种子下 Hit@5 0.9696（教师排序一致性，不是准确率） |
| MLOps 全链 | `python backend/scripts/mlops_pipeline.py` | 本机 SQLite 全链通过：训练注册 → 深入评估 → 晋升 → 导出；二次训练 v2 过门禁、v1 标 retired；门禁拒绝 exit=2（2026-12-07，详见 `docs/mlops.md`） |
| MLOps 平台（CI） | `mlops.yml` workflow_dispatch | Docker 构建 Postgres 16 + MLflow 3 → `/health` → bootstrap 300 全链；v1 challenger → champion → 导出（run 47978243236，2026-12-08） |
| 推荐延迟基线 | `python scripts/benchmark.py --requests 500 --warmup 50` | p50 74.2 ms / p95 331.7 ms（500 次，进程内 TestClient；Windows 11 + Python 3.14.6，观测值，口径见 `docs/engineering.md` §2） |

---

## 二、开发阶段与目标

### 第一阶段：小组实训 MVP

<badge color="success">当前开发阶段</badge>

**开发周期：约一周**

第一阶段以完成一个完整、可运行、可演示的职业推荐系统为目标。

核心实现：

1. 建立小规模职业—技能知识库。
2. 实现用户技能填报与能力画像。
3. 实现基于技能向量的职业匹配算法。
4. 输出 Top-5 职业推荐结果。
5. 实现三档能力差距分析。
6. 根据技能差距生成基础职业发展路径。
7. 通过 FastAPI 完成前后端数据交互。
8. 使用 Flutter 展示推荐结果和发展树。

**第一阶段算法方案：**

优先采用可解释、易实现的基础算法：

- 技能向量化。
- 余弦相似度计算。
- 加权职业匹配排序。
- 技能等级差值计算。
- 规则化发展路径生成。

第一阶段不强制要求训练复杂深度学习模型。算法必须有明确的计算依据，并能够通过测试数据验证。

市场数据优先使用可获取的真实招聘数据样本，必要时采用固定数据快照完成演示，不将实时爬取作为 MVP 的前置条件。

---

## 三、团队分工（5人）

项目组长：吕宛泽（统筹分工、评审、集成与验收）

数据负责人：高帅龙

工作内容：
1. 确定第一阶段使用的职业与技能数据来源。
2. 获取并整理 O*NET 或 ESCO 的小规模职业数据。
3. 建立职业与技能的关联关系。
4. 统一职业 ID、技能 ID，保留原始数据来源和原始 ID。
5. 清理重复、缺失、无效数据。
6. 输出可供算法直接读取的数据文件。

交付物：
`data/raw/`：原始数据（不入库；来源 URL、许可与采集日期记在 `manifest.sources`）。
`data/processed/occupations.csv`：职业数据（28 行，冻结）。
`data/processed/skills.csv`：技能数据（35 行，冻结）。
`data/processed/occupation_skills.csv`：职业技能关联数据（492 行，冻结）。
`manifest.json`：数据来源、版本、处理记录；`files` 逐表记 sha256 与行数，`cleaning_rules` / `processing_log` 记清洗规则与处理过程。
`docs/data_card.md`、`docs/M1_字段确认清单.md`、`docs/源数据调研报告.md`：字段口径、字段确认与数据源调研。
`backend/scripts/build_dataset.py`：从原始数据重建三表；`analyze_dataset.py`：只读统计与指纹核对；`check_feature_catalog.py`：特征目录与三表列一致性校验；`backend/configs/feature_catalog.yaml`：特征目录。
`backend/tests/fixtures/m8_small/`：M8 质量门用的 3×3 只读小表，与冻结三表物理隔离，e2e 用 `tmp_path` 拷贝后运行。

验收标准：
职业和技能数据能够正常读取。
职业与技能 ID 稳定且唯一。
关联数据不存在明显的孤立 ID。
能说明数据来源、清洗方式和字段含义。
至少提供一批可支持 MVP 推荐的职业和技能样本。
三表 sha256 / 行数锁定，可用 `analyze_dataset.py` 现场重算校验。

协作关系：
与赵帝臣确认算法需要的字段。
与代旭确认后端读取的数据结构。

> 补充分交付（加分项，提交 `c854624`，已随 PR #37 合入 main）：
> `docs/design.md`（五问 + 四口径 + Hit@5 主指标与基线）、`docs/adr/ADR-011.md` / `ADR-012.md`、
> `manifest.json` 的 `raw_files.files`（三份 O\*NET 原始 CSV 的 sha256 与行数）与 `cleaning_impact`
> （每条清洗规则影响行数）；三表内容与指纹不受影响。

M2：职业匹配与技能差距算法

负责人：赵帝臣

工作内容：
1. 根据公共数据契约确定算法输入。
2. 将用户技能画像与职业技能需求转化为向量。
3. 实现技能匹配计算。
4. 使用余弦相似度或加权评分进行职业排序。
5. 输出 Top-5 职业推荐。
6. 计算用户当前技能等级与职业要求等级之间的差距。
7. 输出匹配依据、已有技能、待提升技能等信息。
8. 进行基础测试，检查推荐结果合理性。

交付物：
`packages/training/`：算法代码（`matcher.py` 加权打分、`inference.py` 推理层）。
`predict.py` 或统一推理入口：本项目取后者，统一推理入口为 `packages/training/inference.py`
的 `generate_recommendations()`；后端每次推荐请求都走它，不依赖手动运行训练脚本。
`model_config.py`：算法参数注册表，实现在 `packages/training/model_config.py`
（`MatcherConfig` 全部可调参数 + 越界校验 + JSON 快照导出）。
`evaluation.py`：基础评估，实现在 `packages/training/evaluation.py`。
算法输入输出示例：见 `docs/api_spec.md` 第 4 节与 `docs/model_card.md` 第二、三节。
算法使用说明：见 `docs/model_card.md` 第五、九节。

验收标准：
能接收统一格式的用户画像。
能完成职业匹配与排序。
能返回 Top-5 推荐结果（不足 5 个时返回实际可用数量）。
能计算技能差距。
输出字段符合公共数据契约。
能够被后端以稳定方式调用，不依赖手动运行训练脚本。

协作关系：
依赖高帅龙提供的职业与技能数据。
与代旭约定算法调用接口。
与吕宛泽确认前端需要展示的推荐依据。

M3：FastAPI 与招聘数据处理，配合前端实现联调

负责人：代旭

工作内容：
1. 初始化 FastAPI 服务。
2. 实现用户画像请求的数据校验。
3. 实现职业推荐 API。
4. 调用赵帝臣提供的算法推理接口。
5. 整理推荐结果与技能差距数据。
6. 按规则生成基础发展路径数据。
7. 规范统一响应格式和异常处理。
8. 完成招聘数据的基础采集、清洗和统计。

交付物：
`packages/service/`：后端服务。                                                                       `main.py`：服务启动入口。
 `routers/`：接口路由。
 `schemas/`：请求与响应模型。
`services/`：业务组织和算法调用。
 招聘数据样本及清洗说明。
API 调用示例。

验收标准：
FastAPI 能正常启动。
推荐接口能够接收有效画像。
能正确调用算法并返回结果。
HTTP 状态码和业务响应格式统一。
能处理缺失字段、非法技能等级等异常输入。
能生成符合约定结构的发展路径。
 招聘数据能够说明来源、字段和处理方式。

协作关系：
依赖高帅龙的数据结构。
依赖赵帝臣的算法调用接口。
与吕宛泽完成 Flutter 联调。
与薛宏博完成接口测试。

M4：Flutter 前端与系统集成

负责人：吕宛泽

工作内容：
1. 确定 MVP 前端页面结构。
2. 实现用户基本信息和技能画像填报。
3. 实现职业推荐结果展示。
4. 实现 Top-5 职业推荐卡片。
5. 实现职业匹配依据与技能差距展示。
6. 实现基础发展路径可视化。
7. 先使用 Mock 数据完成页面开发。
8. 后端接口稳定后进行真实 API 联调。
9. 统一加载、空数据、异常和失败状态。

交付物：
Flutter 页面代码。
用户画像输入页面。
职业推荐页面。
技能差距展示组件。
发展路径可视化组件。
API 调用与数据解析代码。
前后端联调记录。

验收标准：
页面能够正常运行。
用户可以提交画像。
能正确展示职业推荐结果。
能展示已有技能和待提升技能。
能展示基础发展路径。
能正确处理请求失败和空结果。
真实接口联调通过。

协作关系：
以 `data_contract.md` 为字段依据。
以 `api_spec.md` 为接口依据。
先 Mock，后联调，避免等待后端完成才开始开发。

M5：测试、质量控制与实验报告

负责人：薛宏博

工作内容：
1. 根据需求文档整理功能测试清单。
2. 编写数据结构和字段校验测试。
3. 编写算法输入输出测试。
4. 编写职业推荐与技能差距测试。
5. 编写 FastAPI 接口测试。
6. 检查异常输入、空数据和边界情况。
7. 参与端到端联调。
8. 整理实验过程、技术路线、测试结果和项目报告。

交付物：
`tests/`：自动化测试。
测试用例文档。
 测试执行结果。
Bug 清单及修复状态。
实验报告初稿 最终报告和项目运行说明。

验收标准：
核心业务流程有对应测试。
主要接口的正常和异常情况均有覆盖。
能记录发现的问题及修复情况。
报告中的实现内容与实际代码一致。
区分已实现功能与未来扩展设想。

协作关系：
测试贯穿数据、算法、后端和前端开发。
## 四、项目目录结构

前后端位于同一仓库的两个独立项目目录中：Flutter 只维护客户端代码，FastAPI 及算法、数据处理代码统一归入后端。

```text
CareerOS/
├── frontend/                    # Flutter 项目
│   ├── lib/
│   │   ├── main.dart
│   │   ├── models/
│   │   └── services/
│   ├── pubspec.yaml
│   └── pubspec.lock
├── backend/                     # FastAPI 与算法项目
│   ├── packages/
│   │   ├── core/
│   │   ├── service/routers/
│   │   └── training/
│   ├── models/                   # 模型包：model.pkl + bundle_meta.json + samples.csv（入库，开箱可推理）
│   ├── reports/                  # 训练与评估报告（json + md，入库，供核对）
│   ├── configs/
│   ├── data/                     # 三张冻结表 + manifest.json（sha256 登记）
│   ├── scripts/                  # 训练 / 推理 / 解释 / 数据构建脚本
│   ├── tests/
│   ├── .venv/                    # 本地环境，不提交 Git
│   ├── requirements.txt          # 区间号：CI 与 Docker 装它
│   └── requirements-dev.txt      # 开发工具（ruff/mypy/coverage/pytest）
├── docs/
├── scripts/                      # ci.py（唯一质量门）/ docker_smoke.sh（镜像构建 + /ready 冒烟）/ snapshot_openapi.py / docker_evidence.sh / benchmark.py（推荐延迟 p50/p95）/ demo.sh（一键演示）/ wait_for_mlflow.py（MLflow 健康等待）
├── deploy/mlflow/                # 平台化 MLflow Tracking Server 镜像（Postgres + artifact 卷）
├── docker-compose.yml            # API 单机编排（预测回流卷）
├── docker-compose.mlflow.yml     # MLflow 治理面编排（与 API 可同时起）
├── pyproject.toml                # 质量门配置 + [project] 包元数据
├── requirements.lock             # 运行时精确版本（uv pip compile 生成，干净环境复现用）
├── .python-version               # 3.11（与 CI / Dockerfile 对齐）
├── .gitignore
└── README.md
```

安装路径记住一句：**要复现数字，用 `requirements.lock`；要跟随上游补丁，用 `requirements.txt`。**

### 本地启动

后端在 `backend/` 目录运行：

```powershell
cd backend
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
uvicorn packages.service.main:app --reload
```

运行后端测试：

```powershell
cd backend
pytest
```

前端在另一个终端运行：

```powershell
cd frontend
flutter pub get
flutter run
```

前端测试：`flutter test` 跑 4 条 widget 用例（启动加载 + 推荐页空结果 / 接口错误 / 超时三态）；
真实联调用例 `test/live_e2e_scratch.dart` 文件名不匹配 `*_test.dart`，需手动执行
`flutter test test/live_e2e_scratch.dart` 才会跑。它不在 `flutter test` 与 CI 里的原因：
用例要连真实后端（`setUpAll` 会用 `backend/.venv` 的 python 自起自停 uvicorn，
若 8000 端口已有服务则直接复用），而 CI 的 flutter job 只跑 analyze + widget test，
不起 uvicorn；答辩现场请在 `backend/.venv` 装好依赖后再跑这一条。

一条命令演示（后端 + Flutter Web，Git Bash）：

```bash
bash scripts/demo.sh
```

脚本先起后端并轮询 `/ready`，再启动 Flutter Web（默认 8000 / 8090）；退出时自动停后端。
后端需已按上面的步骤装好依赖。

推荐接口延迟基线（进程内 TestClient，不含网络开销）：

```bash
python scripts/benchmark.py --requests 200
```

### 从零复现（干净环境 → 跑出结果）

这一节给"换台机器重新走一遍"用：五步、每步的期望输出都写在下面。对不上先看第 5 节的
「常见失败」，别急着改代码。**所有命令都在仓库根目录执行**（不是 `backend/` 里）。

**第 0 步 · 前提**

- Python **3.11 或以上**。仓库根有 `.python-version`（内容 `3.11`），CI 与 `backend/Dockerfile`
  也都是 3.11；本机用 3.13 能跑，但依赖锁按 3.11 解析，保证镜像装得上。
- Git。**不需要 Docker**，**不需要联网下载数据**：三张冻结表随仓库分发（共约 38 KB）。

**第 1 步 · 克隆**

```powershell
git clone git@github.com:lvwanze/CareerOS.git
cd CareerOS
```

期望：`ls` 能看到 `backend/ docs/ scripts/ pyproject.toml requirements.lock`。
克隆完成时三张 CSV 是 **LF 行尾**（`.gitattributes` 强制），这一点后面校验 sha256 时要用。

**第 2 步 · 建环境并装依赖（一条命令）**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.lock -r backend/requirements-dev.txt
```

期望输出（版本号必须与锁文件一致，节选）：

```
Successfully installed fastapi-0.165.0 numpy-2.4.6 pandas-3.1.2 pydantic-2.14.4
  scikit-learn-1.9.1 shap-0.51.0 uvicorn-0.55.0 ... coverage-7.x ruff-0.17.x mypy-2.x
```

- `requirements.lock` 是**运行时精确版本**（`uv pip compile` 生成，目标 3.11）；
- `backend/requirements-dev.txt` 补 `ruff / mypy / coverage / pytest`（质量门要用）。

`pyproject.toml` 里有 `[project]`，所以也可以 `pip install -e ".[dev]"` 把 `backend/packages`
装进环境；但**跑质量门不需要**——`scripts/ci.py` 自己会设 `PYTHONPATH=backend`。

**第 3 步 · 质量门（约 3 分钟）**

```powershell
python scripts/ci.py
```

期望输出（末尾汇总必须六项全 PASS）：

```
380 passed, 3 warnings in 123.98s
TOTAL                                                  2421    229    686   109    88%
  PASS  ruff-lint (exit=0)
  PASS  ruff-format (exit=0)
  PASS  mypy (exit=0)
  PASS  architecture (exit=0)
  PASS  pytest (exit=0)
  PASS  coverage (exit=0)
质量门全绿
```

> 用例条数会随提交增长（2026-12-07 MLOps 批次为 380 collected / 2421 stmts / 本机 88%），
> 判定标准是**六项全 PASS**，不要把上面的具体条数当断言——条数对不上不代表失败，
> 只有出现 `FAIL` 或非零退出才算不过。
>
> 上面是装齐 `requirements-dev`（含 mlflow/shap）的本机输出；CI 只装 `requirements.txt` 时为
> **377 passed + 3 skipped**（2 条评估追踪 + 1 条注册表集成），覆盖率会略低。

`3 warnings` 是 `StarletteDeprecationWarning`、名称映射脚本子进程的 GBK 解码告警与
MLflow 3 的 `codecs.open` 弃用告警，不影响结果。

**第 4 步 · 训练模型包（约 30 秒）**

```powershell
python backend/scripts/train_distill.py
```

期望输出：

```
训练完成：4200 条合成画像，训练/验证/测试 = 2926/617/657
测试集：Top-1 一致率 0.6621，Hit@5 0.9696，MRR 0.7938，NDCG@5 0.9636
对比（决策树）：Top-1 一致率 0.516，Hit@5 0.6104，MRR 0.5743，NDCG@5 0.6299
决策规则：K=5（验证集选定）
报告：backend/reports/train_report.json
报告：backend/reports/train_report.md
模型包：backend/models/model.pkl
模型包：backend/models/bundle_meta.json
```

**四个指标必须逐位相同**（固定种子 `DEFAULT_SEED`）。至于"报告文件逐字节相同"，
条件是**同一套环境**，缺一项就会差一点点。2026-12-01 在本机逐项试过，结论如下：

| 变量 | 不加控制会怎样 | 怎么对齐 |
|---|---|---|
| 工作区 CSV 行尾 | `data.fingerprint.sha256_computed` 三行不同 + 多一行 sha256 警告 | 见下一节「sha256 说明」；新克隆是 LF，不受影响 |
| `numpy` / `pandas` 版本 | JSON 的 `dependencies` 段两行不同 | 用 `requirements.lock`（或显式 pin 到目标版本） |
| Python 补丁版本 | JSON/MD 的 `dependencies.python` 一行不同 | 需要**同一个补丁版本**（入库那份是 3.12.16） |
| 是否带 `--explain` | 入库那份有 `explanation` 段，不加就整段缺失 | 复现入库版本要带 `--explain` |

实测数据（3.13.14 + 锁文件 + LF 数据 + `--explain`）：JSON 与 MD 与入库版本的差异
**只剩 `dependencies.python` 这一个字段**（`3.13.14` vs `3.12.16`），
数据指纹、配置指纹（`551e0b92…`）、四个指标、解释段全部逐字节相同。
换句话说：**换解释器补丁版本是唯一还会动的变量**；想完全一致就用 3.12.16 重建环境。

顺带一个提醒：报告里的 `dependencies` 是**如实记录**当时环境，跨机器不同不算错，
比对时请排除这一段，别把"环境记录"当成"结果不一致"。

**第 5 步 · 推理与单条解释**

```powershell
python backend/scripts/predict.py --input backend/models/samples.csv
python backend/scripts/explain.py --sample-id sample-1
```

期望输出（节选，前者是 JSON、后者是表格）：

```
{"model_version": "distill-v1.0.0", "decision_rule": {"type": "top_k", "k": 5}, "sample_count": 3,
 "predictions": [{"sample_id": "sample-1", "predictions": [
   {"occupation_id": "OCC-ONET-15-1254.00", "occupation_name": "Web Developers", "probability": 0.8484},
   {"occupation_id": "OCC-ONET-15-1251.00", "occupation_name": "Computer Programmers", "probability": 0.0764}, ...]}]}

样本 sample-1 → OCC-ONET-15-1254.00  Web Developers
基准值 base = +2.475102
  +5.025565  Programming / 编程
  ...
base + Σ贡献 = +11.896882 ；模型原始输出 = +11.896882
残差 = 1.776e-15（容差 1e-09，清单要求 < 1e-6）→ 等式闭合 ✅
```

想跑在线服务，再补一条（`/ready` 要看到 `engine: real` 与 28/35/492 三个数）：

```powershell
$env:PYTHONPATH="backend"; python -m uvicorn packages.service.main:app --port 8010
```

**可选 · MLOps 治理面（训练 → 评估 → 晋升 → 导出）**

线上服务仍由 matcher-v1 规则引擎提供服务，不 import MLflow；MLflow 注册表只做离线治理：

```powershell
# 本地 SQLite：训练 + 记 run + 注册 challenger（不覆盖 backend/models/）
python backend/scripts/train_distill.py --register --models-dir backend/models_candidate

# 看版本 / 门禁预演 / 晋升 / 导出 champion
python backend/scripts/list_models.py
python backend/scripts/promote_model.py --version 1 --dry-run
python backend/scripts/promote_model.py --version 1
python backend/scripts/export_champion.py --output backend/models_champion

# 平台化（Postgres + MLflow，需要 Docker）
docker compose -f docker-compose.mlflow.yml up -d --build
python scripts/wait_for_mlflow.py --url http://127.0.0.1:5000
python backend/scripts/mlops_pipeline.py --tracking-uri http://127.0.0.1:5000
```

默认晋升门槛：候选测试集 Hit@5 ≥ 0.95，且不得比现役 champion 低超过 0.01；
首次晋升无 champion 时只需满足绝对下限。`--force` 是人工兜底，会留下 `forced` 标签。
完整架构、别名生命周期、发布/回滚、定时 CI 与未验证边界见 [`docs/mlops.md`](docs/mlops.md)。

### 数据来源与 sha256

- **来源**：O*NET 31.0（2026-08 发布），`https://www.onetcenter.org/dl_files/database/db_31_0_csv/`
- **许可**：CC BY 4.0，需标注来源；美国就业市场数据，不代表中国就业市场
- **数据集版本**：`0.5.0`，冻结于 2026-11-18，登记在 `backend/data/manifest.json`
- **口径**：职业白名单 28 个、技能 35 条、关联 492 条；只收 `importance ≥ 3.0`，
  不新增列，`required_level = round(LV×4/7)`

| 文件 | 行数 | sha256（LF 字节） |
|---|---|---|
| `backend/data/processed/occupations.csv` | 28 | `087a2484e1a6db12497dda2bbbadf8bc37bfe50adb741c18334d0b5e00cc2512` |
| `backend/data/processed/skills.csv` | 35 | `59ca8b64bb1c295cc6fb4a5e84ba3429cb21e20d3a6d09c671132e19825a12db` |
| `backend/data/processed/occupation_skills.csv` | 492 | `00044bd0943fd019b7805633f0b6412258c71dd4c1fa6b11997020e75e02f8bb` |

**这三个哈希算的是"LF 换行"的字节**，这是最容易踩的一处：

- 仓库里存的就是 LF（`.gitattributes`：`backend/data/**/*.csv text eol=lf`），所以新克隆的
  工作区文件算出来应当与上表一致；
- 若你在 Windows 上用 `Get-FileHash` 算出**不一样**的值，通常不是数据被改了，而是这份工作区
  的文件被检出成 CRLF（老克隆、或有人用 Excel 打开后另存过）。字节变了，哈希自然变；
- 因此架构测试 `test_data_fingerprint_intact` **不读工作区文件**，而是用
  `git show HEAD:<path>` 取规范字节再算（见 `backend/tests/architecture/test_architecture.py`
  的 `_canonical_bytes`）——这样 Windows 的 CRLF 不会把质量门弄红；
- 校验正确姿势：

```powershell
git show HEAD:backend/data/processed/occupations.csv > occ.lf.csv
python -c "import hashlib,pathlib;print(hashlib.sha256(pathlib.Path('occ.lf.csv').read_bytes()).hexdigest())"
# 087a2484e1a6db12497dda2bbbadf8bc37bfe50adb741c18334d0b5e00cc2512
```

- 老克隆想把工作区文件改回 LF，别用 `git checkout-index -f`（实测它不重写已存在的文件），
  正确做法是删掉再从索引检出：

```powershell
Remove-Item backend/data/processed/occupations.csv,backend/data/processed/skills.csv,backend/data/processed/occupation_skills.csv
git checkout -- backend/data/processed/
git ls-files --eol backend/data/processed   # 三行都应是 i/lf w/lf
```

  （`git status` 不会变化——行尾是检出属性，不是内容修改。）

原始 O*NET CSV 不在仓库里（`backend/data/raw/` 已忽略）。要重建三表，按
`backend/scripts/build_dataset.py` 头部说明下载三份原始文件并核对哈希，再运行该脚本，
产出应与上表逐字节一致。

### 常见失败

| 现象 | 原因 | 处理 |
|---|---|---|
| `ModuleNotFoundError: No module named uvicorn` | 没装依赖，或用的不是 `.venv` 里的解释器 | 确认已激活 `.venv`；`python -m pip install -r requirements.lock` |
| `ModuleNotFoundError: No module named packages` | 不在仓库根执行，或没设 `PYTHONPATH` | 脚本一律在仓库根跑；`scripts/ci.py` 会自己设 |
| 训练时报 `数据文件 sha256 与 manifest 不一致` | 工作区 CSV 是 CRLF（见上一节） | 新克隆应为 LF；老克隆用 `git show HEAD:...` 校验，或重新检出这三份 CSV |
| Python 3.11 装 numpy 失败 | 用了 `requirements.txt` 且源里解析到 numpy 2.5（要求 ≥3.12） | 用 `requirements.lock`（按 3.11 解析到 2.4.x） |
| `mlflow` 相关的 3 条测试 skip | 未装 mlflow（它在 dev 清单里，生产镜像不装） | 预期行为，不算漏测 |
| `python scripts/ci.py` 报 `ruff format` 失败 | 改了代码没格式化 | `.\.venv\Scripts\python -m ruff format backend scripts/ci.py` |

### 模块边界

遵循模块解耦原则：

- `core`：定义公共数据结构和业务契约。
- `training`：负责职业匹配、推荐及算法计算。
- `service`：负责 HTTP 接口、业务编排和调用算法。
- `Flutter`：负责用户交互与数据展示，不重复实现核心推荐算法。
- `tests`：验证各模块及完整调用链路。

禁止后端反向依赖训练入口或训练脚本。后续模型升级时，尽量保持后端调用接口不变。

---

## 五、核心数据流与系统运行流程

### 5.1 数据准备

```text
O*NET 
      │
      ▼
职业与技能原始数据
      │
      ▼
数据清洗与标准化
      │
      ▼
职业—技能知识库
      │
      ├──────────────┐
      ▼              ▼
职业技能要求      招聘市场数据
      │              │
      └──────┬───────┘
             ▼
       推荐算法的数据输入
```

### 5.2 用户推荐流程

```text
Flutter 用户填报
       │
       ▼
FastAPI 接收请求
       │
       ▼
用户技能向量构建
       │
       ▼
职业匹配算法
       │
       ├── Top-5 职业推荐
       │
       ├── 技能差距分析
       │
       └── 发展路径生成
               │
               ▼
        FastAPI 返回结果
               │
               ▼
        Flutter 页面展示
```

### 5.3 模块交接关系

| 上游 | 交付物 | 下游 |
|---|---|---|
| M1 / M8 | 数据字段、业务规则、公共数据契约 | 全体成员 |
| M2 | 职业知识库、技能映射 | M3、M5 |
| M3 / M4 | 匹配算法、推荐结果、差距计算 | M5 |
| M5 | FastAPI 接口、统一响应 | Flutter |
| M7 | 测试结果、问题反馈 | 全体成员 |

---

## 六、第一阶段开发计划

**目标周期：6 天左右，以实际课程截止时间为准。**

| 时间 | 核心任务 | 阶段成果 |
|---|---|---|
| 第 1 天 | 需求统一、数据契约、项目初始化 | 工程框架与接口规范 |
| 第 2 天 | 职业知识库、基础算法、后端接口 | 数据和算法初版 |
| 第 3 天 | 推荐算法、能力差距、Flutter 页面 | 核心功能初版 |
| 第 4 天 | 前后端联调、发展树实现 | 完整业务链路 |
| 第 5 天 | 功能测试、问题修复 | 稳定运行版本 |
| 第 6 天 | 报告整理、系统演示、成果验收 | 最终交付版本 |

开发原则：

1. 所有模块优先完成最小可运行版本。
2. 前端可以先使用模拟数据开发，不等待后端完成。
3. 算法必须提供独立运行入口和测试样例。
4. 每个模块完成后及时提交 Git。
5. 优先打通完整链路，再考虑算法和界面的优化。

---

## 七、第一阶段验收标准

第一阶段结束时，至少需要完成以下功能：

> 勾选口径（2026-12-07 MLOps 批次复跑：验收 92 passed、全量 380 collected、质量门六项全 PASS；此前含 PR#20 前端接通、PR#21 后端可观测性）：
> 只勾当前代码上有对应测试或可现场指认证据的功能。前端三页已全走真实接口。详见 `docs/测试执行结果.md`。

- [x] 能够读取并使用职业—技能知识库。（数据层 21 条：28 职业 / 35 技能 / 492 关联，manifest 哈希与行数校验通过）
- [x] 用户能够填写个人技能及等级。（后端 `SkillInput` 严格整数校验；问卷 `questionnaire_page.dart:115-116,155-156` 采集 `self_level` + `evidence_level` 并随画像提交，端到端已通）
- [x] 能够生成用户技能画像。（后端 `ProfileInput` 已实现，`tests/acceptance` 画像用例通过）
- [x] 能够计算职业匹配度。（算法 matcher-v1 有单测；推荐页 `recommendation_page.dart:40` 调 `ApiService.fetchRecommendations` 接真实结果，展示匹配分与依据）
- [x] 能够输出 Top-5 职业推荐。（TC-API-03 断言恰好 5 条、按分数降序，`96db006` 实测通过）
- [x] 能够计算并展示能力差距。（后端产出 `skill_gaps`，前端 `models/recommendation.dart:63` 解析、`recommendation_page.dart:165-167` 按三档展示，`96db006` 已接通）
- [x] 能够生成基础职业发展路径。（TC-API-05/06 校验真实三层树结构与 `/api/v1/tree`，树页 `skill_tree_page.dart:41` 走真实接口，实测通过）
- [x] FastAPI 能够正常接收请求并返回结果。（TC-API-01/02，`/health` 与 `/recommendations` 200，实测通过）
- [x] Flutter 能够展示完整推荐结果。（三页全用 `ApiService`：`questionnaire_page.dart:52`、`recommendation_page.dart:40`、`skill_tree_page.dart:41`，响应模型已解析展示，PR#20 已合入 main）
- [x] 核心算法与 API 测试通过。（`python -m pytest backend/tests/acceptance -q` → 92 passed / 0 skipped；全量 `380 collected`（本机 380 passed）、覆盖率 88%，2026-12-07 MLOps 批次实测，口径以 `AGENTS.md` §3 为唯一权威源）
- [x] 能够完成一次完整的系统演示。〔2026-12-02 实测：后端 8000 + Flutter Web 8090，填报页 → 推荐页（后端 matcher-v1 真实结果：已掌握 2 / 待提升 20 / 待验证 0）→ 发展树（真实 25 节点 · 3 层，达标 2/22），三页点击走通；演示录屏可按答辩需要补录〕

---

## 八、项目开发规范

### Git 协作

- 各成员只负责自己所属模块的日常开发。
- 公共数据结构修改前必须沟通。
- 不直接向 main 提交未经检查的大量修改。
- 每个功能完成后及时提交。
- 不上传原始大数据、模型缓存及个人环境文件。

推荐提交格式：

```text
feat: add career recommendation
fix: correct skill gap calculation
docs: update project specification
test: add API integration tests
refactor: improve data processing
```

### 数据与接口规范

统一使用 Pydantic 定义核心数据结构。

API 响应统一采用：

```json
{
  "code": 200,
  "message": "success",
  "data": {},
  "request_id": "req_xxx"
}
```

前端需要同时检查 HTTP 状态码与业务 code。

所有模块必须遵循统一的数据字段和业务口径，不允许各自定义互不兼容的数据格式。

---

## 九、项目最终目标

CareerOS 不只是一个根据用户兴趣推荐职业的测评工具，而是希望建立个人能力与真实就业需求之间的联系。

我们希望最终实现：

**了解自己具备什么能力 → 找到适合自己的职业方向 → 发现与目标职业之间的差距 → 明确下一步能力提升方向。**

第一阶段完成可运行的职业推荐 MVP；后续可继续研究动态职业需求建模、个性化推荐和职业发展路径规划。

让职业推荐从一次性的结果展示，逐步发展为能够持续更新的个人职业发展辅助
