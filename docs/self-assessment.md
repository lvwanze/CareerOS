# CareerOS 自评表（任务书 M1–M9 + A/B 档扩展项）

> 口径：基础模块按任务书 M1–M9 逐项列证据；扩展项申报 A 档（X1 / X8 / X12 / X22，共 25 分）
> 与 B 档（X2 / X4 / X16 / X18，共 30 分）；其余 X 项未申报。
> 认领方式：分工一律按**任务书 M1–M9** 列（见下节），每条证据标注负责人；同一成员可参与多个模块。
> 本表所有条目均已在收尾批次收口；历史分支 / PR 状态保留在证据列，便于追溯。
> 各成员的补充交付证据（数据 / 算法 / 后端 / 前端 / 测试）集中在附录 A–E，不单独计分，也不使用任务书编号。
> 全部命令在仓库根实测（2026-12-02 收尾批次；分支 `feat/final-completion` 基于 main `8da4990`）：
> 全量 370 collected —— 本机 368 passed + 2 skipped、coverage 87%（2281 stmts；2 条 mlflow 用例因未装依赖 skip，
> tracking.py 未覆盖）；验收 92 passed / 架构 9 passed；质量门六项全 PASS，输出为原文摘录。
> 最新 main 状态：PR #31（配置系统 / 锁文件 / README 从零复现）、PR #35（M2 收尾）、
> PR #36（README / 自评同步）、PR #37（M1 design.md / ADR / manifest 补全）、PR #38（最新基线同步）均已合入；
> M3 训练参数配置化、M4 特征目录唯一来源、前端 `flutter test` 已在收尾分支补齐（见 §M3 / §M4 / 附录 D）。
> 发布 tag 已打：`step-1`…`step-10` 对应 10 个里程碑集成提交，`final` 指向收尾功能提交 `f0cb602`；逐条映射见 §M2 表后注。
> 诚实性总声明：M5–M7 的训练标签来自 **matcher-v1 规则打分（行为克隆 / 蒸馏）**，不是真实用户数据；
> 模型卡、训练报告、模型包元数据、预测器输出四处均有同一句声明，不把拟合指标当线上效果。

## 分工（按任务书 M1–M9）

> 项目组长：吕宛泽（统筹分工、评审、集成与验收）。

| 任务书模块 | 负责人 | 主要工作 | 证据位置 |
| --- | --- | --- | --- |
| M1 问题定义与设计文档 | 高帅龙（主笔）、赵帝臣（算法口径）、薛宏博（证据归档） | design.md 五问与四口径、主指标与朴素基线（随机 0.1979 / 热度 0.4505）、≥2 条 ADR；赵帝臣按数据契约确定算法输入 | §M1 |
| M2 仓库骨架与环境 | 代旭（README / 依赖锁 / 可安装包）、吕宛泽（里程碑 tag）、赵帝臣（train_distill / predict 命令与预期输出）、薛宏博（证据归档） | 提交历史与 tag、依赖锁定与 Python 版本、README「从零复现」整段（clone→venv→安装→ci.py→train_distill→predict） | §M2 |
| M3 配置与可复现 | 赵帝臣（超参外置）、代旭（settings 配置系统）、薛宏博（证据归档） | TOP_K=5 / DIVERSITY_THETA=0.90 / 随机种子 / 切分比例 / 蒸馏超参收进 `backend/configs/`，未知键报错，配置指纹沿用现有机制；matcher 超参在 `model_config.py`，训练参数在 `configs/training.json` + `train_config.py` | §M3 |
| M4 数据准备与数据集契约 | 高帅龙（manifest / 清洗规则）、赵帝臣（feature_catalog 唯一来源）、代旭（招聘数据采集与统计）、薛宏博（证据归档） | 来源许可与原始 sha256、每条清洗规则影响行数、切分口径、特征清单、manifest 完整度；代旭完成招聘数据基础采集 / 清洗 / 统计 | §M4、附录 A |
| M5 训练、基线与评估 | 吕宛泽 | 蒸馏训练、四模型同口径对比、验证集决策规则、报告代码生成 | §M5 |
| M6 模型解释 | 吕宛泽 | SHAP 全局与单条解释、加和测试、局限说明 | §M6 |
| M7 模型包与推理入口 | 吕宛泽 | bundle 元数据、CLI 推理、输入校验、加载核对 | §M7 |
| M8 测试与质量门 | 薛宏博（测试设计与验收）、吕宛泽（质量门与破坏实验） | 薛：功能测试清单、数据结构与字段校验测试、算法输入输出测试、职业推荐与技能差距测试、FastAPI 接口测试、异常输入 / 空数据 / 边界检查、端到端联调、测试结果与实验报告整理；吕：ci.py 一条命令质量门、纯函数单测、合成 e2e、破坏实验 | §M8、附录 E |
| M9 与编程智能体协作 | 吕宛泽 | AGENTS.md 与质量门一致、ai-log 提示词留痕、AI 出错实例 | §M9 |
| 扩展 A 档（X1 / X8 / X12 / X22，25 分） | 吕宛泽（主笔）、代旭（X8 服务实现与维护） | 多模型对比、推理服务（FastAPI 初始化、画像校验、推荐 API 调用 matcher-v1、推荐结果与技能差距整理、发展路径、统一响应与异常）、漂移检测、架构与接口文档 | §扩展 A 档、附录 C |
| 扩展 B 档（X2 / X4 / X16 / X18，30 分） | 吕宛泽 | 深入评估、解释审计、守门测试、CI 与提交前检查 | §扩展 B 档 |

## M1 问题定义与设计文档（10 分）— 高帅龙（主笔）/ 赵帝臣（口径）

| 验收点 | 证据（文件 / 命令） | 状态与预期输出 |
| --- | --- | --- |
| 主指标、理由与朴素基线值（2 分） | `backend/reports/train_report.md` §3 四行对照表；重生成 `python backend/scripts/train_distill.py` | ✅ 主指标 Hit@5：蒸馏 0.9696；同口径朴素基线：随机 0.1979、热度 0.4505。报告由代码生成，删除重跑逐字节一致 |
| 五问（3 分） | `docs/design.md`（138 行，已随 PR #37 合入 main）、`docs/problem.md`（现有素材）、`docs/model_card.md` | ✅ 已在 main（高帅龙，c854624）：按五问成文，含 ≥3 条「不做什么」 |
| 四口径（4 分） | `docs/design.md` 四口径段（高帅龙主笔、赵帝臣供算法口径；已随 PR #37 合入 main） | ✅ 口径文档已在 main；口径本身由代码与模型卡落地：样本=合成画像 4200 条（seed 42）；标签=matcher-v1 教师分；切分=按标签分层 70/15/15；决策=验证集选 K=5 |
| ≥2 条 ADR（1 分） | `docs/adr/ADR-011.md`、`docs/adr/ADR-012.md`（已随 PR #37 合入 main），`docs/decisions.md` ADR-001…014 | ✅ 已在 main：`docs/adr/` 2 条按任务书格式（高帅龙），与 `decisions.md` ADR-001…014 并存 |

## M2 仓库骨架与环境（5 分）— 代旭 / 赵帝臣（命令输出）/ 吕宛泽（tag）

| 验收点 | 证据（文件 / 命令） | 状态与预期输出 |
| --- | --- | --- |
| 提交历史 + 里程碑 tag（1 分） | `git rev-list --count HEAD`；`git tag -l` | ✅ 提交 204 次（远超 8 次有意义提交）；tag 已打 11 个：`step-1`…`step-10` + `final`，映射见本节表后注 |
| 依赖锁定 + Python 版本（2 分） | `requirements.lock`（153 行精确版本，uv 0.13.10 按 3.11 解析）+ `.python-version`（3.11）+ `backend/requirements-dev.txt`（质量门工具）；生成命令与理由写在 lock 文件头部 | ✅ 已合入 main（代旭，PR #31）：干净 venv 一条命令 `python -m pip install -r requirements.lock -r backend/requirements-dev.txt` 装齐 |
| 可安装包（1 分） | `pyproject.toml`：`[build-system]` + `[project]`（name=careeros、dependencies、optional-dependencies.dev）+ `[tool.setuptools]`（package-dir=backend、namespaces=true） | ✅ 已合入 main（代旭，PR #31）：`pip install -e .` 后 `python -c "import packages.service.main"` 通过 |
| .gitignore + README 从零复现（1 分） | `.gitignore`（数据 / 模型 / 密钥 / mlflow 产物）；`README.md` 的「从零复现」「数据来源与 sha256」「常见失败」三节；`AGENTS.md` §3 质量门命令表 | ✅ 已合入 main（代旭，PR #31）：clone→venv→`pip install -r requirements.lock`→`python scripts/ci.py`→`train_distill`→`predict` 全链路，每步给期望输出 |

> **tag 映射**（均指向实际集成提交，可用 `git show <tag>` 核对）：
> `step-1` PR #4 算法与模型首次集成 → `step-2` PR #6 契约与算法收口 → `step-3` PR #16 前端接真实 API →
> `step-4` PR #18 API 契约 v2 / 真实发展树 → `step-5` PR #19 六层验收测试 → `step-6` PR #21 可观测性与部署 →
> `step-7` PR #30 M5–M9 训练 / 解释 / 模型包 → `step-8` PR #33 M8 质量门 → `step-9` PR #35 M2 收尾 →
> `step-10` PR #31 M3 配置 / 锁文件收尾；`final` 指向收尾功能提交 `f0cb602`（M3 训练配置 + M4 特征目录 + 文档同步）。

## M3 配置与可复现（5 分）— 赵帝臣

| 验收点 | 证据（文件 / 命令） | 状态与预期输出 |
| --- | --- | --- |
| 口径数字只进配置（2 分） | `backend/packages/training/model_config.py`（matcher 超参注册表，`CAREEROS_MODEL_CONFIG` 可覆盖）+ `backend/configs/training.json` + `backend/packages/training/train_config.py`（种子 / 每职业画像数 / 切分比例 / K 候选与效率阈值 / 蒸馏与决策树超参；`CAREEROS_TRAIN_CONFIG` 可覆盖，未知键抛 `ValueError`）；`backend/tests/test_train_config.py` 12 条 | ✅ 本次收尾补齐：训练参数全部来自 `backend/configs/training.json`；`test_train_config.py` → `12 passed`；重训报告与入库版本逐字节一致（CRLF 除外），`config_fingerprint` 仍为 `551e0b92…`，`model.pkl` sha256 未变 |
| 加载校验（1 分） | `backend/packages/core/settings.py`（pydantic-settings：`extra="forbid"` + 自写前缀扫描 + `difflib` 提示最接近写法）；`backend/tests/test_settings.py` 8 条；另 `model_config.load` 未知键抛 `ValueError` | ✅ 已合入 main（代旭，PR #31）：`test_settings.py` → `8 passed`；实测 `CAREEROS_DATA_DRI` → `ValueError: 未知配置项 CAREEROS_DATA_DRI，是不是想写 CAREEROS_DATA_DIR` |
| 固定种子两次逐位一致 + 配置指纹进产物（2 分） | `backend/tests/test_e2e_synthetic.py::test_train_report_is_deterministic`；`backend/models/bundle_meta.json.config_fingerprint` | ✅ 报告 JSON/MD 连续重跑逐字节一致；配置指纹随模型包保存 |

## M4 数据准备与数据集契约（8 分）— 高帅龙 / 赵帝臣（特征目录）

| 验收点 | 证据（文件 / 命令） | 状态与预期输出 |
| --- | --- | --- |
| 来源 / 许可 + 原始不入库 + 原始文件 sha256（1 分） | `backend/data/manifest.json`（`sources`：O*NET 31.0、CC BY 4.0、下载 URL；`raw_files`：3 个原始 CSV 的 sha256 + 行数）；`.gitignore` 排除 raw | ✅ 已在 main（PR #37）：来源许可、raw 不入库、原始文件 sha256 齐全 |
| 清洗规则逐条 + 影响行数（2 分） | `manifest.json.cleaning_rules`（8 条显式）、`cleaning_impact`（逐级影响行数）、`processing_log` | ✅ 已在 main（PR #37）：规则显式；影响行数（职业 1016→28，关联 63700 评分行→492 行）随 manifest 保存 |
| 按设计口径切分 + 预处理只在训练集拟合（2 分） | `backend/packages/training/distill.py::stratified_split`（0.7/0.15/0.15，按标签分层，种子固定）；Pipeline 内 StandardScaler 仅拟合训练集 | ✅ 代码已实现；口径文字 `docs/design.md` 已随 PR #37 合入 main |
| 特征清单一处、代码只从这里取（2 分） | `backend/configs/feature_catalog.yaml`（唯一列清单）+ `backend/packages/core/feature_catalog.py`（唯一解析器，PyYAML 可选）+ `backend/packages/training/feature_source.py`（表头核对后 `usecols` 读取）；matcher / distill 三表全部经它读取；校验脚本 `backend/scripts/check_feature_catalog.py` 共用同一解析器；`backend/tests/test_feature_catalog.py` 9 条 | ✅ 本次收尾补齐：`python scripts/check_feature_catalog.py` → 三行 `[OK]`（6/6/4）+ 校验通过；`test_feature_catalog.py` → `9 passed`；数据表多列 / 少列会被 `read_table` 当场拒绝 |
| manifest 完整度（1 分） | `manifest.json`：`record_counts`（28/35/492）、`files` 逐表列清单与 sha256 | ✅ 行数 / 列 / 内容指纹；标签分布不属 manifest（归 §M5），配置指纹见 §M3，不在本项重复计分 |

## M5 训练、基线与评估（9 分）— 吕宛泽

| 验收点 | 证据（文件 / 命令） | 实测输出 |
| --- | --- | --- |
| 基线 + ML 模型同口径对比 | `backend/packages/training/distill.py`（随机/热度基线与两个学习模型共用同一测试集、同一指标函数）；`backend/reports/train_report.md` §3 四行表 | 蒸馏模型 Top-1 0.6621 / Hit@5 0.9696 / MRR 0.7938 / NDCG@5 0.9636；决策树（第二学习模型）0.516 / 0.6104 / 0.5743 / 0.6299；随机基线 Hit@5 0.1979；热度基线 Hit@5 0.4505 |
| Pipeline 训练可复现 | `distill.build_pipeline`（StandardScaler → LogisticRegression，`random_state=seed`）、`DEFAULT_SEED=42` | 重跑报告与元数据 sha256 一致（测试 `test_train_report_is_deterministic`） |
| ≥3 个评估指标 | `train_report.md` §3 四列指标 | top1_agreement / hit_at_5 / mrr / ndcg_at_5 |
| 决策/阈值规则由验证集决定 | `distill.select_k`；`bundle_meta.json.decision_rule` | 验证集 Hit@3=0.9303 / Hit@5=0.9757 / Hit@8=0.9919 → 规则选中 **K=5**，`selected_on="validation"` 随包保存 |
| 报告代码生成、删掉重跑不变 | `python backend/scripts/train_distill.py` → `backend/reports/train_report.{json,md}`；报告头部自述"不要手改" | 连续重跑 JSON/MD 两份报告逐字节一致（sha256 核对）；蜂群图 PNG 为渲染产物、不承诺逐字节（报告 §5 已如实标注） |

## M6 模型解释（6 分）— 吕宛泽

| 验收点 | 证据 | 实测输出 |
| --- | --- | --- |
| 全局解释 | `backend/reports/figures/shap_beeswarm.png`（190KB，蜂群图）；`train_report.md` §7 top 特征表 + 与置换重要性对照 | 前 10 特征重合 7/10，报告内并列表 |
| 单条解释 | `python backend/scripts/predict.py --input backend/models/samples.csv --explain` | 每条含 base_value、logit、**全部 35 项**技能贡献（非 top-N，按 \|贡献\| 降序、带中英文名），单位 "logit（预测类的对数几率）"；背景=全量训练集（人群平均），随包导出 `background_mean_scaled` |
| 解释加和测试 | `backend/tests/test_training_pipeline.py::test_shap_additivity_holds`；`test_shap_matches_library` | 残差 `< 1e-6`；与 `shap.LinearExplainer` 全量背景对照 atol=1e-8 |
| 局限说明 | `docs/distill_model_card.md` §四/§五 | 线性模型边界、logit 单位、背景=训练集（非子采样）、解释不构成因果 |

## M7 模型包与校验（7 分）— 吕宛泽

| 验收点 | 证据 | 实测输出 |
| --- | --- | --- |
| 元数据齐全 | `backend/models/bundle_meta.json` | 8 类：模型版本 / 特征列表 / 决策规则(K=5) / 贡献单位 / 数据指纹(manifest sha256 对账) / 配置指纹 / 训练指标 / 依赖版本 |
| CLI 推理 | `python backend/scripts/predict.py --input backend/models/samples.csv` | 输出预测职业、概率、K 条推荐；`--explain` 附解释；`--output` 可落盘 |
| 输入校验 | 同上 CLI，坏输入实测 | 缺列/未知列 → 退出码 2 且点名列；非整数/超出 0–4 → 退出码 2 列出前 10 条；bundle 损坏 → 退出码 3 |
| 加载核对 | `bundle.load_bundle`；`test_bundle_roundtrip_and_guards`；e2e 篡改 meta | 特征列表长度/内容严格一致；sklearn 主版本不符拒载、次版本不一致告警 |

## M8 测试与质量门（6 分）— 薛宏博（测试与验收）/ 吕宛泽（质量门）

| 验收点 | 证据 | 实测输出 |
| --- | --- | --- |
| 功能测试清单与六层验收用例（薛宏博） | `docs/测试用例清单.md`（按需求文档整理的功能测试清单：TC 编号 / 前置条件 / 步骤 / 预期 / 实际 / 结论）；`backend/tests/acceptance/`：数据结构与字段校验 `test_contract.py`、算法输入输出 `test_algorithm.py`、职业推荐与技能差距 `test_recommendation.py`、FastAPI 接口 `test_api.py`、端到端 `test_e2e.py`、数据版本与映射 `test_data_version.py` / `test_name_mapping.py` | `cd backend && PYTHONPATH=. .venv/Scripts/python.exe -m pytest tests/acceptance -q` → **92 passed / 0 skipped**（真实后端模式，2026-12-02 复核）；分文件：契约 23 / 算法 10 / 推荐 5 / 接口 16 / e2e 4（含 M8 小表 2 条）/ 数据版本与映射 34；异常输入、空数据、边界断言含在契约 422 与接口用例中 |
| 测试执行与实验报告（薛宏博） | `docs/测试执行结果.md`、`docs/第5章_测试与评估.md`（项目报告第 5 章）、`docs/BUG清单与修复状态.md` | 双模式执行记录、实验过程与技术路线、BUG 复现与复测闭环；`AGENTS.md` §3 与第 5 章 / 测试用例清单 / 测试执行结果已统一到本轮基线 370 collected（本机 368 passed + 2 skipped / 87%，2281 stmts） |
| 一条命令跑 lint + format + 测试 | `python scripts/ci.py`（`scripts/ci.py` 步骤 1 同时跑 `ruff check` 与 `ruff format --check`） | 六项全 PASS："质量门全绿"；pytest **370 collected：本机 368 passed + 2 skipped**（2 条 mlflow 依赖跳过），coverage **87%**（2281 stmts）；收尾分支 `feat/final-completion`（基于 main `8da4990`），2026-12-02 实测 |
| 纯函数单测含解释加和 | `backend/tests/test_training_pipeline.py`（6 条） | `6 passed` |
| 合成数据 e2e | `backend/tests/test_e2e_synthetic.py`（2 条，subprocess 跑 prepare→train→predict 全链路） | `2 passed`；两条测试均在 tmp 目录现造 3 技能/3 职业小数据，不读真实 CSV |
| 验证质量门可触发失败 | 破坏实验（见下） | 先见红、复原后转绿、哈希逐字节一致 |

### 破坏实验记录（2026-12-01 实测）

- **尝试 1（无效，如实记录）**：把 `explain.py` 的 `z - mean_z` 改为 `z - 0.5 * mean_z`，单测 **6 passed 全绿**。
  根因：SHAP 背景即训练集自身，标准化后均值恒约 0，改动被完全掩蔽——推理出来的"会红"不算数（详见 `docs/ai-log.md` 实例 5）。
- **尝试 2（有效）**：把 `phi = einsum(...)` 改为 `phi = 0.5 * einsum(...)` →
  `test_shap_additivity_holds` 与 `test_shap_matches_library` 两条 **FAILED**（`2 failed, 4 passed`）。
- **复原核对**：改回后 `sha256 099284fc5ed7f8a77b058c1d8e2fd2839c55bd31d89cfbe891aaaeff43e447f7` 与破坏前逐字节一致，复跑 6 passed。
- **另有真实红**：改 `scripts/ci.py` 后未重新格式化，完整质量门汇总出现 `FAIL ruff-lint / FAIL ruff-format`
  并整体非零退出（修复后转绿）——证明格式步骤不是摆设。

## M9 协作与留痕（4 分）— 吕宛泽

| 验收点 | 证据 | 说明 |
| --- | --- | --- |
| AGENTS.md 与质量门一致 | `AGENTS.md` §3 命令表与 `scripts/ci.py` 逐字一致 | ✅ 已同步本轮基线：370 collected（本机 368 passed + 2 skipped / 87%，2281 stmts），见 §M8 |
| ai-log 提示词留痕 | `docs/ai-log.md` §一（8 段） | 每段含目标 / 边界（只做什么、不做什么）/ 完成标准 / 我的核对 |
| AI 出错实例 | `docs/ai-log.md` §二（6 个） | shap 背景下采样、ADR 假实现、GBK 崩溃、Grep 假命中、无效破坏实验、领域阈值 3 vs 2 误用 |

## 扩展项（A 档申报：X1 / X8 / X12 / X22，共 25 分）

> 申报口径：四项都满足"有测试且进质量门 + 本表有证据 + 当场可演示"。
> 其余 X 项本轮不申报（未做或证据不足），不占分。

| 项 | 分值 | 证据（文件 / 命令） | 实测输出与演示 |
| --- | --- | --- | --- |
| X1 多模型同口径对比 | 5 | `backend/reports/train_report.md` §3 四行对照表；`backend/packages/training/distill.py`（两个学习模型 + 两个基线共用同一切分、同一测试集、同一指标函数）；质量门内测试 `test_training_pipeline.py`（6 条）与 `test_e2e_synthetic.py`（断言对比行出现在报告里） | 同一测试集 657 条：蒸馏 Pipeline Top-1 0.6621 / Hit@5 0.9696 / MRR 0.7938 / NDCG@5 0.9636；决策树（`max_depth=12`，非线性对照）0.516 / 0.6104 / 0.5743 / 0.6299；热度基线 Hit@5 0.4505；随机基线 Hit@5 0.1979。结论如实记录：线性蒸馏优于决策树，任务对线性模型友好。演示：`python backend/scripts/train_distill.py` 后看 §3 |
| X8 推理服务 | 5 | `backend/packages/service/`（FastAPI：`/health` + `/api/v1/recommendations` 单条推荐）；TestClient 测试 `backend/tests/test_health.py`、`backend/tests/test_api_contract.py`、`backend/tests/acceptance/`（真实后端模式 92 条）、`backend/tests/test_artifact_freshness.py`（/openapi.json 冒烟） | `python -m pytest backend/tests/test_health.py backend/tests/test_api_contract.py -q` 全过（17 passed）；`python scripts/ci.py` 包含上述全部（370 collected：本机 368 passed + 2 skipped）。演示：`cd backend && .venv/Scripts/uvicorn packages.service.main:app` 后访问 `/docs`、POST 一条画像 |
| X12 漂移检测 | 10 | 参考分布来自训练数据：`backend/scripts/build_profile_baseline.py` → `backend/models/baseline_profile_dist.json`（4200 条训练画像、manifest 0.5.0、三表 sha256 指纹）；`backend/scripts/monitor.py --baseline training` 读取时重算指纹，不符即拒绝；阈值进配置 `backend/configs/monitor.json`（psi_stable / psi_warn / baseline 模式）；注入必报/对照不报：`backend/scripts/drill.py`（A 无漂移 / B 轻度 / C 显著，一正两反）；测试 `backend/tests/test_monitor.py`（8 函数）+ `backend/tests/test_monitor_training_baseline.py`（8 函数，质量门内） | 训练基线实测原文：`基线来源：训练画像 4200 条（manifest 0.5.0，指纹已核对） / 当前 <记录数> 条` → 三项均判"显著漂移"（真实联调记录与合成训练分布确有差异，如实报；当前记录数随接口调用增长，以现场运行值为准）。对照不报：`python backend/scripts/monitor.py`（records 模式）→ 自评等级 PSI 0.0033 稳定；`python backend/scripts/drill.py` → 3 条断言 PASS。拒绝篡改：改动 data/processed 任一表后 `--baseline training` 退出码 1 并点名文件（测试锁定）。确定性：基线 JSON 连续生成 sha256 一致 |
| X22 架构与接口文档 | 5 | 组件/契约：`docs/data_contract.md`（谁写谁读哪些字段）、`docs/architecture_development_path.png`（数据流与模块图）；ADR：`docs/decisions.md` ADR-001…014 共 **14 条** + `docs/adr/ADR-011/012`（任务书格式，PR #37）；接口快照：`scripts/snapshot_openapi.py` 把 `/openapi.json` 渲染为 `docs/interfaces.md`，`backend/tests/test_artifact_freshness.py::test_openapi_snapshot_not_stale` 断言快照必须等于当前 app 渲染结果（质量门内） | 演示：改动任一接口 → 该测试立即红 → 重跑 `python scripts/snapshot_openapi.py` 转绿（快照与代码强同步，不会出现"文档写着旧接口"） |

## 扩展项（B 档申报：X2 / X4 / X16 / X18，共 30 分）

> 申报口径：同 A 档——有测试且进质量门 + 本表有证据 + 当场可演示。
> X4 / X2 按任务书「5+5 两档全做」申报满分 10；X16 / X18 各 5。
> 新增报告产物均可一键重生成（固定种子），JSON/MD 两次重跑逐字节一致（已实测）。

| 项 | 分值 | 证据（文件 / 命令） | 实测输出与演示 |
| --- | --- | --- | --- |
| X4 解释做深 | 10 | ①全部贡献：`backend/scripts/predict.py --explain` 对每条预测返回 base_value + **全部 35 项**技能贡献（非 top-N，后端按 \|贡献\| 降序排好，带中英文名）；e2e 断言见 `test_e2e_synthetic.py`（贡献条数==特征数、降序）。②基准值=人群平均并进包：`train_distill.py` 背景=**全量训练集 2926 条**，`bundle_meta.json.background_mean_scaled` 同源导出。③三件审计（+5 档）：`backend/packages/training/explain_audit.py`——稳定性（换 3 个背景子集 seeds 7/27/47，各 800/2926 条）、领域合理性（预测职业要求技能 required_level≥2 vs 正贡献 top-10）、切片差异（按技能数分箱的 mean\|SHAP\| top-10 Jaccard）；测试 `backend/tests/test_explain_audit.py`（7 条，质量门内） | 报告 `backend/reports/deep_eval.md` §5：换背景最大贡献漂移 **0.149456 logit**；领域对齐率 **0.51**（200 条验证样本）；切片重合度见 §5.3。演示：`python backend/scripts/predict.py --input backend/models/samples.csv --explain`（实测 sample-1：base 2.4751 / logit 11.8969，首项"编程 5.0256"，共 35 项）；`python backend/scripts/evaluate_deep.py` 后看 deep_eval.md §5 |
| X2 深入评估 | 10 | ①bootstrap 置信区间：`deep_eval.bootstrap_interval`（1000 次重抽测试样本，固定种子）。②切片评估与守门：难度三分位（教师最高分切 3×219 条）+ 技能数分箱 + 职业 28 分组；`slice_gap_guard` 任一切片（≥30 条）Hit@5 差距 >0.30 抛 `SliceGapError`、脚本非零退出（**自动检查**，+5 档要求）。③校准：多分类 Brier + top-1 ECE（10 箱）+ 校准曲线表。④错误分析：混淆对归类（教师第一 vs 模型第一，含样例 user_id）。入口 `backend/scripts/evaluate_deep.py` → `backend/reports/deep_eval.{json,md}`；测试 `backend/tests/test_deep_eval.py`（10 条）+ e2e `test_e2e_synthetic.py::test_e2e_deep_eval_report`（tmp 数据跑通 + 两次逐字节一致），均质量门内 | Hit@5 **0.9696**，bootstrap 95% CI **[0.9559, 0.9817]**；切片守门 4 片全过（难度三片差距 ≤0.0076、技能数 10+ 片 0.0001）；Brier **0.461454**、ECE **0.079808**；错误率 **0.3379**，最高混淆对（Web/Digital Interface 类相邻职业）6 条。守门触发演示（临时阈值 0.0001，原文）：`SliceGapError: hit_at_5 切片差距超限（阈值 0.0001）：中匹配（n=219）差距 +0.0016; ...`。演示：`python backend/scripts/evaluate_deep.py` |
| X16 守门测试 | 5 | `backend/tests/architecture/test_guardrails.py`（5 条，质量门内）：①质量门 8 条关键命令逐字存在（AST 解析 ci.py，删改即红）；②六道 results 步骤不缺（道数不减）；③ruff 规则组 E4/E7/E9/F/I 不被放宽（tomllib 读 pyproject）；④per-file-ignores / mypy overrides ⊆ ADR-014 登记快照 + decisions.md 含 ADR-014（新增未登记豁免即红）；⑤契约类 11 个 + 关键字段快照不被删。"不许改 sys.path" 由既有 `test_production_no_syspath_or_chdir` 守护。**四条破坏实验**（全部"改→红→复原→绿"，脚本断言复原后 sha256 一致） | 实验原文：E1 删 ci.py 的 ruff-format 行 → `2 failed`（命令清单+道数双红），复原 `2 passed`；E2 pyproject 加未登记 per-file-ignore → `1 failed`；E3 schemas.py 删字段 evidence_level → `1 failed`；E4 name_text.py 加 `sys.path.insert` → `1 failed`（既有架构测试）。演示：`python -m pytest backend/tests/architecture -q` → **9 passed**；当场任选一条改掉即红 |
| X18 CI 与提交前检查 | 5 | ①CI 与本地同一条质量门：`.github/workflows/ci.yml` 调用 `scripts/ci.py`（已有，未变）。②`.pre-commit-config.yaml`（local hooks 三条：`ruff check backend scripts/ci.py`、`ruff format --check backend scripts/ci.py`、`mypy backend/packages`，与质量门步骤 1–2 逐字一致）；pre-commit **4.7.0** 已装入 `backend/.venv` 并执行 `pre-commit install`（钩子生效于每次 git commit）。③CI 变绿链接（PR #32 head `960167a`，quality-gate success）：https://github.com/lvwanze/CareerOS/actions/runs/46645084832 | `backend/.venv/Scripts/pre-commit run --all-files` → 三钩子 **Passed**（原文）；拦截演示：放入含未用导入的探针文件 → `Found 1 error` 钩子 Failed，删除后全过。演示：`backend/.venv/Scripts/pre-commit run --all-files` |

## 附录：成员补充交付证据（不单独计分，供答辩索引）

> 说明：本节按交付线（数据 / 算法 / 后端 / 前端 / 测试）整理补充证据，
> 与任务书 M1–M9 的计分证据互为补充；本附录不使用任务书模块编号，避免与正文混淆。

### 附录 A：数据冻结与校验（高帅龙）

| 验收点 | 证据（文件路径） | 验证命令 | 预期输出（实测） |
| --- | --- | --- | --- |
| 三张冻结表 + manifest | `backend/data/processed/occupations.csv`（28 行）、`skills.csv`（35 行）、`occupation_skills.csv`（492 行）；`backend/data/manifest.json`（`version=0.5.0`、`status=frozen`，逐表 sha256） | `python -c "import json; m=json.load(open('backend/data/manifest.json',encoding='utf-8')); print(m['version'],m['status'],list(m['files']))"` | `0.5.0 frozen ['occupations.csv', 'skills.csv', 'occupation_skills.csv']` |
| 列名与特征目录一致 | `backend/configs/feature_catalog.yaml`；校验脚本 `backend/scripts/check_feature_catalog.py` | `cd backend && PYTHONPATH=. .venv/Scripts/python.exe scripts/check_feature_catalog.py` | 三行 `[OK] xxx.csv: 目录列 N 个，与表头一一对应`（6/6/4）+ `特征目录校验通过：三张成品表列名与 configs/feature_catalog.yaml 完全一致。` |
| 冻结表指纹不被篡改 | manifest 三表 sha256；架构测试 `backend/tests/architecture/test_architecture.py::test_data_fingerprint_intact` | `cd backend && PYTHONPATH=. .venv/Scripts/python.exe -m pytest tests/architecture -q` | `9 passed`，含 `test_data_fingerprint_intact`（按 git blob LF 规范字节比对，避免 Windows CRLF 假失败） |
| 数据来源与调研 | `docs/源数据调研报告.md`、`docs/招聘数据源调研报告.md`、`docs/data_card.md`、`docs/M1_字段确认清单.md` | 文档核对（无执行命令） | 记录 O*NET / 招聘数据源选择理由、字段口径与清洗规则；data_card 与 manifest 口径一致 |

### 附录 B：匹配算法回归（赵帝臣）

| 验收点 | 证据（文件路径） | 验证命令 | 预期输出（实测） |
| --- | --- | --- | --- |
| matcher-v1 单点版本号 | `backend/packages/training/matcher.py` → `MODEL_VERSION = "matcher-v1"`；唯一来源经接口 `data.model_version` 透出 | `cd backend && PYTHONPATH=. .venv/Scripts/python.exe -m pytest tests/acceptance/test_algorithm.py -q` | `10 passed`；版本号三处（算法/接口/回归基线）一致 |
| 两组基准画像回归 | `backend/tests/profiles/d4_cases.json`（含 `expected` 与 `tolerance=0.01`）；口径说明 `docs/algorithm_acceptance_brief.md` | 同上 `test_algorithm.py` | 画像 A（12 技能）Top-5 分数 0.751/0.714/0.705/0.647/0.631；画像 B（5 技能）0.383/0.334/0.312/0.307/0.297，容差 0.01 内 |
| 输入严格校验 | `backend/packages/core/schemas.py`（`self_level` StrictInt、`evidence_level` 7 值 Literal）；契约测试 `tests/acceptance/test_contract.py` | `cd backend && PYTHONPATH=. .venv/Scripts/python.exe -m pytest tests/acceptance/test_contract.py -q` | `23 passed`；`"3"` / `3.0` / `true` 的 self_level 均 422，非法证据等级 422 |
| 算法主链路 | `backend/packages/training/matcher.py`：按公共数据契约取算法输入 → 技能需求向量化 → 加权评分排序（matcher-v1 规则）→ Top-5 推荐 → 技能差距（当前 vs 要求等级）→ 输出匹配依据 / 已有技能 / 待提升技能 | `cd backend && PYTHONPATH=. .venv/Scripts/python.exe -m pytest tests/acceptance/test_algorithm.py tests/acceptance/test_recommendation.py -q` | `10 + 5 passed`；输出字段与 `docs/data_contract.md` 一致（2026-12-02 复核） |
| 算法超参 | `matcher.py` → `TOP_K_DEFAULT=5`、`DIVERSITY_THETA=0.90`、`LEVEL_MIN=0`、`LEVEL_MAX=4` | 读源码核对 | 与 `docs/data_contract.md` 一致；Jaccard 超过 0.90 的相似职业只保留高分者 |

### 附录 C：后端服务（代旭）

| 验收点 | 证据（文件路径） | 验证命令 | 预期输出（实测） |
| --- | --- | --- | --- |
| FastAPI 服务与路由 | `backend/packages/service/routers/`：`health.py`（`/health`、`/ready`）、`recommend.py`（`/skills`、`/recommendations`）、`occupations.py`、`career_tree.py`、`learning_advice.py`（`/learning-advice`、`/progress-review`） | `cd backend && PYTHONPATH=. .venv/Scripts/python.exe -m pytest tests/test_health.py tests/test_api_contract.py -q` | `17 passed`；健康检查、契约字段与统一响应信封全过 |
| 推荐 API 主链路 | `backend/packages/service/routers/recommend.py`（画像校验 → 调 matcher-v1 → 推荐结果与技能差距整理 → 按规则生成基础发展路径）、`career_tree.py`（发展树） | `cd backend && PYTHONPATH=. .venv/Scripts/python.exe -m pytest tests/test_recommend.py tests/test_health.py tests/test_api_contract.py -q` | 全过（含在质量门 370 collected 内）；响应含 code / message / data / request_id |
| 统一响应与 request_id | `backend/packages/core/request_context.py`、`backend/packages/service/logging_conf.py`；测试 `tests/test_request_id_trace.py`、`tests/test_response_envelope.py` | `cd backend && PYTHONPATH=. .venv/Scripts/python.exe -m pytest tests/test_request_id_trace.py tests/test_response_envelope.py -q` | 全过；响应含 `code/message/data/request_id`，错误信封一致 |
| 接口快照防漂移 | `docs/interfaces.md`（由 `/openapi.json` 渲染）；`scripts/snapshot_openapi.py`；`tests/test_artifact_freshness.py::test_openapi_snapshot_not_stale` | 改任一接口后跑该测试 → 红；`python scripts/snapshot_openapi.py` → 绿 | 快照与当前 app 渲染结果逐字一致，文档不会停留旧接口 |
| 接口规格 | `docs/api_spec.md`、`docs/data_contract.md` | 文档核对（无执行命令） | 与 `schemas.py` 实测一致；历史差异与处置见 `docs/契约一致性三方核对报告.md`（历史快照） |
| 招聘数据采集与统计（代旭） | `docs/招聘数据源调研报告.md`（负责人：代旭；拉勾 + recruit-hub 双源合并，已清洗落表 35,043 条、7 个维度，明细数据不入 Git 的合规说明） | 文档核对 | 规模为讲师红线（≥2 万条）的 1.75 倍；字段口径与 `docs/data_contract.md` §5 / §6 对应 |
| 配置系统与数据入口收敛（代旭） | `backend/packages/core/settings.py`（pydantic-settings；`CAREEROS_` 前缀、`extra="forbid"` + 前缀扫描、`.env` 自动加载）+ `backend/tests/test_settings.py` 8 条；`knowledge.py` / `matcher.py` / `health.py` / `occupations.py` 的数据目录推算改为读 `get_settings()`，架构测试放行项从 5 条降到 1 条 | `cd backend && PYTHONPATH=. .venv/Scripts/python.exe -m pytest tests/test_settings.py tests/architecture -q` | `17 passed`；`test_data_dir_not_scattered` 只放行 `core/settings.py` |
| 预测记录落盘与回读（代旭） | `backend/packages/service/prediction_log.py`（写 `record_prediction` / 读 `read_records` / `aggregate_by_occupation`）；CLI `backend/scripts/read_predictions.py`；测试 `tests/test_prediction_log.py` 12 条 | `... -m pytest tests/test_prediction_log.py -q`；`python backend/scripts/read_predictions.py --top 5` | `12 passed`；CLI 按职业聚合推荐条数与占比，读服务实际写的 `predictions.jsonl` |
| 依赖锁定与可安装包（代旭） | `requirements.lock`（153 行，uv 按 3.11 解析）+ `.python-version` + `pyproject.toml` 的 `[build-system]` / `[project]` / `[tool.setuptools]`；生成命令写在 lock 头部与 README「从零复现」 | 空 venv `python -m pip install -r requirements.lock -r backend/requirements-dev.txt`；`pip install -e .` 后 `python -c "import packages.service.main"` | 一条命令装齐、可 import；改依赖后重新生成 lock 的命令在 README |

### 附录 D：前端（吕宛泽）

| 验收点 | 证据（文件路径） | 验证命令 | 预期输出 |
| --- | --- | --- | --- |
| Flutter 页面与数据模型 | `frontend/lib/`：`main.dart`、`questionnaire_page.dart`（画像录入）、`recommendation_page.dart`（推荐结果）、`skill_tree_page.dart`、`career_profile.dart`、`career_navigation.dart`；`frontend/lib/models/`（occupation / skill / recommendation / learning_advice / progress_review 等）、`frontend/lib/services/api_service.dart`（后端调用） | `cd frontend && flutter run -d chrome --web-port=8090`（Flutter 3.29.3 已装；2026-12-02 实测启动成功、Debug service 连接正常） | 三页可启动；后端 127.0.0.1:8000 同时运行时接口连通（同日样例画像经 API 返回 Top-5）；`flutter test` → **All tests passed!**（4 条 widget 用例：启动后加载知识库 + 推荐页空结果 / 接口错误 / 超时三态，2026-12-07 本地实跑；CI job `flutter` 同日通过） |
| 前端与后端契约对齐 | `frontend/lib/models/evidence_level.dart`（证据等级枚举）、`frontend/lib/services/profile_storage.dart`（画像本地存储）；后端 `docs/data_contract.md` | `cd frontend && flutter test`（2026-12-02 实测通过） | 枚举与后端 7 值 `evidence_level` 一致；发展树节点状态两态（已完成/未完成）与契约 3 档的映射见三方核对报告 |
| 部署配置 | `frontend/pubspec.yaml`、`pubspec.lock`、`analysis_options.yaml`、`android/`、`ios/`、`web/`、`linux/`、`macos/`、`windows/` | `flutter build` / 各平台构建（未实测） | 多平台工程完整；联调环境另见答辩手册设备段 |

### 附录 E：测试与验收（薛宏博）

| 工作项 | 证据（文件路径） | 验证命令 | 预期输出（实测） |
| --- | --- | --- | --- |
| 按需求文档整理功能测试清单 | `docs/测试用例清单.md`（附录 C：TC 编号 / 前置条件 / 步骤 / 预期 / 实际 / 结论；与第 5 章表 5-1 覆盖矩阵对应） | 文档核对 | 六层用例合计 92 条，与 pytest 收集数一致；双模式口径（自检 59 passed / 33 skipped；真实后端 92 passed）写明 |
| 数据结构与字段校验测试 | `backend/tests/acceptance/test_contract.py` | `cd backend && PYTHONPATH=. .venv/Scripts/python.exe -m pytest tests/acceptance/test_contract.py -q` | `23 passed`；`self_level` 传 `"3"` / `3.0` / `true` 均 422，非法 `evidence_level` 422 |
| 算法输入输出测试 | `backend/tests/acceptance/test_algorithm.py`、`backend/tests/profiles/d4_cases.json` | 同上命令换文件 | `10 passed`；画像 A / B Top-5 回归，容差 0.01 内；版本号三处一致 |
| 职业推荐与技能差距测试 | `backend/tests/acceptance/test_recommendation.py` | 同上 | `5 passed`；推荐条数上限、技能差距字段（gap / status / 等级）断言全过 |
| FastAPI 接口测试 | `backend/tests/acceptance/test_api.py`；`backend/tests/test_health.py`、`backend/tests/test_api_contract.py` | `... -m pytest tests/acceptance/test_api.py -q`；另两个文件同法 | `16 passed`；健康检查、统一响应信封与契约字段全过（另两个文件合计 17 passed） |
| 异常输入、空数据与边界检查 | `backend/tests/acceptance/test_contract.py`（越界 / 类型 / 枚举 422）与 `test_api.py`（未知路由、空画像等边界） | 随上两条执行 | 见各条实测；异常一律显式报错，不静默返回 200 |
| 端到端联调 | `backend/tests/acceptance/test_e2e.py`（推荐 → 发展树 → 学习建议链路）；前端联调见附录 D | `... -m pytest tests/acceptance/test_e2e.py -q` | `2 passed`；同日与 Flutter 联调实测（后端 127.0.0.1:8000 + web 8090 接口连通、样例画像返回 Top-5；完整页面点击未做自动化） |
| 实验过程、技术路线、测试结果与项目报告整理 | `docs/测试执行结果.md`、`docs/第5章_测试与评估.md`、`docs/BUG清单与修复状态.md` | 文档核对 | 各阶段执行记录与缺陷复测闭环；最新基准 370 collected（本机 368 passed + 2 skipped，2 条为未装 mlflow）/ 覆盖率 87%，2281 stmts，收尾分支 `feat/final-completion`（基于 main `8da4990`），2026-12-02；`AGENTS.md` 与第 5 章 / 测试执行结果 / 测试用例清单已同步 |

## 复用与边界声明

- **复用**：数据冻结包 v0.5.0（28/35/492，sha256 未动）、matcher-v1（教师 + 线上 API）、既有质量门框架。
- **新交付**：`distill.py` / `explain.py` / `bundle.py` / `scripts/train_distill.py` / `scripts/predict.py`（`scripts/train.py` 为 M2 收尾的 pointwise 另一实现）、
  9 条新测试（训练 6 + e2e 2 + 幂等并入）、`backend/models/` 模型包、`backend/reports/` 训练报告与蜂群图、
  `docs/distill_model_card.md`、`docs/ai-log.md`、本表；X12 新增 `scripts/build_profile_baseline.py`、
  `backend/models/baseline_profile_dist.json`、`backend/configs/monitor.json`、`backend/tests/test_monitor_training_baseline.py`（8 函数），
  并扩展 `scripts/monitor.py`（训练基线模式 + 阈值配置，默认行为不变）。
- **B 档新交付**：`backend/packages/training/deep_eval.py`（X2 四项 + 切片守门）、
  `explain_audit.py`（X4 稳定性/领域/切片三审计）、`backend/scripts/evaluate_deep.py`、
  `backend/reports/deep_eval.{json,md}`、测试 23 条（`test_deep_eval.py` 10 + `test_explain_audit.py` 7 +
  `test_e2e_synthetic.py` +1 + `architecture/test_guardrails.py` 5）、`.pre-commit-config.yaml`；
  `predict.py` 改为返回全部贡献、`train_distill.py` 背景改为全训练集——
  训练路径与模型包字节未变（`model.pkl` / `bundle_meta.json` 改前后 git 无 diff，仅报告与 CLI 解释内容变化）。
- **边界**：蒸馏模型为**离线资产**（CLI 推理入口），线上推荐仍由 matcher-v1 规则 API 服务，两者明确分开。
- **两条训练脚本并存（合并后口径）**：`scripts/train.py` 为 main 侧 M2 收尾的 pointwise 实现
  （产物 `reports/train_metrics.*`，见 model_card 6.6）；本表 M5 证据对应的蒸馏链路入口是
  `scripts/train_distill.py`（产物 `backend/reports/` 与 `backend/models/`）。答辩讲 M5 以蒸馏链路为准，两者不混用。
- **检查豁免**：全仓 noqa / skip / per-file-ignores / mypy overrides 已集中登记于
  `docs/decisions.md` **ADR-014**（逐条给理由与归属，新增豁免须先登记再进代码）；
  无 xfail、无掩盖失败的业务断言跳过。
- **需随提交说明的仓库级变更**：`ruff format` 对 backend/ 与 scripts/ 一次性全量格式化（54 个文件，纯格式、
  逻辑未动；合并后当前测试基线见 `AGENTS.md` §3）；`backend/requirements.txt` 新增
  scikit-learn / shap / matplotlib（带版本区间与基线注释）。

## 收尾加分项（2026-12-02 批次，逐人清单）

> 说明：任务书 M5–M9（32 分）与扩展项（A 档 25 + B 档 30，申报 55、封顶 40）证据已在本表前文做实，不在本清单内。
> 以下为 M1–M4 收尾点；均已完成，对应节已改为 ✅ 并附实测输出。
>
> 2026-12-02 收尾批次最终状态：高帅龙 1–3 已随 PR #37 合入 main；赵帝臣 1–3 全部完成
> （1 = `model_config.py` + `configs/training.json` + `train_config.py`，2 = README 命令与预期输出已随 PR #31 合入，
> 3 = `feature_catalog` 成为 matcher / distill 唯一列来源）；代旭 1–3 已随 PR #31 合入 main；薛宏博 1–3 已完成。
> 仓库 tag 已就位：`step-*` 指向 main 上的真实集成提交，`final` 指向收尾功能提交 `f0cb602`，共 11 个（映射见 §M2 表后注）。

### 高帅龙

1. `docs/design.md`：五问（为什么 / 做什么 / 怎么做 / 做到什么程度含 ≥3 条「不做什么」/ 怎么验证）+ 四个口径（样本=合成画像；标签=matcher 教师分；时点与切分=无时间维度、按标签分层 70/15/15 并写理由；决策=验证集定 K=5）+ 主指标 Hit@5 与基线值（随机 0.1979 / 热度 0.4505）。→ §M1
2. `docs/adr/` 放 ≥2 条 ADR（可迁 `docs/decisions.md` 的 ADR-011 / 012，三五行即可）。→ §M1
3. `backend/data/manifest.json` 补「每条清洗规则影响多少行」和原始 O*NET 文件的 sha256。→ §M4

### 赵帝臣

1. `TOP_K=5`、`DIVERSITY_THETA=0.90`、随机种子、切分比例、蒸馏超参收进 `backend/configs/`（`model_config.py` + `training.json`），加载校验未知键报错，配置指纹沿用现有机制。→ §M3 ✅ 已完成（`test_train_config.py` 12 条；重训产物逐字节不变）
2. 给 README 提供 `train_distill` / `predict` 两条命令和预期输出。→ §M2
3. `backend/configs/feature_catalog.yaml` 变成 matcher 列清单的唯一来源。→ §M4

### 代旭

1. README 补「从零复现」整段：clone→venv→安装→`python scripts/ci.py`→`train_distill`→`predict`，写预期输出，补数据来源与 sha256 说明。→ §M2
2. 依赖锁定：`uv.lock` 或 pip-compile 的 `requirements.lock` + `.python-version`（干净环境一条命令装好）。→ §M2
3. `pyproject.toml` 加 `[project]` 让包可安装。→ §M2

### 薛宏博

1. 删除 `docs/答辩待办清单.md`、`docs/收尾执行清单.md`；`docs/契约一致性三方核对报告.md` 顶部加「历史快照，已被取代，现状以 AGENTS.md / self-assessment 为准」横幅（现文内仍有 interfaces.md / ci.py 不存在的旧话，会被算文档不一致 −3/处）。→ 附录 E
2. 收集各人模块证据，统一补进本表 M1–M4 节（文件路径 + 验证命令 + 预期输出）。→ §M1–§M4
3. 模型卡局限补一句「解释的是模型输出层，不是校准后的概率」；ADR-014 补登记 2 处 `type: ignore`。→ §M6、复用与边界声明

### 吕宛泽

1. 发布动作：`step-1`…`step-10` 里程碑 tag 和 `final`（`f0cb602`）已打（共 11 个；映射见 §M2 表后注）。
2. 收尾统一跑质量门复核（`python scripts/ci.py`）。→ ✅ 已完成：六项全 PASS，370 collected（本机 368 passed + 2 skipped）/ 87%。

### 其他口径说明

- 本轮统一口径为 **370 collected（本机 368 passed + 2 skipped，2 条 mlflow 用例 skip）/ coverage 87%（2281 stmts）**，
  质量门六项全 PASS（不设覆盖率硬阈值）；`README.md`、`AGENTS.md` §3、`docs/第5章_测试与评估.md` §5.0、
  `docs/测试用例清单.md`、`docs/测试执行结果.md` 已同步到这一基线，历史节点保留原文并注明以 `AGENTS.md` §3 为准。
- `docs/decisions.md` ADR-013 的「实现物 monitor.py / drill.py」此前文档与代码不一致，已在 main 侧补实现，
  ai-log 实例 2 留痕保留；X12 扩了训练基线模式后 ADR-013 表述仍准确（最小监控落地）。
