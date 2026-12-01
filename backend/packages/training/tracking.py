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
位置固定 backend/mlflow/mlflow.db（.gitignore 第 19 行已预留 backend/mlflow/，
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
from pathlib import Path
from typing import Any

from ..core.settings import get_settings

logger = logging.getLogger(__name__)

EXPERIMENT_NAME = "careeros-evaluation"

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
            f"未安装 mlflow，离线评估的 run 记不了。安装：{INSTALL_HINT}"
            "（生产镜像不需要它，所以它在开发依赖里）"
        ) from exc
    return mlflow


def resolve_tracking_uri() -> str:
    """tracking URI：backend/mlflow/mlflow.db（绝对路径）。

    必须是绝对路径：mlflow 对相对的 sqlite 路径按**当前工作目录**展开，
    从 backend/ 起和从仓库根起会落到两个不同的库里，run 看起来"凭空消失"。
    """
    directory = get_settings().mlflow_dir
    directory.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{(directory / 'mlflow.db').as_posix()}"


def _ensure_experiment(mlflow: Any) -> None:
    """建实验时就把 artifact_location 钉在 backend/mlflow/artifacts 下。

    不钉的后果（2026-12-01 实测踩到）：实验的 artifact_location 默认按**创建时的
    工作目录**算成 `mlruns/<id>`，于是在仓库根跑一次就在仓库根留下一个 mlruns/ 目录，
    在 backend/ 下跑又在 backend/ 留一个。两个目录都不入库、都长得像"我的实验数据"，
    下一个人根本分不清哪个是真的。钉成绝对位置以后，跑在哪儿都不会再生出新目录。
    """
    artifacts = get_settings().mlflow_dir / "artifacts"
    artifacts.mkdir(parents=True, exist_ok=True)
    if mlflow.get_experiment_by_name(EXPERIMENT_NAME) is None:
        mlflow.create_experiment(EXPERIMENT_NAME, artifact_location=artifacts.as_uri())
    mlflow.set_experiment(EXPERIMENT_NAME)


def _as_param(value: Any) -> str | int | float | bool:
    """把参数值收敛成 mlflow 接受的四类标量。

    Path 转 posix 字符串（Windows 的反斜杠进 mlflow 会变成转义）；
    dict / list 折成 JSON 字符串——数据 manifest 的 sha256 三件套就是一个 dict。
    """
    if isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Path):
        return value.as_posix()
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def log_evaluation_run(
    params: dict[str, Any],
    metrics: dict[str, float],
    run_name: str | None = None,
) -> str:
    """记一次评估 run，返回 run_id。参数与指标都原样入库，不做任何"美化"。

    参数里放"这次跑的是哪套配置和哪份数据"，指标里放"结果是多少"：
    参数不同、指标才能比较；参数没记全，两个 run 的数字放一起也是白搭。
    """
    mlflow = _import_mlflow()
    mlflow.set_tracking_uri(resolve_tracking_uri())
    _ensure_experiment(mlflow)

    with mlflow.start_run(run_name=run_name) as run:
        mlflow.log_params({key: _as_param(value) for key, value in params.items()})
        mlflow.log_metrics({key: float(value) for key, value in metrics.items()})
        run_id: str = run.info.run_id

    logger.info("MLflow run 已记录：%s（实验 %s）", run_id, EXPERIMENT_NAME)
    return run_id


def list_runs() -> list[dict]:
    """读回本实验的全部 run（按开始时间倒序），供冒烟脚本打印与核对。"""
    mlflow = _import_mlflow()
    mlflow.set_tracking_uri(resolve_tracking_uri())
    # 全新机器上库是空的、实验还不存在：此时 search_runs 会抛 MlflowException。
    # 回读一个"还没有 run"的实验应该返回空列表，而不是让调用方去 catch。
    if mlflow.get_experiment_by_name(EXPERIMENT_NAME) is None:
        return []
    frame = mlflow.search_runs(experiment_names=[EXPERIMENT_NAME], order_by=["start_time DESC"])
    # to_dict("records") 而不是返回 DataFrame：本模块不想在调用方暴露 pandas 依赖
    return frame.to_dict("records")
