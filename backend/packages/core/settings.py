#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @File       : settings.py
# @Path       : backend/packages/core/settings.py
# @Project    : CareerOS
# @Author     : 2428324206代旭
# @Date       : 2026-12-01 09:40:00
# @Version    : v1.0.0
"""项目配置系统：环境变量与数据路径的唯一入口（ADR-011 复审条件③）。

改动前是什么样
--------------
backend 里有 4 处各自用 ``Path(__file__).resolve().parents[N] / "data"`` 推数据目录：
knowledge.py、routers/health.py、routers/occupations.py、training/matcher.py。
4 份算出来其实是同一个目录，但谁都不认识别人那一份：换目录布局、做镜像、从别的
工作目录启动，就得改 4 个地方，漏一个的表现是"某个接口读不到数据、其它接口正常"。
架构测试当初把这 4 处登记成基线放行，写明的复审条件就是"数据入口收敛完成后删除"
（ADR-011 复审条件③），本模块就是来兑现这一条的。

现在：路径只在 Settings 里算一次，其余模块一律 get_settings()，
架构测试 baseline.py 里对应的 4 条放行项已删除（只剩本文件这 1 处）。

为什么用 pydantic-settings，而不是自己读 os.environ
--------------------------------------------------
1. 类型转换和默认值交给 pydantic：data_dir 取出来就是 Path，调用点不用再包 Path()；
2. 字段声明本身就是文档，.env.example 与代码不会各写一套、写着写着就不一致；
3. 配错要在启动时炸掉，而不是跑到某个请求才 KeyError（这正是"环境配置"要解决的问题）。

为什么"键拼错就起不来"要自己写一段检查
--------------------------------------
pydantic-settings 的 extra="forbid" 只拦构造函数多传的参数，**不拦环境变量**：
环境里多一个 CAREEROS_DATA_DRI，它根本不看，服务照常起、路径照旧吃默认值。
实测（2026-12-01，pydantic-settings 2.16.3）：写在 .env 里的未知键同样被静默忽略。
"写了但没生效"比报错难查得多，跟 LOG_LEVEL 曾经被写死是同一类问题，
所以这里显式扫一遍本前缀，认不出来的键直接抛，并给出最接近的正确写法。

用法
----
    from packages.core.settings import get_settings
    settings = get_settings()
    settings.data_dir        # backend/data
    settings.processed_dir   # backend/data/processed
    settings.predictions_path  # backend/predictions.jsonl

配错的三种表现（都是启动即失败，不会带病运行）：
    CAREEROS_DATA_DRI=/tmp/d   -> ValueError，提示"是不是想写 CAREEROS_DATA_DIR"
    CAREEROS_LOG_LEVEL=DEBUG   -> 合法（与老键 LOG_LEVEL 等价，两个都认）
    LOG_LEVEL=INFOO            -> 不报错，回落 INFO + 一条 warning（见 logging_conf.py）
"""

from __future__ import annotations

import difflib
import os
from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# core/settings.py -> parents[0]=core [1]=packages [2]=backend
#
# 全仓唯一一处数据目录推算。之所以按文件位置算而不是读当前工作目录：
# `uvicorn packages.service.main:app` 在 backend/ 下起、在仓库根起、在镜像的
# /app 下起，工作目录不同但文件位置固定，按 __file__ 推才能都定位得到。
BACKEND_DIR = Path(__file__).resolve().parents[2]

# 环境变量前缀。用 CAREEROS_ 而不是裸名字（DATA_DIR / MODEL_VERSION 这种），
# 避免和同机其它服务的变量撞车——这台机器上跑两个项目时，裸 DATA_DIR 一定出事。
ENV_PREFIX = "CAREEROS_"

# backend/.env（已进 .gitignore，不入库；模板是同目录的 .env.example）
ENV_FILE = BACKEND_DIR / ".env"


class Settings(BaseSettings):
    """全部可配置项。加字段时同步改 backend/.env.example，否则等于藏了一个暗开关。"""

    model_config = SettingsConfigDict(
        env_prefix=ENV_PREFIX,
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="forbid",
        frozen=True,
    )

    # 日志级别。老键 LOG_LEVEL 必须继续认：docker-compose.yml 的 environment 段和
    # api_spec §2.1 的实测记录都按这个名字写，改名等于把容器里的开关改成摆设。
    # 新键 CAREEROS_LOG_LEVEL 给统一前缀用，两个都接受（AliasChoices 按顺序取）。
    #
    # 这里的类型故意是宽松的 str 而不是 Literal[LEVEL]：级别写错时服务不该起不来。
    # 合法级别判断留在 logging_conf.configure_logging（回落 INFO + warning），
    # 这是 api_spec 已写明的行为，改在这里会让"错一个字母整个服务 500"。
    log_level: str = Field(
        default="INFO",
        validation_alias=AliasChoices("LOG_LEVEL", f"{ENV_PREFIX}LOG_LEVEL"),
    )

    # 数据目录。默认就按文件位置推，正常情况不需要配；
    # 留这个可写项是给测试（临时目录）和以后的镜像/挂载目录用的。
    data_dir: Path = BACKEND_DIR / "data"

    # 预测记录路径。默认 backend/predictions.jsonl；容器里把卷挂到
    # /app/backend/predictions 后，用 CAREEROS_PREDICTIONS_FILE 指到卷内，
    # 容器重建才不会丢监控数据（见 docker-compose.yml 的 api.volumes）。
    predictions_file: Path | None = None

    # MLflow tracking URI。默认 None = 本地 SQLite（backend/.mlflow/mlflow.db）。
    # 平台化部署时指向 http://mlflow:5000；也兼容 MLflow 自己的标准键
    # MLFLOW_TRACKING_URI（不带 CAREEROS_ 前缀），两者按顺序取。
    mlflow_tracking_uri: str | None = Field(
        default=None,
        validation_alias=AliasChoices(f"{ENV_PREFIX}MLFLOW_TRACKING_URI", "MLFLOW_TRACKING_URI"),
    )

    @property
    def processed_dir(self) -> Path:
        """三张冻结表所在目录（occupations / skills / occupation_skills）。"""
        return self.data_dir / "processed"

    @property
    def reference_dir(self) -> Path:
        """中文名映射等参考表目录。"""
        return self.data_dir / "reference"

    @property
    def predictions_path(self) -> Path:
        """预测记录 JSONL：默认与 data/ 同级放在 backend/ 下。

        显式配置了 predictions_file 时以它为准（容器挂卷、测试临时目录）。
        未配置时保持历史默认：backend/predictions.jsonl（运行时产物，不入库）。
        """
        if self.predictions_file is not None:
            return self.predictions_file
        return self.data_dir.parent / "predictions.jsonl"

    @property
    def mlflow_dir(self) -> Path:
        """MLflow 本地实验目录（离线评估用，服务侧不接）。

        为什么目录名以点开头（`.mlflow` 而不是 `mlflow`）：
            它位于 backend/ 下，而 backend/ 经常被加进 PYTHONPATH（scripts/ci.py 与
            CI 都这么做）。此时一个叫 `mlflow` 的目录会作为**命名空间包**抢先命中
            `import mlflow`，把真的 mlflow 包遮住——症状是
            `AttributeError: module 'mlflow' has no attribute 'set_tracking_uri'`。
            2026-12-01 实测踩到过。点开头的目录不是合法模块名，从根上避开这个坑。
        """
        return self.data_dir.parent / ".mlflow"

    @model_validator(mode="after")
    def _reject_unknown_keys(self) -> Settings:
        """认出本前缀下拼错的键。pydantic-settings 自己不管这件事，见模块 docstring。"""
        unknown = unknown_env_keys()
        if not unknown:
            return self
        details = "；".join(f"{key}（是不是想写 {suggestion}？）" if suggestion else key for key, suggestion in unknown)
        raise ValueError(
            f"发现无法识别的配置键：{details}。合法键见 backend/.env.example；前缀 {ENV_PREFIX} 之外的变量不受影响。"
        )


def known_env_keys() -> set[str]:
    """由字段声明反推合法环境变量名，避免手写一份清单与字段脱节。

    每个字段有两种合法写法：带前缀的 ``CAREEROS_<字段名大写>``，以及显式
    validation_alias 里写的那几个（如老键 LOG_LEVEL 不带前缀）。
    """
    keys: set[str] = set()
    for name, info in Settings.model_fields.items():
        keys.add(f"{ENV_PREFIX}{name.upper()}")
        alias = info.validation_alias
        if isinstance(alias, str):
            keys.add(alias)
        elif isinstance(alias, AliasChoices):
            keys.update(choice for choice in alias.choices if isinstance(choice, str))
    return keys


def _dotenv_keys() -> set[str]:
    """只抽 .env 的键名，不做值解析（值由 pydantic-settings 自己读）。

    支持 ``export KEY=VALUE`` 写法——有人习惯从 shell 里复制粘贴过来。
    """
    if not ENV_FILE.is_file():
        return set()
    keys: set[str] = set()
    for raw_line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key = line.removeprefix("export ").split("=", 1)[0].strip()
        if key:
            keys.add(key)
    return keys


def unknown_env_keys() -> list[tuple[str, str]]:
    """没被任何字段认领的键：[(错的键, 最接近的合法键或空串)]。

    只看本前缀的变量——LOG_LEVEL 这类不带前缀的键由 AliasChoices 认领，
    不在这里扫描，也不该因为环境里有无关变量就启动失败。
    """
    known = known_env_keys()
    candidates = {key for key in os.environ if key.startswith(ENV_PREFIX)}
    candidates |= {key for key in _dotenv_keys() if key.startswith(ENV_PREFIX)}
    unknown: list[tuple[str, str]] = []
    for key in sorted(candidates - known):
        matches = difflib.get_close_matches(key, sorted(known), n=1)
        unknown.append((key, matches[0] if matches else ""))
    return unknown


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """进程内单例。配置只在启动时读一次，运行期改环境变量不生效——要看效果就重启。"""
    return Settings()


def reload_settings() -> Settings:
    """丢弃缓存后重读环境。给测试和离线脚本用（测试里换 CAREEROS_DATA_DIR 必须调它）。"""
    get_settings.cache_clear()
    return get_settings()
