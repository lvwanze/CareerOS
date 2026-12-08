# -*- coding: utf-8 -*-
"""模型注册表的纯策略层与 MLflow 读取小工具（MLOps 平台化）。

这里刻意不 import mlflow：晋升规则是纯函数，测试不需要启动追踪服务器；
真正操作注册表的脚本（scripts/promote_model.py / export_champion.py）才拿
MlflowClient 进来。服务侧依旧不 import 本模块，也不 import mlflow。

为什么不是"训练完自动覆盖 champion"
----------------------------------
线上 matcher-v1 仍由文件包提供服务，注册表是治理面。自动覆盖 alias 会让
"谁把差模型推上线"变成一个无法审计的副作用；平台化后的动作拆成两步：
    训练 → 注册为 challenger → 门禁比较 → 显式 promote → 导出 champion bundle
这样每一次晋升都有 candidate/champion 两组指标与拒绝原因可查。

别名（alias）而不是 stages
--------------------------
MLflow 2.9 起推荐 alias，stages 已进入弃用路径。本项目用：
    challenger  最近一次训练产物，等待评估
    champion    当前被批准可导出的版本
晋升只移动 champion；challenger 保留在候选版本上，便于回看。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

DEFAULT_METRIC = "hit_at_5"
DEFAULT_MIN_METRIC = 0.95
DEFAULT_MAX_REGRESSION = 0.01
CHAMPION_ALIAS = "champion"
CHALLENGER_ALIAS = "challenger"


@dataclass(frozen=True, slots=True)
class PromotionDecision:
    """一次晋升门禁的结论；reasons 为空才允许移动 champion 别名。"""

    promoted: bool
    reasons: tuple[str, ...]
    candidate_metric: float | None
    champion_metric: float | None
    metric: str
    min_metric: float
    max_regression: float

    def as_dict(self) -> dict[str, Any]:
        return {
            "promoted": self.promoted,
            "reasons": list(self.reasons),
            "candidate_metric": self.candidate_metric,
            "champion_metric": self.champion_metric,
            "metric": self.metric,
            "min_metric": self.min_metric,
            "max_regression": self.max_regression,
        }


def extract_metric(metrics: Mapping[str, Any] | None, name: str = DEFAULT_METRIC) -> float | None:
    """从 run.metrics 或 search_runs 的列名里取值。

    训练 run 记的是 ``test_hit_at_5``，search_runs 的 DataFrame 列名是
    ``metrics.test_hit_at_5``；两者都认，省得调用方各写一套键名翻译。
    """
    if not metrics:
        return None
    for key in (name, f"test_{name}", f"metrics.{name}", f"metrics.test_{name}"):
        if key in metrics and metrics[key] is not None:
            return float(metrics[key])
    return None


def evaluate_promotion(
    candidate_metrics: Mapping[str, Any] | None,
    champion_metrics: Mapping[str, Any] | None = None,
    *,
    metric: str = DEFAULT_METRIC,
    min_metric: float = DEFAULT_MIN_METRIC,
    max_regression: float = DEFAULT_MAX_REGRESSION,
) -> PromotionDecision:
    """候选模型是否允许晋升为 champion。

    规则（全部满足才晋升）：
    1. 候选指标存在，且不低于绝对下限 ``min_metric``；
    2. 没有现役 champion 时，满足第 1 条即可；
    3. 有 champion 时，候选不得比 champion 低超过 ``max_regression``；
       champion 指标缺失时按失败处理（fail closed），不拿"读不到"当"没退步"。
    """
    if not 0 <= min_metric <= 1:
        raise ValueError(f"min_metric 必须在 [0, 1] 内，收到 {min_metric}")
    if max_regression < 0:
        raise ValueError(f"max_regression 必须 ≥ 0，收到 {max_regression}")

    candidate = extract_metric(candidate_metrics, metric)
    champion = extract_metric(champion_metrics, metric) if champion_metrics is not None else None
    reasons: list[str] = []

    if candidate is None:
        reasons.append(f"候选模型缺少指标 {metric}")
    elif candidate < min_metric:
        reasons.append(f"候选 {metric}={candidate:.4f} 低于绝对下限 {min_metric:.4f}")

    if champion_metrics is not None:
        if champion is None:
            reasons.append(f"champion 缺少指标 {metric}，拒绝在无法比较时晋升")
        elif candidate is not None and candidate < champion - max_regression:
            reasons.append(
                f"候选 {metric}={candidate:.4f} 比 champion {champion:.4f} 低超过允许回归 {max_regression:.4f}"
            )

    return PromotionDecision(
        promoted=not reasons,
        reasons=tuple(reasons),
        candidate_metric=candidate,
        champion_metric=champion,
        metric=metric,
        min_metric=min_metric,
        max_regression=max_regression,
    )


# ---------------------------------------------------------------------------
# MLflow 读取/写入小工具（延迟使用客户端，模块顶层仍不 import mlflow）
# ---------------------------------------------------------------------------
def get_run_metrics(client: Any, run_id: str) -> dict[str, float]:
    """按 run_id 取指标；run 不存在时让 MLflow 的异常直接冒出来。"""
    return {key: float(value) for key, value in client.get_run(run_id).data.metrics.items()}


def get_version_metrics(client: Any, model_name: str, version: str) -> dict[str, float]:
    """取某个注册版本对应 run 的指标；版本没有 run_id 时返回空字典。"""
    model_version = client.get_model_version(model_name, version)
    run_id = getattr(model_version, "run_id", None)
    if not run_id:
        return {}
    return get_run_metrics(client, run_id)


def get_alias_version(client: Any, model_name: str, alias: str) -> str | None:
    """读取别名指向的版本号；别名不存在返回 None，其它错误照常抛出。"""
    try:
        model_version = client.get_model_version_by_alias(model_name, alias)
    except Exception as exc:
        text = str(exc).lower()
        if "resource_does_not_exist" in text or "not found" in text:
            return None
        raise
    return str(model_version.version)


def latest_version(client: Any, model_name: str) -> str:
    """取注册表里版本号最大的版本（按整数比较，不按字符串）。"""
    versions = client.search_model_versions(f"name='{model_name}'")
    if not versions:
        raise LookupError(f"注册表里没有模型 {model_name} 的任何版本")
    latest = max(versions, key=lambda item: int(item.version))
    return str(latest.version)


def set_alias(client: Any, model_name: str, alias: str, version: str) -> None:
    """移动别名；MLflow 2.9+ 的注册表别名接口。"""
    client.set_registered_model_alias(model_name, alias, version)


def set_version_tags(client: Any, model_name: str, version: str, tags: Mapping[str, Any]) -> None:
    """批量写版本标签；值统一转字符串，空值不写。"""
    for key, value in tags.items():
        if value is None:
            continue
        client.set_model_version_tag(model_name, version, key, str(value))
