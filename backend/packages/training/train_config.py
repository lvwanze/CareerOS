"""训练参数注册表——M3「种子与切分比例、配置文件归并」的落点。

为什么要有这个文件
------------------
`train_distill.py` 与 `distill.py` 原来把训练参数直接写在代码里
（`--seed` 默认 42、切分 `(0.7, 0.15, 0.15)`、`max_iter=2000`、`max_depth=12`），
调一次参数要改两处源码，还容易让「报告里记录的值」与「实际跑的值」对不上。
本模块把训练侧可调数值收拢成一份**有默认值、有校验、可被 JSON 覆盖**的配置，
默认文件是 `backend/configs/training.json`（入库，内容与历史常量逐位相同）。

三条硬约束（与 `model_config.py` 同口径）
------------------------------------------
1. **默认值必须与历史版本逐位相同**。`TrainingConfig()` 与
   `backend/configs/training.json` 的每个值都等于 2026-12-02 前的硬编码常量，
   因此不传配置时训练结果、`config_fingerprint` 与入库报告完全一致。
   由 `tests/test_train_config.py` 锁死。
2. **未知键直接报错**。拼错参数名却静默沿用默认值，是调参事故最常见的来源。
3. **配置在导入时解析一次**。改配置文件要重启进程；训练脚本每次启动重新读取，
   同一份配置 + 同一份数据 → 同一份报告。

与 `model_config.py` 的分工
---------------------------
`model_config.py` 管线上 matcher 的**推理**参数（top_k、θ、IDF 等）；
本文件管**离线训练**参数（合成画像生成、切分、模型超参、K 选择规则）。
两类参数的消费者不同，分开注册，避免一次改动同时影响线上排序与训练复现。
"""

from __future__ import annotations

import json
import logging
import math
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any, Final

from packages.core.settings import BACKEND_DIR

logger = logging.getLogger(__name__)

#: 环境变量：指向一份 JSON 覆盖文件；未设置时读 DEFAULT_CONFIG_PATH。
CONFIG_ENV_VAR: Final = "CAREEROS_TRAIN_CONFIG"

#: 入库的默认训练配置（字段与 TrainingConfig 一一对应）。
DEFAULT_CONFIG_PATH: Final = BACKEND_DIR / "configs" / "training.json"


@dataclass(frozen=True, slots=True)
class TrainingConfig:
    """蒸馏训练链路的全部可调参数。

    字段顺序与 `DEFAULT_CONFIG_PATH` 的键顺序一致，便于人工 diff。
    """

    # ---- 合成画像生成 ----
    seed: int = 42
    per_occupation: int = 150

    # ---- 分层切分（train / validation / test）----
    split_ratios: tuple[float, float, float] = (0.7, 0.15, 0.15)

    # ---- 决策规则：验证集上选 K ----
    k_options: tuple[int, ...] = (3, 5, 8)
    k_efficiency: float = 0.98

    # ---- 蒸馏模型（LogisticRegression）----
    logistic_max_iter: int = 2000
    logistic_c: float = 1.0

    # ---- 对照模型（决策树，X1）----
    tree_max_depth: int = 12

    def validate(self) -> None:
        """参数自洽性检查。越界直接抛 ValueError，不让坏配置带病训练。"""
        if self.seed < 0:
            raise ValueError(f"seed 必须 ≥ 0，收到 {self.seed}")
        if self.per_occupation < 1:
            raise ValueError(f"per_occupation 必须 ≥ 1，收到 {self.per_occupation}")
        if len(self.split_ratios) != 3:
            raise ValueError(f"split_ratios 必须是 3 个数（train/val/test），收到 {self.split_ratios}")
        if any(ratio <= 0 for ratio in self.split_ratios):
            raise ValueError(f"split_ratios 每项必须 > 0，收到 {self.split_ratios}")
        if not math.isclose(sum(self.split_ratios), 1.0, abs_tol=1e-9):
            raise ValueError(f"split_ratios 之和必须为 1，收到 {sum(self.split_ratios)}")
        if not self.k_options:
            raise ValueError("k_options 不能为空")
        if any(k < 1 for k in self.k_options):
            raise ValueError(f"k_options 每项必须 ≥ 1，收到 {self.k_options}")
        if len(set(self.k_options)) != len(self.k_options):
            raise ValueError(f"k_options 不能重复，收到 {self.k_options}")
        if not 0 < self.k_efficiency <= 1:
            raise ValueError(f"k_efficiency 必须在 (0, 1] 内，收到 {self.k_efficiency}")
        if self.logistic_max_iter < 1:
            raise ValueError(f"logistic_max_iter 必须 ≥ 1，收到 {self.logistic_max_iter}")
        if self.logistic_c <= 0:
            raise ValueError(f"logistic_c 必须 > 0，收到 {self.logistic_c}")
        if self.tree_max_depth < 1:
            raise ValueError(f"tree_max_depth 必须 ≥ 1，收到 {self.tree_max_depth}")

    def as_dict(self) -> dict[str, Any]:
        """导出 JSON 友好字典（元组转列表），供报告与指纹使用。"""
        raw = asdict(self)
        return {key: list(value) if isinstance(value, tuple) else value for key, value in raw.items()}


PARAM_NAMES: Final[tuple[str, ...]] = tuple(field.name for field in fields(TrainingConfig))


def _coerce(name: str, raw: Any) -> Any:
    """按默认值的类型转换；元组逐项转换，并拒绝 bool 混进数值。"""
    default = getattr(TrainingConfig(), name)
    if isinstance(default, tuple):
        if not isinstance(raw, (list, tuple)):
            raise ValueError(f"参数 {name} 期望数组，收到 {type(raw).__name__}")
        element = default[0]
        if isinstance(element, bool):
            raise ValueError(f"参数 {name} 不接受布尔元素")
        if isinstance(element, int):
            coerced = []
            for item in raw:
                if isinstance(item, bool):
                    raise ValueError(f"参数 {name} 期望整数数组，收到布尔值 {raw!r}")
                if isinstance(item, float) and not float(item).is_integer():
                    raise ValueError(f"参数 {name} 期望整数数组，收到小数 {raw!r}")
                coerced.append(int(item))
            return tuple(coerced)
        if isinstance(element, float):
            for item in raw:
                if isinstance(item, bool):
                    raise ValueError(f"参数 {name} 期望数值数组，收到布尔值 {raw!r}")
            return tuple(float(item) for item in raw)
        return tuple(raw)
    if isinstance(default, bool):
        return bool(raw)
    if isinstance(default, int):
        if isinstance(raw, bool):
            raise ValueError(f"参数 {name} 期望整数，收到布尔值 {raw!r}")
        if isinstance(raw, float) and not float(raw).is_integer():
            raise ValueError(f"参数 {name} 期望整数，收到小数 {raw!r}")
        return int(raw)
    if isinstance(default, float):
        if isinstance(raw, bool):
            raise ValueError(f"参数 {name} 期望数值，收到布尔值 {raw!r}")
        return float(raw)
    return raw


def load(path: str | Path | None = None) -> TrainingConfig:
    """读取 JSON 覆盖文件，与默认值合并后返回新配置。

    Args:
        path: JSON 文件路径。None 时优先读环境变量 `CAREEROS_TRAIN_CONFIG`，
            都没有再读入库的 `backend/configs/training.json`；
            该文件也不存在时回退内置默认值并告警（例如只安装了 packages 的场景）。

    Raises:
        ValueError: 文件里出现未知参数名，或数值不在合法区间。
        FileNotFoundError: 显式传入的路径不存在（区别于「没配」，这是配置事故）。
    """
    env_path = os.environ.get(CONFIG_ENV_VAR)
    if path is not None:
        target = Path(path)
    elif env_path:
        target = Path(env_path)
    else:
        target = DEFAULT_CONFIG_PATH

    if not target.is_file():
        if path is not None:
            raise FileNotFoundError(f"训练配置文件不存在：{target}")
        logger.warning("训练配置文件不存在，回退默认参数：%s", target)
        return TrainingConfig()

    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"训练配置文件顶层必须是对象，实际是 {type(raw).__name__}")

    unknown = sorted(set(raw) - set(PARAM_NAMES))
    if unknown:
        raise ValueError(f"训练配置文件含未知参数 {unknown}；可用参数为 {list(PARAM_NAMES)}")

    merged = {**asdict(TrainingConfig()), **{key: _coerce(key, value) for key, value in raw.items()}}
    config = TrainingConfig(**merged)
    config.validate()
    logger.info("已从 %s 加载训练参数", target)
    return config


#: 进程级生效配置。导入时解析一次；训练脚本直接引用它的字段作为 CLI 默认值。
DEFAULTS: Final[TrainingConfig] = load()
DEFAULTS.validate()
