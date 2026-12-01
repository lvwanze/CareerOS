# CareerOS 自评表（M5–M9 + A 档扩展项）

> 口径：本表覆盖 M5–M9 全部 32 分，以及扩展项 A 档（X1 / X8 / X12 / X22，共 25 分）的申报证据；
> 其余 X 项未申报。全部命令在仓库根实测（2026-12-01；基线为 PR #30 合并后的 main `ae08984`，
> X12 相关为同一日 `feat/deductions-x12` 工作区），输出为原文摘录。
> 诚实性总声明：M5–M7 的训练标签来自 **matcher-v1 规则打分（行为克隆 / 蒸馏）**，不是真实用户数据；
> 模型卡、训练报告、模型包元数据、预测器输出四处均有同一句声明，不把拟合指标当线上效果。

## M5 训练、基线与评估（9 分）

| 验收点 | 证据（文件 / 命令） | 实测输出 |
| --- | --- | --- |
| 基线 + ML 模型同口径对比 | `backend/packages/training/distill.py`（随机/热度基线与两个学习模型共用同一测试集、同一指标函数）；`backend/reports/train_report.md` §3 四行表 | 蒸馏模型 Top-1 0.6621 / Hit@5 0.9696 / MRR 0.7938 / NDCG@5 0.9636；决策树（第二学习模型）0.516 / 0.6104 / 0.5743 / 0.6299；随机基线 Hit@5 0.1979；热度基线 Hit@5 0.4505 |
| Pipeline 训练可复现 | `distill.build_pipeline`（StandardScaler → LogisticRegression，`random_state=seed`）、`DEFAULT_SEED=42` | 重跑报告与元数据 sha256 一致（测试 `test_train_report_is_deterministic`） |
| ≥3 个评估指标 | `train_report.md` §3 四列指标 | top1_agreement / hit_at_5 / mrr / ndcg_at_5 |
| 决策/阈值规则由验证集决定 | `distill.select_k`；`bundle_meta.json.decision_rule` | 验证集 Hit@3=0.9303 / Hit@5=0.9757 / Hit@8=0.9919 → 规则选中 **K=5**，`selected_on="validation"` 随包保存 |
| 报告代码生成、删掉重跑不变 | `python backend/scripts/train_distill.py` → `backend/reports/train_report.{json,md}`；报告头部自述"不要手改" | 连续重跑 JSON/MD 两份报告逐字节一致（sha256 核对）；蜂群图 PNG 为渲染产物、不承诺逐字节（报告 §5 已如实标注） |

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
| 一条命令跑 lint + format + 测试 | `python scripts/ci.py`（`scripts/ci.py` 步骤 1 同时跑 `ruff check` 与 `ruff format --check`） | 六项全 PASS："质量门全绿"；pytest **244 passed**，coverage **87%**（1515 stmts，观测值不设阈值；含 X12 新增 8 条） |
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
| AGENTS.md 与质量门一致 | `AGENTS.md` §3 命令表与 `scripts/ci.py` 逐字一致 | 今日同步：步骤 1 加 `ruff format --check`；基线随本轮更新为 244 passed / 87% |
| ai-log 提示词留痕 | `docs/ai-log.md` §一（6 段） | 每段含目标 / 边界（只做什么、不做什么）/ 完成标准 / 我的核对 |
| AI 出错实例 | `docs/ai-log.md` §二（5 个） | shap 背景下采样、ADR 假实现、GBK 崩溃、Grep 假命中、无效破坏实验 |

## 扩展项（A 档申报：X1 / X8 / X12 / X22，共 25 分）

> 申报口径：四项都满足"有测试且进质量门 + 本表有证据 + 当场可演示"。
> 其余 X 项本轮不申报（未做或证据不足），不占分。

| 项 | 分值 | 证据（文件 / 命令） | 实测输出与演示 |
| --- | --- | --- | --- |
| X1 多模型同口径对比 | 5 | `backend/reports/train_report.md` §3 四行对照表；`backend/packages/training/distill.py`（两个学习模型 + 两个基线共用同一切分、同一测试集、同一指标函数）；质量门内测试 `test_training_pipeline.py`（6 条）与 `test_e2e_synthetic.py`（断言对比行出现在报告里） | 同一测试集 657 条：蒸馏 Pipeline Top-1 0.6621 / Hit@5 0.9696 / MRR 0.7938 / NDCG@5 0.9636；决策树（`max_depth=12`，非线性对照）0.516 / 0.6104 / 0.5743 / 0.6299；热度基线 Hit@5 0.4505；随机基线 Hit@5 0.1979。结论如实记录：线性蒸馏优于决策树，任务对线性模型友好。演示：`python backend/scripts/train_distill.py` 后看 §3 |
| X8 推理服务 | 5 | `backend/packages/service/`（FastAPI：`/health` + `/api/v1/recommendations` 单条推荐）；TestClient 测试 `backend/tests/test_health.py`、`backend/tests/test_api_contract.py`、`backend/tests/acceptance/`（真实后端模式 90 条）、`backend/tests/test_artifact_freshness.py`（/openapi.json 冒烟） | `python -m pytest backend/tests/test_health.py backend/tests/test_api_contract.py -q` 全过；`python scripts/ci.py` 包含上述全部（244 passed）。演示：`cd backend && .venv/Scripts/uvicorn packages.service.main:app` 后访问 `/docs`、POST 一条画像 |
| X12 漂移检测 | 10 | 参考分布来自训练数据：`backend/scripts/build_profile_baseline.py` → `backend/models/baseline_profile_dist.json`（4200 条训练画像、manifest 0.5.0、三表 sha256 指纹）；`backend/scripts/monitor.py --baseline training` 读取时重算指纹，不符即拒绝；阈值进配置 `backend/configs/monitor.json`（psi_stable / psi_warn / baseline 模式）；注入必报/对照不报：`backend/scripts/drill.py`（A 无漂移 / B 轻度 / C 显著，一正两反）；测试 `backend/tests/test_monitor.py`（8 函数）+ `backend/tests/test_monitor_training_baseline.py`（8 函数，质量门内） | 训练基线实测原文：`基线来源：训练画像 4200 条（manifest 0.5.0，指纹已核对） / 当前 <记录数> 条` → 三项均判"显著漂移"（真实联调记录与合成训练分布确有差异，如实报；当前记录数随接口调用增长，以现场运行值为准）。对照不报：`python backend/scripts/monitor.py`（records 模式）→ 自评等级 PSI 0.0033 稳定；`python backend/scripts/drill.py` → 3 条断言 PASS。拒绝篡改：改动 data/processed 任一表后 `--baseline training` 退出码 1 并点名文件（测试锁定）。确定性：基线 JSON 连续生成 sha256 一致 |
| X22 架构与接口文档 | 5 | 组件/契约：`docs/data_contract.md`（谁写谁读哪些字段）、`docs/architecture_development_path.png`（数据流与模块图）；ADR：`docs/decisions.md` ADR-001…014 共 **14 条**；接口快照：`scripts/snapshot_openapi.py` 把 `/openapi.json` 渲染为 `docs/interfaces.md`，`backend/tests/test_artifact_freshness.py::test_openapi_snapshot_not_stale` 断言快照必须等于当前 app 渲染结果（质量门内） | 演示：改动任一接口 → 该测试立即红 → 重跑 `python scripts/snapshot_openapi.py` 转绿（快照与代码强同步，不会出现"文档写着旧接口"） |

## 复用与边界声明

- **复用**：数据冻结包 v0.5.0（28/35/492，sha256 未动）、matcher-v1（教师 + 线上 API）、既有质量门框架。
- **新交付**：`distill.py` / `explain.py` / `bundle.py` / `scripts/train_distill.py` / `scripts/predict.py`（`scripts/train.py` 为 M2 收尾的 pointwise 另一实现）、
  9 条新测试（训练 6 + e2e 2 + 幂等并入）、`backend/models/` 模型包、`backend/reports/` 训练报告与蜂群图、
  `docs/distill_model_card.md`、`docs/ai-log.md`、本表；X12 新增 `scripts/build_profile_baseline.py`、
  `backend/models/baseline_profile_dist.json`、`backend/configs/monitor.json`、`backend/tests/test_monitor_training_baseline.py`（8 函数），
  并扩展 `scripts/monitor.py`（训练基线模式 + 阈值配置，默认行为不变）。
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

## 待补事项（非本表范围）

- README / 第 5 章 / 质量门说明等文档中的旧数字口径已于 2026-12-01 统一更新（244 passed / 87%，
  指向 `AGENTS.md` §3 为唯一权威源）；后续数字变动只需改 AGENTS.md 与各文头注记。
- `docs/decisions.md` ADR-013 的"实现物 monitor.py / drill.py"此前文档与代码不一致，已在 main 侧补实现，
  ai-log 实例 2 留痕保留；本轮 X12 又扩了训练基线模式，ADR-013 表述仍准确（最小监控落地）。
- X20（先红后绿的历史）不做：事后补 tag 属伪造历史，触碰红线，如实标注"未申报"。
