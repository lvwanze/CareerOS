# 训练与评估报告（matcher 蒸馏 v1）

> 本报告由 `backend/scripts/train_distill.py` 生成，不要手改；删掉后重跑内容不变。

## 0. 口径声明

- 标签来源：**matcher-v1 规则打分（行为克隆 / 蒸馏），非真实用户数据**。
- 本模型学的是「逼近 matcher-v1 的排序」，不是「预测真实用户偏好」；指标数字只说明蒸馏拟合程度，不能当作线上效果。

## 1. 数据与特征

- 知识库：28 职业 / 35 技能 / 492 条关联（manifest v0.5.0，sha256 与 manifest 一致）。
- 合成画像 4200 条（每职业 150 条，种子 42）：要求技能按 required±抖动，另加 12% 随机技能。
- 切分：训练 2926 / 验证 617 / 测试 657（按标签分层）。
- 特征：35 个技能的自评等级（0–4），未填写按 0。

## 2. 方法

```
Pipeline(StandardScaler → LogisticRegression(max_iter=2000, C=1.0))
```

预处理与模型同一个 Pipeline，训练 / 推理共用，导出后由 `predict.py` 原样加载。

## 3. 指标（测试集，只评估一次）

| 排序策略 | Top-1 一致率 | Hit@5 | MRR | NDCG@5 |
|---|---|---|---|---|
| **蒸馏模型** | 0.6621 | 0.9696 | 0.7938 | 0.9636 |
| 决策树（对比模型） | 0.516 | 0.6104 | 0.5743 | 0.6299 |
| 随机排序基线 | 0.0335 | 0.1979 | 0.1431 | 0.5477 |
| 热度排序基线 | 0.1735 | 0.4505 | 0.3195 | 0.7646 |

主指标为 Hit@5（教师 Top-1 落在模型前 5 的比例），所有策略同口径并排。决策树（`DecisionTreeClassifier(max_depth=12)`）为非线性对照：同切分、同测试集、同指标，用来区分「线性模型欠拟合」与「任务本身难」；它只出现在报告里，不随模型包导出。

## 4. 决策规则（验证集定，随模型保存）

- 候选 K：[3, 5, 8]；验证集 Hit@K：{'3': 0.9303, '5': 0.9757, '8': 0.9919}。
- 规则：验证集 Hit@K 达到 K=8 时 Hit 的 98% 的最小 K → 选定 **K = 5**。
- K 与规则写入模型包 `bundle_meta.json`，推理入口按包内 K 输出推荐条数。

## 5. 复现与确定性

```bash
python backend/scripts/train_distill.py
```

固定随机种子、JSON 键排序、浮点四舍五入到 4 位；删除 `reports/` 后重跑，两份报告（JSON / MD）逐字节一致。蜂群图是 matplotlib 渲染产物，字节可能随渲染环境不同而变（视觉内容一致），不承诺逐字节一致。
配置指纹：`551e0b92fd35fd92ebe64a549cf8e4a414173a651330ff9245e35bddbfc2f048`；依赖版本：{'python': '3.12.16', 'scikit-learn': '1.9.1', 'numpy': '2.5.5', 'pandas': '3.1.1'}。

## 6. 局限

- 标签来自 matcher-v1 规则打分（行为克隆 / 蒸馏），指标衡量的是对教师排序的拟合程度，不代表真实用户效果。
- 特征只有 35 个技能的自评等级；证据等级影响 matcher 的状态标签但不参与打分，因此未入模。
- LogisticRegression 是线性分类器，教师打分含 min(level/required,1) 截断，边界区域存在系统性不可拟合，Top-1 一致率有天然上限。
- 合成画像的分布由生成规则决定（要求技能 ±抖动 + 12% 随机技能），真实用户可能落在训练分布之外。
- 该模型是离线蒸馏链路（M5/M6/M7）的交付物，当前线上推荐仍由 matcher-v1 规则服务，两者不是同一流程。

## 7. 特征解释摘要（SHAP，top-1 预测类的对数几率）

> 背景：训练集全量 2926 条（人群平均 = 各特征在训练样本上的期望值）；单位 logit（预测类的对数几率）。

| 排名 | 特征 | mean\|SHAP\| | 置换重要性排名 |
|---|---|---|---|
| 1 | SKILL-ONET-2.B.3.e（Programming） | 1.163 | 1 |
| 2 | SKILL-ONET-2.A.1.e（Mathematics） | 1.1339 | 3 |
| 3 | SKILL-ONET-2.B.3.a（Operations Analysis） | 1.0638 | 2 |
| 4 | SKILL-ONET-2.B.1.b（Coordination） | 0.809 | 7 |
| 5 | SKILL-ONET-2.B.3.m（Quality Control Analysis） | 0.7179 | 4 |
| 6 | SKILL-ONET-2.A.2.c（Learning Strategies） | 0.7034 | >10 |
| 7 | SKILL-ONET-2.B.3.g（Operations Monitoring） | 0.6583 | 6 |
| 8 | SKILL-ONET-2.B.1.e（Instructing） | 0.6514 | >10 |
| 9 | SKILL-ONET-2.A.1.f（Science） | 0.639 | 5 |
| 10 | SKILL-ONET-2.B.1.a（Social Perceptiveness） | 0.6193 | >10 |

SHAP 前 10 与置换重要性前 10 重合 7 项；仅在 SHAP 榜出现：SKILL-ONET-2.A.2.c（Learning Strategies）, SKILL-ONET-2.B.1.e（Instructing）, SKILL-ONET-2.B.1.a（Social Perceptiveness）。重合度高说明两种口径大致一致；差异项多为相关特征的分摊差异（线性模型里共线特征的贡献会按系数比例拆开，置换重要性则按打乱后的整体损失计）。

