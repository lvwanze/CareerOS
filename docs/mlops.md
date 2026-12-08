# MLOps 平台化（Registry · 晋升门禁 · 定时流水线）

> 落地日期：2026-12-07｜代码：`backend/packages/training/{tracking,registry}.py`、
> `backend/scripts/{train_distill,promote_model,export_champion,mlops_pipeline,list_models}.py`、
> `docker-compose.mlflow.yml`、`deploy/mlflow/Dockerfile`、`.github/workflows/mlops.yml`
> 关联文档：`docs/mlflow_tracking.md`（追踪适配的由来）、`docs/distill_model_card.md`（模型指标与边界）

## 1. 一句话与边界

**离线治理面平台化：训练 run 可追溯、候选模型必须过门禁才获得 `champion` 别名、champion
可导出成带 sha256 清单的文件包；线上服务仍只读 `backend/models/`，不 import MLflow。**

这条边界是刻意的，不是"还没接完"：

| 做 | 不做 |
|---|---|
| MLflow Tracking（Postgres + artifact 卷） | 不在 FastAPI 服务进程里 import mlflow |
| 训练 run 记录参数/指标/模型/报告/bundle | 不把在线推荐切到蒸馏模型 |
| `challenger → champion` 别名与晋升门禁 | 不在训练结束时自动覆盖 `champion` |
| 导出 champion 文件包 + `export_manifest.json` | 不自动重启或替换线上服务 |
| 每周定时 / 手动触发流水线，失败开 issue | 不把 GitHub Actions 当生产调度器 |

线上推荐仍由 `matcher-v1` 规则引擎提供（`backend/packages/training/matcher.py`），
与服务侧"不接 MLflow"的约束一致；注册表只回答"这个 `model_version` 是哪次训练、
指标多少、谁批准成为 champion、导出物的 sha256 是什么"。

## 2. 组件与数据流

```
GitHub Actions（周一 02:00 UTC / 手动）
        │
        ▼
mlops_pipeline.py
  0 数据指纹预检（sha256 vs manifest.json）
  1 MLflow /health（HTTP 模式才等）
  2 train_distill.py --register
        ├─ 训练 + 报告 + 候选模型包（backend/models_candidate/）
        ├─ MLflow run：params / metrics / model / reports / bundle
        └─ 注册表新版本，打 alias challenger
  3 evaluate_deep.py（切片守门，非零即失败）
  4 promote_model.py（指标门禁；拒绝退出码 2）
  5 export_champion.py（下载 bundle → 校验 → backend/models_champion/）
        │
        ▼
  报告：backend/reports/mlops_pipeline.{json,md}
  制品：candidate / champion / reports（Actions artifact）
```

| 组件 | 位置 | 作用 |
|---|---|---|
| Tracking 适配 | `backend/packages/training/tracking.py` | 评估 run + 训练 run；延迟导入 mlflow |
| 注册表策略 | `backend/packages/training/registry.py` | 纯函数门禁 + `MlflowClient` 读/写别名 |
| 训练入口 | `backend/scripts/train_distill.py` | 默认逐字节确定；`--track/--register` 才碰 MLflow |
| 晋升门禁 | `backend/scripts/promote_model.py` | 比较候选与现役 champion，移动 alias |
| Champion 导出 | `backend/scripts/export_champion.py` | 导出 `model.pkl + bundle_meta.json + export_manifest.json` |
| 只读列表 | `backend/scripts/list_models.py` | 版本 / 别名 / Hit@5 / 状态 |
| 流水线 | `backend/scripts/mlops_pipeline.py` | 串起预检 → 训练 → 深入评估 → 晋升 → 导出 |
| MLflow 平台 | `docker-compose.mlflow.yml` + `deploy/mlflow/Dockerfile` | Postgres 元数据 + artifact 命名卷 |
| 定时 CI | `.github/workflows/mlops.yml` | 定时/手动跑流水线，失败开/更新 issue |

## 3. 本地两种跑法

### 3.1 本地 SQLite（不依赖 Docker）

```bash
# 仓库根目录；mlflow 在 requirements-dev.txt
python -m pip install -r backend/requirements-dev.txt

# 训练 + 记 run + 注册 challenger（产物写 backend/models_candidate/）
python backend/scripts/train_distill.py \
  --register \
  --models-dir backend/models_candidate \
  --tracking-result backend/reports/train_tracking.json

# 看注册表
python backend/scripts/list_models.py

# 门禁预演（不移动别名）
python backend/scripts/promote_model.py --version 1 --dry-run

# 正式晋升 + 导出
python backend/scripts/promote_model.py --version 1
python backend/scripts/export_champion.py --output backend/models_champion
```

默认 tracking URI 是 `backend/.mlflow/mlflow.db`（绝对路径由
`tracking.resolve_tracking_uri()` 解析）；可用 `CAREEROS_MLFLOW_TRACKING_URI` 或
`--tracking-uri` 覆盖。`backend/.mlflow/` 与 `backend/models_candidate/`、
`backend/models_champion/` 均不进 Git。

### 3.2 Docker 化 MLflow（Postgres + artifact 卷）

```bash
docker compose -f docker-compose.mlflow.yml up -d --build
python scripts/wait_for_mlflow.py --url http://127.0.0.1:5000

export CAREEROS_MLFLOW_TRACKING_URI=http://127.0.0.1:5000
python backend/scripts/mlops_pipeline.py --tracking-uri http://127.0.0.1:5000

# UI：http://127.0.0.1:5000
docker compose -f docker-compose.mlflow.yml down      # 保留卷
docker compose -f docker-compose.mlflow.yml down -v   # 连数据一起删，谨慎
```

默认账号 `mlflow/mlflow` 只是本地开发值，正式环境必须用 `.env` / secret 覆盖；
MLflow 自身不带用户体系，公网部署需在前面加认证反向代理。

## 4. 晋升规则（默认值写死在 `registry.py`）

| 条件 | 默认 | 说明 |
|---|---|---|
| 门禁指标 | `hit_at_5` | 训练 run 记成 `test_hit_at_5`；`extract_metric` 兼容两种键 |
| 候选绝对下限 | `0.95` | 低于即拒绝，避免"矮子里拔将军" |
| 相对 champion 允许回退 | `0.01` | 候选不得低于 `champion - 0.01` |
| champion 指标缺失 | 拒绝（fail closed） | 不把"读不到"当成"没退步" |
| `--force` | 人工兜底 | 仍写 `promotion.decision=forced` 与原因，事后可审计 |

默认阈值不是拍脑袋：蒸馏模型测试集 Hit@5 为 `0.9696`（`docs/distill_model_card.md`），
0.95 留出约 2 个百分点的波动空间；0.01 的回退上限与切分比例、测试集规模一起看，
不拿单次小数点变化做文章。

**别名生命周期**：

```
训练完成 ──► vN 打 challenger
                │
                ├─ 门禁拒绝 ──► 保留 challenger，champion 不动；流水线退出码 2
                └─ 门禁通过 ──► vN 打 champion；旧 champion 标记 promotion.status=retired
```

`promote_model.py` 只移动 `champion`，`challenger` 留在最近一次训练版本上，方便回看。
首次晋升没有 champion，只需满足绝对下限。

## 5. 发布与回滚

**发布**：流水线导出 `backend/models_champion/` 后，先核对
`export_manifest.json` 的 `model.pkl` / `bundle_meta.json` sha256，再按发布流程
替换服务读取的 `backend/models/`（或挂载到容器），重启服务。

**回滚**：

```bash
# 把 champion 别名指回已知良好版本
python backend/scripts/promote_model.py --version <good-version> --force

# 或直接导出指定版本，不依赖当前 champion
python backend/scripts/export_champion.py --version <good-version> --output backend/models_rollback
```

回滚同样留下版本标签，不删历史版本；MLflow 的 Postgres 卷与 artifact 卷是回滚所需的最小备份。

## 6. 定时与告警

`.github/workflows/mlops.yml`：

- 触发：`workflow_dispatch` 手动 + 每周一 `02:00 UTC`（`cron: "0 2 * * 1"`）。
- 依赖：`backend/requirements.txt` + `mlflow>=2.14,<4.0`（流水线环境，不进生产镜像）。
- 平台：临时 runner 上 `docker compose -f docker-compose.mlflow.yml up -d --build`。
- 产物：`backend/reports/`、`backend/models_candidate/`、`backend/models_champion/`
  以 Actions artifact 上传（`if: always()`）。
- 失败：打印 MLflow 容器日志；用 `github-script` 开/更新带 `mlops-alert` 标签的 issue；
  同时 GitHub 自身会给仓库管理员发失败通知。
- 收尾：`docker compose ... down -v`（临时 runner，数据不跨 run 保留）。

这不是生产调度器：真正的生产环境应把同样的脚本放进受控调度（Airflow / CronJob），
并把 MLflow 换成带认证与持久备份的服务。

## 7. 复现性与确定性

- `train_distill.py` **默认路径**（不加 `--track/--register`）仍只落
  `backend/reports/` 与 `backend/models/`，固定种子下报告逐字节确定；这是既有 e2e 测试锁定的行为。
- 只有显式 `--track/--register` 才会写 run、时间戳、run_id 到 MLflow 与 `bundle_meta.json`；
  默认训练产物不包含这些非确定字段。
- 流水线把候选写到 `backend/models_candidate/`，**不覆盖**入库的 `backend/models/`。
- `export_champion.py` 先在临时目录下载并 `load_bundle` 校验，再落输出目录，
  避免半成品覆盖旧包；`export_manifest.json` 记录两个文件的 sha256 与字节数。

## 8. 验证状态与已知边界

已本地验证（2026-12-07，Python 3.14.6 / scikit-learn 1.9.1 / mlflow 3.18.0，临时 SQLite）：

- `mlops_pipeline.py --skip-deep-eval` 与完整流水线（bootstrap 50）均 exit 0：
  4200 条合成画像 → 注册 v1（challenger）→ 首次晋升 champion → 导出；
  第二次训练 v2 与 v1 同指标，过门禁后 champion 移到 v2，v1 标记 `promotion.status=retired`。
- 本机测试集 Hit@5 为 **0.9726**（入库报告是另一套固定环境，见 `docs/distill_model_card.md`；
  门禁比较的是注册 run 自身的 `test_hit_at_5`，跨环境绝对值不能直接当回归依据）。
- `promote_model.py --min-metric 0.99` 返回 **exit=2**，champion 别名未移动。
- `export_manifest.json` 的 `model.pkl` / `bundle_meta.json` sha256 与字节数已核对，
  `export_champion.py` 下载后先 `load_bundle` 校验再落盘。
- `backend/tests/test_model_registry.py` 纯策略 7 条 + MLflow 集成 1 条，本机 **8 passed**。

GitHub Actions 实跑（2026-12-08）：

- `mlops.yml` 手动触发 [run 47978243236](https://github.com/lvwanze/CareerOS/actions/runs/47978243236)：
  Docker 构建 Postgres 16 + MLflow 3 成功，`/health` 就绪；bootstrap 300 全链
  `train-register → deep-eval → promote → export` 全部 exit 0，注册 v1（challenger）
  → 晋升 champion → 导出，工件 `mlops-pipeline-47978243236` 上传。
- 同分支首次运行暴露并修复两个平台问题：SQLAlchemy 2.1 的 `postgresql://`
  默认方言改为 psycopg（v3），镜像补 `psycopg[binary]`；`--serve-artifacts` 下
  `--default-artifact-root` 会把 artifact URI 写成容器内绝对路径，客户端在 runner
  写 `/mlflow` 报 Permission denied，改用 `--artifacts-destination`。
- CI 每次 `down -v`，注册表不跨 run 保留；这是流水线验证，不是持久注册表部署。

未本地验证（需环境）：

- **本机仍无 Docker**：本地改 Dockerfile 不能当场复跑，需靠 CI 或具备 Docker 的机器；
  平台构建、`/health` 与全链已由上述 CI run 覆盖。
- **线上服务未接入注册表**：促销/导出是离线动作；把 champion 包替换到服务需要人工发布。
- **MLflow 无认证**：默认 compose 只适合本地/内网；公网部署必须加反向代理与 TLS。
- **artifact 卷未做备份策略**：`down -v` 会删数据；生产需定期备份 Postgres 与卷。

## 9. 一页命令卡

```bash
# 训练 + 注册（本地 SQLite）
python backend/scripts/train_distill.py --register --models-dir backend/models_candidate

# 列表 / 门禁预演 / 晋升 / 导出
python backend/scripts/list_models.py
python backend/scripts/promote_model.py --version 1 --dry-run
python backend/scripts/promote_model.py --version 1
python backend/scripts/export_champion.py --output backend/models_champion

# 全流水线（本地 SQLite 或 HTTP）
python backend/scripts/mlops_pipeline.py
python backend/scripts/mlops_pipeline.py --tracking-uri http://127.0.0.1:5000

# 平台
docker compose -f docker-compose.mlflow.yml up -d --build
python scripts/wait_for_mlflow.py --url http://127.0.0.1:5000
```
