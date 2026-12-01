# CareerOS 自评表（M5–M9）

> 口径：本表只覆盖本轮交付的 M5–M9；X1–X22 扩展项待对照任务书后另行补充。
> 全部命令在仓库根 `hotfix/schema-alignment` 分支实测（2026-12-01），输出为原文摘录。
> 诚实性总声明：M5–M7 的训练标签来自 **matcher-v1 规则打分（行为克隆 / 蒸馏）**，不是真实用户数据；
> 模型卡、训练报告、模型包元数据、预测器输出四处均有同一句声明，不把拟合指标当线上效果。

## M5 训练、基线与评估（9 分）

| 验收点 | 证据（文件 / 命令） | 实测输出 |
| --- | --- | --- |
| 基线 + ML 模型同口径对比 | `backend/packages/training/distill.py`（随机/热度基线与模型共用同一测试集、同一指标函数）；`backend/reports/train_report.md` §3 | 蒸馏模型 Top-1 0.6621 / Hit@5 0.9696 / MRR 0.7938 / NDCG@5 0.9636；随机基线 Hit@5 0.1979；热度基线 Hit@5 0.4505 |
| Pipeline 训练可复现 | `distill.build_pipeline`（StandardScaler → LogisticRegression，`random_state=seed`）、`DEFAULT_SEED=42` | 重跑报告与元数据 sha256 一致（测试 `test_train_report_is_deterministic`） |
| ≥3 个评估指标 | `train_report.md` §3 四列指标 | top1_agreement / hit_at_5 / mrr / ndcg_at_5 |
| 决策/阈值规则由验证集决定 | `distill.select_k`；`bundle_meta.json.decision_rule` | 验证集 Hit@3=0.9303 / Hit@5=0.9757 / Hit@8=0.9919 → 规则选中 **K=5**，`selected_on="validation"` 随包保存 |
| 报告代码生成、删掉重跑不变 | `python backend/scripts/train_distill.py` → `backend/reports/train_report.{json,md}`；报告头部自述"不要手改" | 删除重跑后两份报告逐字节一致（同上测试 + 手工 sha256 核对） |

## M6 模型解释（6 分）

| 验收点 | 证据 | 实测输出 |
| --- | --- | --- |
| 全局解释 | `backend/reports/figures/shap_beeswarm.png`（190KB，蜂群图）；`train_report.md` §7 top 特征表 + 与置换重要性对照 | 前 10 特征重合 7/10，报告内并列表 |
| 单条解释 | `python backend/scripts/predict.py --input backend/models/samples.csv --explain` | 每条含 base_value、logit、按 |贡献| 排序的技能（中英文名），单位 "logit（预测类的对数几率）" |
| 解释加和测试 | `backend/tests/test_training_pipeline.py::test_shap_additivity_holds`；`test_shap_matches_library` | 残差 `< 1e-6`；与 `shap.LinearExplainer` 全量背景对照 atol=1e-8 |
| 局限说明 | `docs/distill_model_card.md` §四/§五 | 线性模型边界、logit 单位、背景=训练集（非子采样）、解释不构成因果 |

## M7 模型包与校验（7 分）

| 验收点 | 证据 | 实测输出 |
| --- | --- | --- |
| 元数据齐全 | `backend/models/bundle_meta.json` | 8 类：模型版本 / 特征列表 / 决策规则(K=5) / 贡献单位 / 数据指纹(manifest sha256 对账) / 配置指纹 / 训练指标 / 依赖版本 |
| CLI 推理 | `python backend/scripts/predict.py --input backend/models/samples.csv` | 输出预测职业、概率、K 条推荐；`--explain` 附解释；`--output` 可落盘 |
| 输入校验 | 同上 CLI，坏输入实测 | 缺列/未知列 → 退出码 2 且点名列；非整数/超出 0–4 → 退出码 2 列出前 10 条；bundle 损坏 → 退出码 3 |
| 加载核对 | `bundle.load_bundle`；`test_bundle_roundtrip_and_guards`；e2e 篡改 meta | 特征列表长度/内容严格一致；sklearn 主版本不符拒载、次版本不一致告警 |

## M8 质量门（6 分）

| 验收点 | 证据 | 实测输出 |
| --- | --- | --- |
| 一条命令跑 lint + format + 测试 | `python scripts/ci.py`（`scripts/ci.py` 步骤 1 同时跑 `ruff check` 与 `ruff format --check`） | 六项全 PASS："质量门全绿"；pytest **177 passed**，coverage **85%**（1360 stmts，观测值不设阈值） |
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

## M9 协作与留痕（4 分）

| 验收点 | 证据 | 说明 |
| --- | --- | --- |
| AGENTS.md 与质量门一致 | `AGENTS.md` §3 命令表与 `scripts/ci.py` 逐字一致 | 今日同步：步骤 1 加 `ruff format --check`、基线更新为 177 passed / 85% |
| ai-log 提示词留痕 | `docs/ai-log.md` §一（6 段） | 每段含目标 / 边界（只做什么、不做什么）/ 完成标准 / 我的核对 |
| AI 出错实例 | `docs/ai-log.md` §二（5 个） | shap 背景下采样、ADR 假实现、GBK 崩溃、Grep 假命中、无效破坏实验 |

## 复用与边界声明

- **复用**：数据冻结包 v0.5.0（28/35/492，sha256 未动）、matcher-v1（教师 + 线上 API）、既有质量门框架。
- **新交付**：`distill.py` / `explain.py` / `bundle.py` / `scripts/train_distill.py` / `scripts/predict.py`（`scripts/train.py` 为 M2 收尾的 pointwise 另一实现）、
  9 条新测试（训练 6 + e2e 2 + 幂等并入）、`backend/models/` 模型包、`backend/reports/` 训练报告与蜂群图、
  `docs/distill_model_card.md`、`docs/ai-log.md`、本表。
- **边界**：蒸馏模型为**离线资产**（CLI 推理入口），线上推荐仍由 matcher-v1 规则 API 服务，两者明确分开。
- **两条训练脚本并存（合并后口径）**：`scripts/train.py` 为 main 侧 M2 收尾的 pointwise 实现
  （产物 `reports/train_metrics.*`，见 model_card 6.6）；本表 M5 证据对应的蒸馏链路入口是
  `scripts/train_distill.py`（产物 `backend/reports/` 与 `backend/models/`）。答辩讲 M5 以蒸馏链路为准，两者不混用。
- **需随提交说明的仓库级变更**：`ruff format` 对 backend/ 与 scripts/ 一次性全量格式化（54 个文件，纯格式、
  逻辑未动、架构测试与 177 条测试通过）；`backend/requirements.txt` 新增 scikit-learn / shap / matplotlib（带版本区间与基线注释）。

## 待补事项（非本表范围）

- X1–X22 扩展项：待任务书条文对照后补行。
- README 的数字口径仍是旧基线（147 passed），提交前由负责人更新。
- `docs/decisions.md` ADR-013 文本与实现不一致（声称的 `scripts/monitor.py`/`drill.py` 不存在），
  冻结前需负责人改为"计划/未实现"或补最小实现（详见 ai-log 实例 2）。
