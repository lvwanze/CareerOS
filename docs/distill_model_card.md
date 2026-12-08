# 蒸馏模型 Model Card（matcher 行为克隆 · distill-v1.0.0）

| 项目 | 内容 |
| --- | --- |
| 模型 | CareerOS Matcher Distill（蒸馏学习版职业排序模型） |
| 模型版本 | `distill-v1.0.0`（见 `backend/models/bundle_meta.json`） |
| 训练入口 | `backend/scripts/train_distill.py`（一条命令生成 `backend/reports/` 与 `backend/models/`） |
| 推理入口 | `backend/scripts/predict.py --input <csv>`（可选 `--explain`） |
| 教师 | `matcher-v1` 规则打分（`backend/packages/training/matcher.py`） |
| 训练数据 | 合成画像 4200 条（28 职业 × 150，种子 42）；数据指纹见报告 `data.fingerprint` |
| 代码位置 | `backend/packages/training/{distill,bundle,explain}.py` |
| 报告 | `backend/reports/train_report.json` / `train_report.md`（代码生成，勿手改） |
| 状态 | 离线训练/导出/解释链路已跑通并有测试；**线上推荐仍由 matcher-v1 服务**，本模型未接入在线 API |

---

## 一、口径声明（最重要的一节）

**训练标签不是真实用户数据**，而是 `matcher-v1` 对合成画像的确定性打分结果（行为克隆 / 知识蒸馏）。
因此本模型的一切指标只说明「对教师排序的拟合程度」，**不能解释为线上推荐效果或用户满意度**。
做这件事的目的是补上任务书 M5–M7 要求的「数据 → 训练 → 指标 → 决策规则 → 模型包 → 解释」这条工程链路，
为将来拿到真实反馈数据后的重训（回流）打好管线。

## 二、方法与输入

- 特征：35 个技能的自评等级 0–4（未填写按 0），列序即 `skills.csv` 顺序，冻结在 `bundle_meta.feature_list`。
- 模型：`Pipeline(StandardScaler → LogisticRegression(max_iter=2000, C=1.0))`，预处理与模型同一 Pipeline，训练/推理共用。
- 合成画像生成：围绕每个职业的要求技能按 `required ± 2` 抖动取样（85% 覆盖），另加 12% 随机技能，保证 28 个类都有正例。
- 切分：按标签分层 70/15/15；测试集只在最终评估时使用一次。

## 三、指标（测试集，657 条）

| 排序策略 | Top-1 一致率 | Hit@5（主指标） | MRR | NDCG@5 |
| --- | --- | --- | --- | --- |
| **蒸馏模型** | 0.6621 | **0.9696** | 0.7938 | 0.9636 |
| 热度排序基线 | 0.1735 | 0.4505 | 0.3195 | 0.7646 |
| 随机排序基线 | 0.0335 | 0.1979 | 0.1431 | 0.5477 |

主指标 Hit@5 是「教师 Top-1 落在模型前 5 名」的比例；三个指标与两个基线同口径并排，数字由
`backend/scripts/train_distill.py` 计算并写入报告，可一键复现（固定种子，删除重跑内容逐字节一致）。

**决策规则**：推荐条数 K 在**验证集**上选定（候选 3/5/8，规则：Hit@K 达到 K=8 时 98% 的最小 K →
验证集 Hit@3 = 0.9303、Hit@5 = 0.9757、Hit@8 = 0.9919，选定 **K = 5**），随模型包导出，推理入口按包内 K 输出。

## 四、解释（SHAP）

- 贡献单位：**logit（预测类的对数几率）**；恒等式 `基准值 + Σ 贡献 = 原始输出` 在浮点误差内成立
  （测试实测最大残差 < 1e-6，实跑为 0.0）。
- 全局：`mean|SHAP|` + 蜂群图（`backend/reports/figures/shap_beeswarm.png`），与置换重要性前 10 重合 7 项，
  差异项多来自相关特征的贡献分摊。
- 单条：`predict.py --explain` 输出每条样本的基准值与**全部 35 项**技能贡献（非 top-N，按 |贡献| 降序、带中英文名，
  排序在后端完成；X4 交付口径）。
- 实现说明：`StandardScaler + LogisticRegression` 是线性链，Shapley 值有精确闭式解
  `phi = coef × (z − E_bg[z])`；测试里用 `shap.LinearExplainer` 对同一输入做数值对照（`allclose atol=1e-8`），
  保证「说的是 SHAP、算的就是 SHAP」。背景数据只取训练集，且为**全量训练集**（人群平均 = 各特征在训练样本上的期望值），
  与随包导出的 `background_mean_scaled` 同源；不以验证/测试集作背景。稳定性（换背景子集）、
  领域合理性（要求技能 vs 正贡献 top-k）与切片差异三件审计见 `backend/reports/deep_eval.md` §5 与
  `backend/packages/training/explain_audit.py`。

## 五、局限（验收文档，逐条可核对）

1. **标签是蒸馏产物**：模型学的是规则教师，不是用户偏好；指标上限受教师与特征表达限制。
2. **线性边界天花板**：教师打分含 `min(level/required, 1)` 截断，线性分类器无法完全拟合，Top-1 一致率 0.66 即体现此限制；
   跨职业边界区域容易混淆（如相邻的 Web Developers / Software Developers）。
3. **合成分布假设**：画像按生成规则采样，真实用户可能落在训练分布之外；线上效果需要真实回流数据后重训评估。
4. **SHAP 的已知边界**：相关特征（如 Learning Strategies 与 Instructing）贡献按系数比例分摊，单项大小不等于因果效应；
   多分类只解释「预测类」，其他类的分数变化不在单条解释里。
5. **离线 ≠ 在线**：线上服务还有 Jaccard 相似职业去重（theta=0.90）、目标职业置顶等后处理，与离线排序不是同一流程。
6. **数据子集**：28 职业 / 35 技能为 O*NET MVP 子集，结论不外推到全量职业。

## 六、可复现与打包

```bash
python backend/scripts/train_distill.py --explain          # 生成报告 + 模型包 + 解释图
python backend/scripts/predict.py --input backend/models/samples.csv --explain
```

- 模型包：`backend/models/model.pkl` + `bundle_meta.json`（版本 / 特征清单 / 决策规则 / 贡献单位 / 数据指纹 /
  配置指纹 `551e0b92…` / 训练指标 / 依赖版本）。
- 加载核对：特征清单严格比对；scikit-learn 主版本不一致拒绝加载，次版本仅告警（策略写在 `bundle_meta.load_policy`）。
- 依赖基线：`scikit-learn==1.9.1`、`shap==0.54.1`、`matplotlib==3.11.2`（Python 3.12.16）。

## 七、MLOps 治理（2026-12-07）

- 训练可显式记入 MLflow：`train_distill.py --track` / `--register`；默认路径仍逐字节确定，
  不受追踪影响。训练 run 在 `careeros-training`，记测试集四项指标、配置/数据指纹与
  `reports/`、`bundle/` artifact，注册版本打 `challenger` 别名。
- 晋升为 `champion` 必须过门禁：候选 `hit_at_5 ≥ 0.95`，且相对现役 champion 回退不超过
  `0.01`；champion 指标缺失时拒绝。晋升/回滚命令、champion 导出与定时流水线见
  [`docs/mlops.md`](mlops.md)。
- **边界不变**：线上推荐仍由 `matcher-v1` 规则引擎服务，本蒸馏模型与注册表均为离线资产；
  champion 导出物需要按发布流程替换服务包，不自动上线。
