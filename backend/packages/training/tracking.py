#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @File       : tracking.py
# @Path       : backend/packages/training/tracking.py
# @Project    : CareerOS
# @Author     : 2428324206代旭
# @Date       : 2026-12-01 10:50:00
# @Version    : v1.0.0
"""MLflow 追踪适配：只在**离线评估**里记 run，服务侧不接（加分项四）。

为什么不把 MLflow 接进 FastAPI
------------------------------
1. 服务侧记 run 要带 mlflow 运行时依赖（它自己拖着 sqlalchemy / alembic 一串），
   镜像体积和启动时间都涨，换来的只是"每次线上推荐多一条实验记录"；
2. 真正要回答的问题是"这个 model_version 是哪次评估出来的、指标多少"——那是离线
   跑出来的，一次评估一个 run 就够，线上每次请求再记一遍属于重复；
3. 代价是双向的：服务侧一旦 import mlflow，跑单测都得多装一个包，CI 也变慢。
所以服务侧只吐 model_version 字符串（已在推荐响应里），要反查就按这个字符串搜 run。
log_evaluation_run 默认把 model_version 记成 param，就是这个用途。

为什么 mlflow 延迟导入
----------------------
mlflow 只装在开发/实验环境（backend/requirements-dev.txt），生产镜像按
requirements.txt 装、根本没有它。模块顶层 import 会让 `import packages.training`
在镜像里直接 ImportError —— 整站挂掉，只为了一个实验追踪功能。
所以 import 放在函数内部：平时不起作用，真调用时若没装，报错信息直接告诉你装哪个文件。

为什么用 sqlite 而不是默认的 ./mlruns 文件存储
----------------------------------------------
MLflow 3 已把 file store 标为不推荐（并发写会坏、某些命令报错信息难懂）。
sqlite 是单文件、零配置、`mlflow ui` 直接能看，本地实验完全够用。
位置固定 backend/.mlflow/mlflow.db（.gitignore 已预留 backend/.mlflow/，
它是本地实验目录，不入库）。

对外入口
--------
log_evaluation_run(params, metrics, run_name=None) -> str
    记一个 run，返回 run_id。参数里应有 MODEL_VERSION / DIVERSITY_THETA /
    IM 阈值 / 数据 manifest 版本与三表 sha256，指标里应有 Hit@5 / MRR / Top-1。
list_runs() -> list[dict]
    读回本实验的所有 run（冒烟脚本与 `mlflow ui` 用的是同一份数据）。
"""

from __future__ import annotations

import importlib.util
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..core.settings import get_settings

logger = logging.getLogger(__name__)

EXPERIMENT_NAME = "careeros-evaluation"
#: 训练 run 单独一个实验：评估 run 的指标是「输出分布」，训练 run 的指标是
#: 「测试集 Hit@5/MRR」；混在一个实验里按指标筛 run 会把两种口径混为一谈。
TRAINING_EXPERIMENT_NAME = "careeros-training"

#: 服务侧只吐 model_version，不 import mlflow；注册表里的模型名与 bundle meta 一致。
DEFAULT_REGISTRY_MODEL = "careeros-matcher-distill"
DEFAULT_CHALLENGER_ALIAS = "challenger"

# 装 mlflow 的那份清单（错误信息里指路用，别让人去翻 requirements.txt 找不到）
INSTALL_HINT = "pip install -r backend/requirements-dev.txt"


def mlflow_available() -> bool:
    """mlflow 是否可用。测试用它决定 skip，而不是靠 try/except 吞 ImportError。"""
    return importlib.util.find_spec("mlflow") is not None


def _import_mlflow() -> Any:
    """延迟导入 mlflow，缺包时给一条能照做的错误信息。"""
    try:
        import mlflow
    except ModuleNotFoundError as exc:  # pragma: no cover - 环境缺包才触发
        raise RuntimeError(
            f"未安装 mlflow，离线评估的 run 记不了。安装：{INSTALL_HINT}（生产镜像不需要它，所以它在开发依赖里）"
        ) from exc
    return mlflow


def resolve_tracking_uri(override: str | None = None) -> str:
    """tracking URI：显式参数 > 环境配置 > 本地 SQLite。

    本地 SQLite 默认落在 backend/.mlflow/mlflow.db（必须是绝对路径）。
    平台化部署时把 CAREEROS_MLFLOW_TRACKING_URI（或标准键 MLFLOW_TRACKING_URI）
    指向 http://mlflow:5000；此时不再创建本地实验目录。

    相对路径在 mlflow 里按当前工作目录展开：从 backend/ 起和从仓库根起会落到
    两个不同的库，症状是"我刚记的 run 不见了"。绝对路径是这条的唯一解。
    """
    if override:
        return override
    configured = get_settings().mlflow_tracking_uri
    if configured:
        return configured
    directory = get_settings().mlflow_dir
    directory.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{(directory / 'mlflow.db').as_posix()}"


def _is_local_uri(uri: str) -> bool:
    """本地文件型 backend 才需要/才能指定 artifact_location；HTTP 由服务端管。"""
    return uri.startswith(("sqlite:///", "file:"))


def _artifact_dir(experiment: str, tracking_uri: str) -> Path | None:
    """本地 artifact 目录；配置成远程 tracking 时返回 None。

    不钉 artifact_location 的后果（2026-12-01 实测踩到）：实验的 artifact_location
    默认按**创建时的工作目录**算成 `mlruns/<id>`，于是在仓库根跑一次就在仓库根留下
    一个 mlruns/ 目录，在 backend/ 下跑又在 backend/ 留一个。两个目录都不入库、
    都长得像"我的实验数据"，下一个人根本分不清哪个是真的。
    """
    if not _is_local_uri(tracking_uri):
        return None
    if tracking_uri.startswith("sqlite:///"):
        database = Path(tracking_uri.removeprefix("sqlite:///"))
        directory = database.parent / "artifacts" / experiment
    else:
        directory = get_settings().mlflow_dir / "artifacts" / experiment
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _ensure_experiment(mlflow: Any, name: str, artifact_dir: Path | None) -> None:
    """建实验时按需钉死 artifact_location；远程 tracking 交给服务端默认根。"""
    if mlflow.get_experiment_by_name(name) is None:
        if artifact_dir is not None:
            mlflow.create_experiment(name, artifact_location=artifact_dir.as_uri())
        else:
            mlflow.create_experiment(name)
    mlflow.set_experiment(name)


def _as_param(value: Any) -> str | int | float | bool:
    """把参数值收敛成 mlflow 接受的四类标量。

    None 记成空串：mlflow 的 param 不接受 None，直接跳过又会造成"参数少了一个"
    却没有任何提示。Path 转 posix 字符串（Windows 的反斜杠进 mlflow 会变成转义）；
    dict / list 折成 JSON 字符串——数据 manifest 的 sha256 三件套就是一个 dict。
    """
    if value is None:
        return ""
    if isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Path):
        return value.as_posix()
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def log_evaluation_run(
    params: dict[str, Any],
    metrics: dict[str, float],
    run_name: str | None = None,
    tracking_uri: str | None = None,
) -> str:
    """记一次评估 run，返回 run_id。参数与指标都原样入库，不做任何"美化"。

    参数里放"这次跑的是哪套配置和哪份数据"，指标里放"结果是多少"：
    参数不同、指标才能比较；参数没记全，两个 run 的数字放一起也是白搭。
    """
    mlflow = _import_mlflow()
    uri = resolve_tracking_uri(tracking_uri)
    mlflow.set_tracking_uri(uri)
    _ensure_experiment(mlflow, EXPERIMENT_NAME, _artifact_dir(EXPERIMENT_NAME, uri))

    with mlflow.start_run(run_name=run_name) as run:
        mlflow.log_params({key: _as_param(value) for key, value in params.items()})
        mlflow.log_metrics({key: float(value) for key, value in metrics.items()})
        run_id: str = run.info.run_id

    logger.info("MLflow run 已记录：%s（实验 %s）", run_id, EXPERIMENT_NAME)
    return run_id


def list_runs(tracking_uri: str | None = None) -> list[dict]:
    """读回本实验的全部 run（按开始时间倒序），供冒烟脚本打印与核对。"""
    mlflow = _import_mlflow()
    mlflow.set_tracking_uri(resolve_tracking_uri(tracking_uri))
    # 全新机器上库是空的、实验还不存在：此时 search_runs 会抛 MlflowException。
    # 回读一个"还没有 run"的实验应该返回空列表，而不是让调用方去 catch。
    if mlflow.get_experiment_by_name(EXPERIMENT_NAME) is None:
        return []
    frame = mlflow.search_runs(experiment_names=[EXPERIMENT_NAME], order_by=["start_time DESC"])
    # to_dict("records") 而不是返回 DataFrame：本模块不想在调用方暴露 pandas 依赖
    return frame.to_dict("records")


def _log_sklearn_model(mlflow: Any, model: Any, input_example: Any, signature: Any) -> Any:
    """按 MLflow 主版本选择 artifact_path / name，兼容 2.x 与 3.x。"""
    import mlflow.sklearn as mlflow_sklearn

    kwargs: dict[str, Any] = {"signature": signature, "input_example": input_example}
    try:
        major = int(str(mlflow.__version__).split(".", 1)[0])
    except (AttributeError, ValueError):
        major = 2
    if major >= 3:
        return mlflow_sklearn.log_model(model, name="model", **kwargs)
    return mlflow_sklearn.log_model(model, artifact_path="model", **kwargs)


def _register_model(
    mlflow: Any,
    *,
    model_uri: str,
    model_name: str,
    alias: str | None,
    meta: dict[str, Any],
) -> str:
    """把 run 里的模型登记成新版本，并打上 challenger 别名（不自动动 champion）。"""
    from mlflow.tracking import MlflowClient

    model_version = mlflow.register_model(model_uri, model_name, await_registration_for=60)
    version = str(model_version.version)
    client = MlflowClient()
    data_fingerprint = meta.get("data_fingerprint") or {}
    tags = {
        "careeros.bundle_version": str(meta.get("model_version", "")),
        "careeros.label_source": str(meta.get("label_source", "")),
        "careeros.config_fingerprint": str(meta.get("config_fingerprint", "")),
        "careeros.data_manifest": str(data_fingerprint.get("manifest_version", "")),
        "careeros.registered_by": os.environ.get("GITHUB_ACTOR", "local"),
    }
    for key, value in tags.items():
        client.set_model_version_tag(model_name, version, key, value)
    if alias:
        client.set_registered_model_alias(model_name, alias, version)
    return version


def _log_directory(mlflow: Any, directory: Path, artifact_path: str) -> None:
    """把目录原样记成 run artifact；目录不存在时跳过（例如没跑 --explain）。"""
    if Path(directory).is_dir():
        mlflow.log_artifacts(str(directory), artifact_path=artifact_path)


def log_training_run(
    *,
    model: Any,
    meta: dict[str, Any],
    bundle_dir: Path,
    reports_dir: Path,
    params: dict[str, Any],
    metrics: dict[str, float],
    input_example: Any = None,
    model_name: str = DEFAULT_REGISTRY_MODEL,
    register: bool = False,
    alias: str | None = DEFAULT_CHALLENGER_ALIAS,
    run_name: str | None = None,
    tracking_uri: str | None = None,
) -> dict[str, Any]:
    """记录一次训练 run；register=True 时同步登记模型版本。

    为什么默认不注册：`train_distill.py` 的默认路径必须保持逐字节确定（e2e 测试锁了
    报告确定性），注册会写入 run_id/时间戳，不能默认发生。平台流水线显式传
    ``--register``，本地训练默认仍是"只落文件"。

    写入顺序是刻意的：
        1. 先开 run，拿到 run_id；
        2. log model / register，拿到注册版本号；
        3. 把 run_id + 版本号写进本地 bundle_meta.json；
        4. 最后把 reports/ 与 bundle/ 记成 artifact。
    这样下载下来的 bundle_meta.json 自带完整谱系，而不是"注册完再补一个 run_id"。

    Returns:
        {"run_id": ..., "model_uri": ..., "registry": {...}}；registry 同时写回 meta。
    """
    mlflow = _import_mlflow()
    uri = resolve_tracking_uri(tracking_uri)
    mlflow.set_tracking_uri(uri)
    _ensure_experiment(mlflow, TRAINING_EXPERIMENT_NAME, _artifact_dir(TRAINING_EXPERIMENT_NAME, uri))

    tags = {
        "model.name": model_name,
        "model.version": str(meta.get("model_version", "")),
        "label.source": str(meta.get("label_source", "")),
        "dataset.manifest_version": str((meta.get("data_fingerprint") or {}).get("manifest_version", "")),
        "config.fingerprint": str(meta.get("config_fingerprint", "")),
    }
    if os.environ.get("GITHUB_SHA"):
        tags["git.commit"] = os.environ["GITHUB_SHA"]

    signature = None
    if input_example is not None:
        try:
            from mlflow.models import infer_signature

            signature = infer_signature(input_example, model.predict(input_example))
        except Exception as exc:  # 签名是锦上添花，不能挡住训练产物落库
            logger.warning("MLflow 输入/输出签名推断失败，继续记录模型：%s", exc)

    with mlflow.start_run(run_name=run_name or f"train-{model_name}", tags=tags) as run:
        run_id: str = run.info.run_id
        mlflow.log_params({key: _as_param(value) for key, value in params.items()})
        mlflow.log_metrics({key: float(value) for key, value in metrics.items()})
        model_info = _log_sklearn_model(mlflow, model, input_example, signature)

        version = None
        if register:
            version = _register_model(
                mlflow,
                model_uri=model_info.model_uri,
                model_name=model_name,
                alias=alias,
                meta=meta,
            )

        registry = {
            "tracking_uri": uri,
            "experiment": TRAINING_EXPERIMENT_NAME,
            "run_id": run_id,
            "model_name": model_name,
            "version": version,
            "alias": alias if version else None,
            "registered_at": datetime.now(timezone.utc).isoformat(),
        }
        meta["registry"] = registry
        (Path(bundle_dir) / "bundle_meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        _log_directory(mlflow, Path(reports_dir), "reports")
        _log_directory(mlflow, Path(bundle_dir), "bundle")

    logger.info("MLflow 训练 run：%s（注册版本 %s，实验 %s）", run_id, version or "未注册", TRAINING_EXPERIMENT_NAME)
    return {"run_id": run_id, "model_uri": model_info.model_uri, "registry": registry}
