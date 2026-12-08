# CareerOS 核心技术决策记录

## 文档目的

记录项目开发中的重要技术决策、选择原因、影响范围和待解决问题。

本文件用于区分：

- 已经确认的决策。
- 暂时采用的方案。
- 尚未确定的问题。
- 后续阶段计划研究的技术方向。

---

## ADR-001：项目采用分阶段开发

状态：已确认

决策：

CareerOS 分为第一阶段课程实训 MVP 和第二阶段个人毕业设计扩展。

原因：

第一阶段开发周期有限，需要优先完成完整可运行的业务链路。

影响：

第一阶段采用简化算法和基础功能，后续再增加复杂模型和动态分析。

---

## ADR-002：第一阶段职业匹配算法

状态：已确认（matcher-v1 已冻结交付，变更时间线见 `docs/model_card.md`）

决策：

采用 O*NET 技能重要性归一化 × IDF 加权求和计算职业匹配分，按分数降序做 Top-K 推荐，
并用技能集合 Jaccard > 0.90 剔除高度同质职业；技能等级 0～4 级，区分用户自评与证据等级。

原因：

实现成本较低，计算逻辑清晰，便于解释和验证。

后续方向：

评估技能向量化、余弦相似度、Sentence-BERT、多特征融合及其他推荐算法。

---

## ADR-003：职业知识库数据来源

状态：已确认（O*NET 31.0（2026-08），manifest v0.5.0 frozen；见 docs/M1_字段确认清单.md C1）

建议决策：

优先使用 O*NET 建立第一版职业技能知识库。

原因：

两者具有较成熟的职业分类和技能数据体系。

注意：

O*NET 不能直接代表中国就业市场，需要保留来源信息并进行映射。

---

## ADR-004：招聘市场数据

状态：已确认（第一阶段不接入招聘数据，为有意取舍而非漏交；见 docs/data_card.md §6）

建议决策：

第一阶段优先使用合法获取的招聘岗位样本或固定数据快照，完成基础统计分析。

原因：

招聘数据采集和清洗可能影响整体开发进度。

后续方向：

增加国内招聘数据来源、技能需求趋势分析和时间序列预测。

负责人：

代旭。

---

## ADR-005：技能等级体系

状态：已确认（0～4 级 + 证据等级区分已冻结于 data_contract 2.2 / schemas.py，契约测试 23 passed）

建议决策：

第一阶段采用 0～4 级技能等级体系。

原因：

便于统一用户自评和职业技能要求的表达方式。

要求：

必须区分用户自评和客观证据，不能将自评直接当成客观能力证明。

---

## ADR-006：公共数据契约

状态：已确认（data_contract.md V1.0 + packages/core/schemas.py 已实施，左右模块契约测试全过）

决策：

所有模块统一遵循 data_contract.md。

公共字段通过 packages/core/schemas.py 实现。

原因：

减少数据、算法、后端和前端之间的字段不一致问题。

负责人：

吕宛泽。

---

## ADR-007：后端接口规范

状态：已确认（FastAPI + Pydantic、/api/v1 前缀、code/message/data/request_id 统一信封均已实现）

建议决策：

使用 FastAPI + Pydantic。

接口统一采用 /api/v1 路径前缀。

成功和失败响应统一使用 code、message、data、request_id。

负责人：

代旭、吕宛泽。

---

## ADR-008：发展路径生成方式

状态：已确认（career_tree.py / learning_advice.py 后端构树 + Flutter 展示三件套已交付）

建议决策：

第一阶段由算法模块提供技能差距结果，后端按照规则组织发展路径，Flutter 负责展示。

原因：

将算法计算、业务规则和界面展示分离。

负责人：

赵帝臣、代旭、吕宛泽。

---

## ADR-009：工程模块边界

状态：已确认（架构测试 test_service_not_import_training 已守门，越界收敛见 ADR-011）

决策：

core 负责公共数据模型。

training 负责算法和模型。

service 负责 API 与业务组织。

Flutter 负责用户交互和结果展示。

要求：

service 不直接调用 training 的训练脚本或训练入口。

---

## ADR-010：动态成长与漂移监控

状态：后续阶段

决策：

第一阶段不强制实现完整成长记录系统、增量更新或 PSI 漂移监控。

原因：

相关功能需要历史数据、用户反馈和稳定的统计基准。

后续方向：

在毕业设计阶段建立成长记录、历史推荐和市场变化分析体系。

---

## ADR-011：分层取舍与两处越界的收敛条件

状态：已定（2026-11-26，M3 代旭）

背景：

老师下发的《diabetes-risk 项目架构设计方案》要求「api 只依赖 core」；本项目
README:335 则写明「service 调用算法」属业务允许；ADR-009 只禁了「调用训练脚本
或训练入口」，没有对推理入口作规定。两处口径冲突，评审时会被直接追问，
此前的架构测试也把它登记为待 M3 补 ADR 的事项（baseline.py 放行项）。

现存两处越界（实测，非估算）：

1. 分层越界：`packages/service/routers/recommend.py` 导入
   `packages/training/inference.generate_recommendations`，service 直接依赖 training。
2. 数据入口越界：四个模块各自读 CSV，未收敛到单一入口——
   `service/knowledge.py` 5 处、`service/routers/health.py` 3 处、
   `service/routers/occupations.py` 4 处、`training/matcher.py` 3 处
   `csv.DictReader`，且 `knowledge.py` 与 `routers/*` 各自用
   `Path(__file__).resolve().parents[N] / "data"` 推算数据目录（架构测试登记 4 处）。

决策：

1. 保留 service 对 training **推理入口**的依赖。理由：本项目是单进程单服务部署，
   推理是纯函数（输入画像、输出推荐列表），与训练脚本不在同一生命周期；
   拆成两次网络调用只会增加故障面，不增加任何隔离收益。
2. 保留 router 直读 CSV 的现状到数据入口收敛完成，收敛目标是把读表统一收进
   `service/knowledge.py`（它已具备 name_mapping、skill_descriptions、树结构三组加载器）。
3. 维持单进程部署（uvicorn 单 worker）。进程内缓存（索引、名称映射）是当前
   响应时间的主要保障，多 worker 会让缓存各存一份，收益为负。

代价（必须写清楚，答辩时这一条要主动讲）：

- 架构测试的 `service_not_import_training` 放行项继续存在，且**只放行推理入口这一种**；
  新增任何 service→training 的依赖都会使构建失败。
- 数据目录推算保持 4 处并存，新增第 5 处即触发架构测试失败。
- 老师方案里的「api 层」在本项目事实上由 `service` 承担，`core` 只放契约模型，
  与方案图不完全一致——这是有意的取舍，不是遗漏。

复审与拆分条件（满足任一即必须重做分层）：

1. 出现第二个进程或需要横向扩展（多 worker / 多副本）；
2. 训练与推理需要独立发布节奏（模型更新不再随服务发版）；
3. 数据入口收敛完成（`knowledge.py` 成为唯一读表入口）——届时同步删除
   架构测试里对应的数据目录放行项。

不变式：除 `recommend.py` 的推理入口外，service 不得新增任何对 training 的依赖；
本条由 `backend/tests/architecture/test_architecture.py` 强制。

---

## ADR-012：evidence_level 枚举冻结与两层缺省

状态：已定（2026-11-26，M2 赵帝臣；口径由组长清单收尾项拍板）

背景：

`evidence_level`（技能证据等级）此前三处口径不一致：`core/schemas.py` 是
`Optional[str]` 无枚举校验，`api_spec.md` 示例仍写中文值，`matcher.py` docstring
写明「API 层暂不做硬校验」，而 `model_card.md` 却声称 Pydantic `Literal` 会拦成 422。
结果：照示例传中文值时被 `_normalize_evidence` 静默归为 `none`，技能直接变
`needs_verification`，只留一条 warning，脏值照样进 200 响应。

决策：

1. 枚举冻结为 7 个英文值：`none` / `self` / `course` / `project` / `work` /
   `certificate` / `test`。`core/schemas.py` 改为
   `Optional[Literal[...]]`，保持 Optional。
2. 两层缺省：不传 `evidence_level` → 走 `inference.py` 的默认值 `self`；
   显式传 `none` → 该项记为待验证（`needs_verification`）。
3. 显式传枚举外的值（含中文旧值）→ HTTP 入口 422，不再静默归一。

影响：`api_spec.md`、`data_contract.md` §2.2、`model_card.md`、`matcher.py`
docstring 四处同步；验收套件加一条 422 断言。本 ADR 顺延自收尾清单原计划
「evidence 冻结 = ADR-011」——ADR-011 已由 M3 占用，故编号后移。

---

## ADR-013：漂移监控口径反转（最小实现落地）

状态：已定（2026-11-26，M2 赵帝臣 + M5 薛宏博）

背景：

ADR-010 原文把「PSI 漂移监控」列入第一阶段不做，理由是缺历史数据与稳定基准。
这一点在「只有冻结静态表」时成立；但收尾清单加分项三要求做一次可演练的最小
监控，而其前置（按请求落盘的预测记录）在 PR#21 后已具备——`request_id` 按请求
生成且与响应同源、请求级日志已能落 stdout。

决策（**不修改 ADR-010 原文**，本条记录部分反转）：

1. ADR-010 「第一阶段不强制实现」被推翻一半：落地**最小 PSI 监控 + 一次人工
   演练**，覆盖画像三项字段（`self_level` 分布、技能数分布、`evidence_level` 分布）。
2. 基线可取首日预测记录；样本不足时用 `data/processed` 现算，并明确标注为
   **代理基线**而非真实漂移基线。
3. **完整成长记录系统、增量更新与市场变化分析仍在第二阶段**（ADR-010 的这部分
   决策继续有效）。

口径影响：当时的《答辩待办清单》（历史文件，已随 2026-12-01 整理删除，非现存文档）
第七章口径五由「明确列为第二阶段」改为
「ADR-010 的第一阶段不做已被最小实现推翻一半，完整系统仍在第二阶段」。
实现物为 `backend/scripts/monitor.py` 与 `backend/scripts/drill.py`（2026-12-01 已落地），
演练结论回填第 5 章 §5.7。

---

### ADR-014 静态检查豁免的集中登记与复审口径（2026-12-01，组长）

- **状态**：已确认
- **背景**：任务书把"悄悄放宽检查（skip/xfail/noqa 无 ADR）"列为每处 −5 的扣分项；
  本仓库确实存在静态检查豁免与测试跳过，但没有一处是"悄悄"的——只是此前分散在
  `pyproject.toml` 注释与代码行内，没有一份集中登记。本 ADR 补上这份登记。
- **决策**：全仓所有豁免在此逐条登记；**新增豁免必须先在此登记再进代码**；
  豁免只作用于"位置/模式/环境"，不改变任何业务断言的执行。
- **登记清单**（2026-12-01 在 `ae08984` 全仓 grep 清点）：

| 类别 | 位置 | 数量 | 理由与归属 |
|---|---|---|---|
| `# noqa: E402` | `backend/scripts/`（drill / predict / train / train_distill / build_profile_baseline / evaluate_deep / explain / attribute / promote_model / export_champion / list_models / mlops_pipeline）与 `backend/tests/`（architecture / smoke_test / test_monitor_training_baseline） | 44 | 脚本被直接运行时，必须在导入包之前补 `sys.path`（`sys.path.insert` 语句本身也在导入区），属结构性原因而非风格问题；测试进程同理。M2/M5/组长脚本，无业务逻辑豁免。2026-12-01 B 档新增 `evaluate_deep.py` 3 处（21→24）；2026-12-02 新增 `attribute.py` 10 处（加分项一）与 `explain.py` 3 处（M3 单条解释 CLI，代旭），24→37；2026-12-07 MLOps 新增 `promote_model.py` 1、`export_champion.py` 2、`list_models.py` 1、`mlops_pipeline.py` 1，连同此前已落地脚本的 2 处实测共 44（`grep -rn "noqa: E402" backend --include="*.py" \| wc -l`） |
| `# noqa: BLE001` | `backend/scripts/check_feature_catalog.py` | 1 | YAML 解析入口的兜底：捕获后统一打印诊断并以退出码 2 结束，重抛会淹没现场。M1 数据校验脚本 |
| `# noqa: SLF001` | `backend/tests/test_artifact_freshness.py` | 1 | 访问稳定内部函数做产物新鲜度比对，行内已注明。M5 测试 |
| `pytest.mark.skip` | `backend/tests/acceptance/conftest.py`（`_STUB_SKIP_REASON`） | 1 处机制 | 自检模式（无后端）下依赖 `client` 的接口/端到端用例统一 skip，属 AGENTS.md §4 的"关闭假绿灯"政策：自检模式结论为 59 passed / 31 skipped，验收口径以真实后端 90 passed 为准。不掩盖失败，只跳过"无法验" |
| `pytest.mark.skipif` | `backend/tests/acceptance/test_name_mapping.py` | 1 | 中英映射文件未就位时整模块 skip（诚实表达无法验）；文件就位即执行 |
| ruff `per-file-ignores` | `pyproject.toml [tool.ruff.lint.per-file-ignores]` | 按文件 | 仅 F401/F541/E731 等纯格式类，仅限他人存量文件，逐文件注明 M1/M2/M3 归属 |
| mypy `ignore_errors` | `pyproject.toml [tool.mypy]` overrides | 4 模块 | schemas / matcher / recommend / health 四个存量类型债模块，注释注明"负责人修好后删除 override" |
| `# type: ignore` | `backend/packages/service/logging_conf.py:84`（`[attr-defined]`）、`backend/scripts/check_feature_catalog.py:28`（裸 ignore）、`backend/tests/test_settings.py:142`（`[misc]`） | 3 | ①运行时给 logging handler 挂自定义标记 `_careeros_json`，mypy 静态看不到动态属性，收窄为 `[attr-defined]` 而非裸 ignore；②`import yaml` 为可选依赖（缺失时脚本以退出码 2 给诊断），pyyaml 无 stub，裸 ignore 仅为该导入行；③`test_settings.py` 要验证"路径只由 settings 算"，需强行改写已校验字段，pydantic 的 model 语义在类型层报 `[misc]`，收窄到该行。三处均不改变断言，归属分别为 M3 后端日志 / M1 数据校验脚本 / M3 配置测试 |

- **明确不存在的项**：全仓无 `xfail`、无用于跳过断言性用例的 `pytest.skip`、无全局
  `--noqa`、无 `continue-on-error`；`SKIP`/`XFAIL` 均不参与验收口径计算。
- **复审条件**：对应模块重构或负责人清理类型债时删除相应豁免；每轮交付前用
  `grep -rn "noqa\|pytest.mark.skip\|type: ignore" backend scripts/ci.py --include="*.py"`
  对照本表核对数量（`noqa: E402` 37 处、`type: ignore` 3 处已登记于上表）。
- **影响**：`pyproject.toml` 头部注释引用本 ADR；本表与 `docs/self-assessment.md`
  的"检查豁免"一节互为引用。

---

### ADR-015 MLOps 治理面与线上服务解耦（2026-12-07，组长）

- **状态**：已确认
- **背景**：训练、评估、模型包与漂移监控已存在，但"哪个模型被批准、凭什么批准、
  导出物能不能复现"只能靠文件和口头说明；需要补注册表与晋升门禁，同时不能把
  实验框架拖进生产镜像，也不能让自动晋升变成未审计的上线。
- **决策**：
  1. MLflow 只用于离线治理面（Tracking + Registry），服务侧继续不 import mlflow、
     继续读 `backend/models/` 文件包；`test_service_layer_never_imports_mlflow` 守这条线。
  2. 训练默认路径保持逐字节确定；`--track/--register` 才写 run 与注册版本。
  3. 注册版本先打 `challenger`；`champion` 只能由 `promote_model.py` 过门禁后移动，
     门禁比较候选与现役 champion 的 `hit_at_5`；失败 fail closed，`--force` 必须留标签。
  4. `export_champion.py` 把 champion 下载、`load_bundle` 校验后导出文件包并写 sha256
     清单；**不自动替换线上包、不自动重启服务**。
  5. 平台编排（Postgres + MLflow）与定时流水线（`.github/workflows/mlops.yml`）是
     可选治理设施；本地 SQLite 链路不依赖 Docker。
- **影响**：上线仍是人工发布动作；注册表与导出清单提供可审计谱系。Docker 平台与
  定时 workflow 的首次真实运行需在 CI/具备 Docker 的机器验证，登记在
  `docs/mlops.md` §8 与 `docs/engineering.md` §3.2。

---

## 变更记录

| 版本 | 日期 | 修改内容 |
|---|---|---|
| v1 | 2026-11-18 | 架构变更：数据契约对齐；所有 API 响应统一为 `{ code, message, data, request_id }` 结构 |
| v2 | 2026-11-18 | `CareerRecommendation` 新增 `matched_skills` / `skills_to_improve` / `skills_to_verify` 三个字段 |
| v3 | 2026-11-18 | `GapDetail` 更名为 `SkillGap` 并更新字段 |
| v4 | 2026-11-26 | 新增 ADR-011（分层取舍与两处越界的收敛条件，M3） |
| v5 | 2026-11-26 | 新增 ADR-012（evidence_level 冻结为 7 值枚举，M2） |
| v6 | 2026-11-26 | 新增 ADR-013（漂移监控口径反转：最小监控落地，完整成长记录仍在第二阶段，M2/M5） |
| v7 | 2026-12-01 | 新增 ADR-014（静态检查豁免的集中登记与复审口径，组长） |
| v8 | 2026-12-01 | ADR-014 登记数更新：E402 21→24（B 档 `evaluate_deep.py` 新增 3 处，属同一结构性原因） |
| v9 | 2026-12-02 | ADR-014 登记数更新：E402 24→37（`attribute.py` 10 处 + `explain.py` 3 处）、`type: ignore` 2→3（`test_settings.py` 1 处 `[misc]`） |
| v10 | 2026-12-07 | 新增 ADR-015（MLOps 治理面与线上服务解耦）；ADR-014 E402 实测更新为 44（MLOps 新增 5 处 + 此前脚本 2 处） |


