"""算法参数注册表——README 交付物清单里的 `model_config.py`。

为什么要有这个文件
------------------
`matcher.py` 原来把超参直接写在模块顶部（`DIVERSITY_THETA = 0.90` 这类），
调一次参数就得改算法源码，改完还分不清「调参」和「改算法」。
本模块把可调数值收拢成一份**有默认值、有校验、可导出快照**的配置对象，
`matcher.py` 只读不写。

三条硬约束
----------
1. **默认值必须与历史版本逐位相同**。`MatcherConfig()` 的每个默认值都等于
   2026-11-27 版 `matcher.py` 里的硬编码常量，因此不传配置时行为完全不变，
   D4 基线（高分 0.631~0.751 / 低分 0.297~0.383）一分不动。
   这条由 `tests/test_model_config.py::test_defaults_match_matcher_constants` 锁死。
2. **未知键直接报错**。拼错参数名却静默沿用默认值，是调参事故最常见的来源；
   `load()` 遇到不在字段表里的键会抛 ValueError，而不是 warning 后继续。
3. **配置在导入时解析一次**。改配置要重启进程，语义与 `.env` 一致；不做热更新，
   因为热更新意味着同一个进程内先后两次请求可能用不同参数，评估结论就不可复现了。

数据层阈值不在本文件
--------------------
`IM >= 3.0` 的入表阈值在 `backend/scripts/build_dataset.py:58`（`IM_THRESHOLD`），
属于数据构建层：它决定哪些行进 `occupation_skills.csv`，一旦数据集定稿就随快照冻结，
和算法超参不是同一类东西。两侧各自独立定义，避免「一份常量两处引用、改一边忘一边」。
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from types import MappingProxyType
from typing import Any, Final, Mapping

logger = logging.getLogger(__name__)

#: 环境变量：指向一份 JSON 覆盖文件。未设置则只用内置默认值。
CONFIG_ENV_VAR: Final = "CAREEROS_MODEL_CONFIG"


@dataclass(frozen=True, slots=True)
class MatcherConfig:
    """matcher-v1 的全部可调参数。

    字段顺序与 `_PARAM_META` 一致，导出 JSON 时按此顺序落盘，便于人工 diff。
    """

    # ---- 版本 ----
    model_version: str = "matcher-v1"

    # ---- 排序与去重 ----
    top_k_default: int = 5
    diversity_theta: float = 0.90

    # ---- 自评等级合法区间（data_contract §2.2）----
    level_min: int = 0
    level_max: int = 4

    # ---- O*NET IM 归一化区间：w_norm = (IM - min) / (max - min) ----
    importance_min: float = 1.0
    importance_max: float = 5.0

    # ---- IDF 平滑：log((smooth + N) / (smooth + df)) + offset ----
    # smooth 取 1 是标准写法；offset 取 1 保证覆盖全部职业的通用技能权重为 1 而非 0
    idf_smooth: float = 1.0
    idf_offset: float = 1.0

    # ---- 达成度封顶：超过要求不给额外加分，防止「刷级」刷高匹配度 ----
    achievement_cap: float = 1.0

    # ---- 推荐理由的取数规则 ----
    reason_limit: int = 4          # 最多几条理由
    reason_mastered_limit: int = 2  # 其中最多几条「已达标」
    reason_gap_threshold: int = 2   # 缺口达到几级才写进「还差 N 级」

    def validate(self) -> None:
        """参数自洽性检查。越界直接抛 ValueError，不让坏配置带病上线。"""
        if not self.model_version.strip():
            raise ValueError("model_version 不能为空")
        if self.top_k_default <= 0:
            raise ValueError(f"top_k_default 必须为正整数，当前 {self.top_k_default}")
        if not 0.0 <= self.diversity_theta <= 1.0:
            raise ValueError(
                f"diversity_theta 必须在 [0, 1]，当前 {self.diversity_theta}"
                "（取 1.0 即关闭相似去重）"
            )
        if self.level_min >= self.level_max:
            raise ValueError(
                f"level_min({self.level_min}) 必须小于 level_max({self.level_max})"
            )
        if self.importance_min >= self.importance_max:
            raise ValueError(
                f"importance_min({self.importance_min}) 必须小于 "
                f"importance_max({self.importance_max})"
            )
        if self.idf_smooth < 0:
            raise ValueError(f"idf_smooth 不能为负，当前 {self.idf_smooth}")
        if self.achievement_cap <= 0:
            raise ValueError(f"achievement_cap 必须为正，当前 {self.achievement_cap}")
        if self.reason_limit <= 0 or self.reason_mastered_limit < 0:
            raise ValueError("reason_limit 必须为正、reason_mastered_limit 不能为负")

    @property
    def importance_span(self) -> float:
        """归一化分母。单独抽出来，避免调用方各写一遍 `max - min`。"""
        return self.importance_max - self.importance_min

    def importance_norm(self, importance: float) -> float:
        """单点 IM 归一化。向量化路径见 `matcher._prepare`，两者公式必须一致。"""
        return (importance - self.importance_min) / self.importance_span

    def as_dict(self) -> dict[str, Any]:
        """导出为普通 dict，供 JSON 快照与 `docs/interfaces.md` 核对。"""
        return asdict(self)


#: 每个字段的人话说明与契约出处。`parameter_table()` 用它生成可读表格，
#: 也用作 `load()` 的白名单——不在这里的键一律拒绝。
_PARAM_META: Final[Mapping[str, tuple[str, str]]] = MappingProxyType(
    {
        "model_version": ("模型版本号", "写入 RecommendResponse.model_version"),
        "top_k_default": ("默认返回条数", "api_spec §4 top_k 缺省值"),
        "diversity_theta": ("相似职业去重阈值（Jaccard）", "ADR-008 / matcher.py 去重"),
        "level_min": ("自评等级下限", "data_contract §2.2"),
        "level_max": ("自评等级上限", "data_contract §2.2"),
        "importance_min": ("IM 归一化下界（O*NET 原始尺度）", "data_contract §2.3"),
        "importance_max": ("IM 归一化上界（O*NET 原始尺度）", "data_contract §2.3"),
        "idf_smooth": ("IDF 平滑系数", "matcher.py 权重公式"),
        "idf_offset": ("IDF 偏移，保证通用技能权重非负", "matcher.py 权重公式"),
        "achievement_cap": ("达成度封顶", "matcher.py _achievement"),
        "reason_limit": ("推荐理由条数上限", "api_spec §4 recommendation_reasons"),
        "reason_mastered_limit": ("理由中「已达标」条数上限", "matcher.py _build_reasons"),
        "reason_gap_threshold": ("写入「还差 N 级」的最小缺口", "matcher.py _build_reasons"),
    }
)

#: 字段名白名单，`load()` 用它挡拼写错误。
PARAM_NAMES: Final[tuple[str, ...]] = tuple(field.name for field in fields(MatcherConfig))


def _coerce(name: str, raw: Any) -> Any:
    """按默认值的类型转换，并拒绝 bool 混进数值。

    JSON 的 `true` 在 Python 里是 `int` 的子类（`True == 1`），不挡住就会让
    `top_k_default: true` 静默变成 1，这类事故查起来极难。
    """
    default = getattr(MatcherConfig(), name)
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
    if isinstance(default, str):
        return str(raw)
    return raw


def load(path: str | Path | None = None) -> MatcherConfig:
    """读取 JSON 覆盖文件，与默认值合并后返回新配置。

    Args:
        path: JSON 文件路径。None 时读环境变量 `CAREEROS_MODEL_CONFIG`；
            两者都没有则直接返回默认配置。

    Raises:
        ValueError: 文件里出现未知参数名，或数值不在合法区间。
        FileNotFoundError: 显式传入的路径不存在（区别于「没配」，这是配置事故）。
    """
    env_path = os.environ.get(CONFIG_ENV_VAR)
    target = Path(path) if path is not None else (Path(env_path) if env_path else None)

    base = MatcherConfig()
    if target is None:
        return base

    if not target.exists():
        if path is not None:
            raise FileNotFoundError(f"配置文件不存在：{target}")
        logger.warning("环境变量 %s 指向的文件不存在，回退默认参数：%s", CONFIG_ENV_VAR, target)
        return base

    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"配置文件顶层必须是对象，实际是 {type(raw).__name__}")

    unknown = sorted(set(raw) - set(PARAM_NAMES))
    if unknown:
        raise ValueError(
            f"配置文件含未知参数 {unknown}；可用参数为 {list(PARAM_NAMES)}"
        )

    merged = {**asdict(base), **{k: _coerce(k, v) for k, v in raw.items()}}
    config = MatcherConfig(**merged)
    config.validate()
    logger.info("已从 %s 覆盖模型参数：%s", target, sorted(raw))
    return config


def parameter_table(config: MatcherConfig | None = None) -> list[dict[str, Any]]:
    """生成 `[{name, value, type, desc, contract}]`，供文档与答辩展示。"""
    current = config or ACTIVE_CONFIG
    rows: list[dict[str, Any]] = []
    for name in PARAM_NAMES:
        desc, contract = _PARAM_META[name]
        value = getattr(current, name)
        rows.append(
            {
                "name": name,
                "value": value,
                "type": type(value).__name__,
                "desc": desc,
                "contract": contract,
            }
        )
    return rows


def dump(config: MatcherConfig | None = None) -> str:
    """序列化为稳定格式的 JSON（字段顺序固定，便于纳入版本管理与人工 diff）。"""
    return json.dumps((config or ACTIVE_CONFIG).as_dict(), ensure_ascii=False, indent=2)


#: 进程级生效配置。导入时解析一次，`matcher.py` 直接引用它的字段。
ACTIVE_CONFIG: Final[MatcherConfig] = load()
ACTIVE_CONFIG.validate()
