# MLflow 追踪（离线评估 + 训练注册）

> 归属：M3 代旭（收尾清单「加分项四：MLflow 追踪适配」，第 11 条）
> 落地日期：2026-12-01；训练追踪/模型注册扩展：2026-12-07
> 对应代码：`backend/packages/training/{tracking,registry}.py`
> 一句话：**服务侧不接 MLflow，只在离线评估与训练里记 run**；评估 run 里是"输出分布"，
> 训练 run 里是测试集 Hit@5 / MRR / Top-1。平台化 Registry、晋升门禁与定时流水线见
> [`docs/mlops.md`](mlops.md)。

## 1. 为什么只在离线评估里记

清单原文是"只在**离线评估运行**里记 run，服务侧不接"。这个取舍有三条实打实的理由：

1. **依赖成本落到错的地方。** mlflow 自己拖着 sqlalchemy / alembic 一串依赖。接进 FastAPI 意味着生产镜像要为"多记一条实验日志"胖几十 MB，启动也更慢。
2. **问的问题不在线上。** 要回答的是"这个 `model_version` 是哪次评估出来的、指标多少"。那是一次离线跑出来的结论，一次评估一个 run 就够；线上每次请求再记一遍属于重复记账。
3. **会传染测试。** 服务侧一旦 `import mlflow`，跑任何单测都得多装一个包，CI 也跟着变慢。

所以服务侧的"模型谱系"只有一个字符串：推荐响应里的 `model_version`（`matcher-v1`）。要反查评估历史，就按这个字符串在 MLflow 里搜 run——`log_evaluation_run` 默认把它记成 param，正是为此。

`backend/tests/test_mlflow_tracking.py::test_service_layer_never_imports_mlflow` 静态扫描 `packages/service/`，出现 `import mlflow` 即失败。

## 2. 链路怎么跑

```bash
# 1) 装开发依赖（mlflow 在 requirements-dev.txt，不在生产清单里）
./.venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt

# 2) 记 2 个 run（首次会自动建 backend/.mlflow/mlflow.db 与实验 careeros-evaluation）
./.venv/Scripts/python.exe backend/scripts/mlflow_smoke.py

# 3) 看
./.venv/Scripts/python.exe -m mlflow ui \
  --backend-store-uri sqlite:///backend/.mlflow/mlflow.db
# 浏览器打开 http://127.0.0.1:5000 → 实验 careeros-evaluation
```

2026-12-01 本机实测（Python 3.13.14 / mlflow 3.18.0）：

```
tracking 目标：backend/.mlflow/mlflow.db
数据版本：0.5.0（28 个职业）

  profile-single-skill   run_id=8f836ce8…  {'distribution_returned_count': 5.0, 'distribution_top1_score': 0.092, 'distribution_mean_top5_score': 0.0728}
  profile-multi-skill    run_id=2319b09d…  {'distribution_returned_count': 5.0, 'distribution_top1_score': 0.242, 'distribution_mean_top5_score': 0.204}
```

`mlflow ui` 起来后接口自检（比"我看到两个卡片"更硬）：

```bash
curl -s -X POST -H "Content-Type: application/json" \
  -d '{"experiment_ids":["1"],"max_results":10}' \
  http://127.0.0.1:5000/api/2.0/mlflow/runs/search
# 期望：runs 数组里 2 条，status=FINISHED
```

## 3. 记了什么

| 类别 | 键 | 值 |
|---|---|---|
| param | `model_version` | `matcher-v1` |
| param | `top_k` / `diversity_theta` | 5 / 0.90 |
| param | `im_min_threshold` | 3.0（`build_dataset.py` 的入表筛选，记下来让 run 自证数据口径） |
| param | `dataset_version` | 0.5.0 |
| param | `sha256_occupations` / `sha256_skills` / `sha256_occupation_skills` | 三表指纹，`data/manifest.json` 原文 |
| metric | `distribution_top1_score` | 首位推荐分数 |
| metric | `distribution_mean_top5_score` | Top-5 平均分 |
| metric | `distribution_returned_count` | 返回条数 |

**为什么指标只有分布、没有准确率。** Hit@5 / MRR / Top-1 需要一份人工标注的「画像 → 期望职业」标注集，那是 M2 第 5 条 `evaluation.py` 的交付物（清单里也标着"可选加分项"）。在标注集落地前往 run 里塞一个"准确率"，答辩被问"这 20 例谁标的、依据什么、自评画像自己标期望算不算循环论证"会当场答不上来。宁可只记能自证的东西。

**为什么两份画像。** 参数相同、输入不同，才看得出"输入变了输出跟不跟着变"：单技能画像首位 0.092、三技能 0.242，正是"少而高 / 多而平"两种形态。

### 3.1 训练 run 与模型注册（2026-12-07 扩展）

`train_distill.py` 默认仍只落文件；加 `--track` 记训练 run，加 `--register` 同时登记
模型版本（隐含 `--track`）。训练 run 在实验 `careeros-training`，评估 run 仍在
`careeros-evaluation`——两者指标口径不同，混在一起按指标筛 run 会把"输出分布"和
"测试集 Hit@5"混为一谈。

| 类别 | 键（节选） |
|---|---|
| param | `seed` / `per_occupation` / `split_ratios` / `k_options` / `config_fingerprint` / `dataset_version` / 三表 sha256 |
| metric | `test_top1_agreement` / `test_hit_at_5` / `test_mrr` / `test_ndcg_at_5` / 决策树对照 / 两条基线 / 验证集各 K 的 Hit |
| artifact | `model/`（sklearn Pipeline）、`reports/`、`bundle/`（含 `bundle_meta.json`） |
| 注册表 | 新版本打 `challenger` 别名；`bundle_meta.json` 写回 `registry`（run_id / version / alias / tracking_uri） |

`--register` 不会自动移动 `champion`：晋升必须显式跑 `promote_model.py` 过门禁
（规则与回滚见 `docs/mlops.md` §4–§5）。MLflow 2.x 用 `artifact_path="model"`，
3.x 用 `name="model"`，`_log_sklearn_model` 按主版本分支。

## 4. 给 `evaluation.py` 的接入方式（M2）

标注集有了以后，`evaluation.py` 里只需要三行：

```python
from packages.training.tracking import log_evaluation_run

run_id = log_evaluation_run(
    params={"model_version": MODEL_VERSION, "diversity_theta": DIVERSITY_THETA,
            "im_min_threshold": 3.0, "dataset_version": manifest["version"]},
    metrics={"hit_at_5": hit5, "mrr": mrr, "top1": top1},
    run_name="eval-20cases",
)
```

实现细节（踩过才知道的）：

- **param 一律按字符串存**，读回来 `'0.8'` 不是 `0.8`；metric 才是数值。做比较时自己 `float()`。
- **tracking URI 必须是绝对路径**（`resolve_tracking_uri()` 已经处理好）。相对的 sqlite 路径按**当前工作目录**展开，从 `backend/` 起和从仓库根起会落到两个不同的库，症状是"我刚记的 run 不见了"。
- **artifact_location 在建实验时就钉死**在 `backend/.mlflow/artifacts`。不钉的话默认按建实验时的工作目录算成 `mlruns/<id>`，会在仓库里长出一个谁都不敢删的目录。
- **不写 artifact 也能用**：本项目的 run 只记 params/metrics，没有模型文件要存。

## 5. 边界与待办

- 评估指标已由 `evaluation.py` + 20 例弱标注集落地；第 4 节保留为接入痕迹。
- CI：`.github/workflows/ci.yml` 只装 `requirements.txt`，所以 `test_mlflow_tracking.py` 与
  `test_model_registry.py` 里依赖 mlflow 的用例在质量门里 skip；MLOps 流水线由
  `.github/workflows/mlops.yml` 单独装 mlflow 跑。本地装齐 `requirements-dev` 后这些用例会真跑。
- `backend/.mlflow/` 与仓库根的 `mlruns/` 都已进 `.gitignore`，属本地实验目录，不入库。
- 答辩口径：不能说"我们用 MLflow 做了线上模型追踪"，准确说法是"**离线评估/训练的模型谱系
  可追溯到 run，注册表有 challenger/champion 门禁**，服务侧不接追踪、仍读文件包"。
