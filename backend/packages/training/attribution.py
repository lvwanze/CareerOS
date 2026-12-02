"""可加性归因：把一次预测拆成「基准值 + 逐项贡献」，且加得回去。

两种归因，一个恒等式
--------------------
本项目有两条解释路径，都严格满足可加性，但归因对象不同：

1. **线上（matcher 规则打分）**：`match_score = Σ(w·达成度)/Σw`，每一项
   `c_i = w_i·达成度_i / Σw` 天然就是贡献，`Σ c_i = match_score`，基准值为 0。
   这是纯代数恒等式，不需要任何近似。见 `matcher._score_occupation`。

2. **离线（`train.py` 训练出的 LogisticRegression）**：线性模型的 SHAP 值有闭式解
   `φ_i = β_i·(x_i − E[x_i])`，其中 β 是**原始特征空间**的系数。对
   `StandardScaler + LogisticRegression` 这条 Pipeline，先要把系数还原回去：
   `β_i = coef_i / scale_i`、`β_0 = intercept − Σ β_i·mean_i`。
   于是 `Σ φ_i + base = β_0 + Σ β_i x_i = logit`，误差在 1e-15 量级。

正因为恒等式是代数成立的，本书不引入 `shap` 库：线性模型的
`shap.LinearExplainer` 算的就是上面这个闭式解，逐值相同；引入它要连带
numba/llvmlite 等一串重依赖，而唯一的收益是换成采样实现（更慢、不更准）。

恒等式是**加性**的，只在 log-odds 上成立。把 logit 过 sigmoid 后概率不再可加，
这是 SHAP 的固有性质，不是实现缺陷——写作局限性里的「校准层」。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import numpy as np

#: 恒等式容忍度。实测线性模型在 1e-15 量级，留 1e-6 是给浮点累计误差的余量。
IDENTITY_TOL = 1e-6

#: 特征分组。`train.py:featurize` 的顺序即此顺序，改动必须两边同步。
FEATURE_GROUPS: tuple[str, ...] = ("self", "required", "weight", "achievement")

#: 四个聚合特征（跨技能求和才能体现的信息）。
EXTRA_FEATURES: tuple[str, ...] = (
    "coverage",
    "mean_achievement",
    "gap_count",
    "covered_weight",
)

GROUP_LABELS: Mapping[str, str] = {
    "self": "画像自评等级",
    "required": "职业要求等级",
    "weight": "技能权重",
    "achievement": "达成度",
    "extra": "聚合指标",
}


def build_feature_names(
    skill_ids: Sequence[str],
    skill_names: Mapping[str, str] | None = None,
) -> tuple[str, ...]:
    """按 `featurize` 的拼接顺序生成 144 个可读特征名。

    命名格式 `组::技能`，例如 `achievement::Reading Comprehension`。
    机器可读名（含 skill_id）与可读名分开：前者用于定位，后者用于报告。
    """
    names = list(skill_ids)
    if skill_names:
        names = [f"{skill_names.get(sid, sid)}" for sid in skill_ids]

    out: list[str] = []
    for group in FEATURE_GROUPS:
        out.extend(f"{GROUP_LABELS[group]}::{name}" for name in names)
    out.extend(f"{GROUP_LABELS['extra']}::{name}" for name in EXTRA_FEATURES)
    return tuple(out)


def build_feature_keys(skill_ids: Sequence[str]) -> tuple[str, ...]:
    """机器可读的特征键，格式 `组::skill_id`，用于对照定位。"""
    out: list[str] = []
    for group in FEATURE_GROUPS:
        out.extend(f"{group}::{sid}" for sid in skill_ids)
    out.extend(f"extra::{name}" for name in EXTRA_FEATURES)
    return tuple(out)


def group_of(key: str) -> str:
    """从特征键取出所属组，未知前缀归到 extra。"""
    prefix = key.split("::", 1)[0]
    return prefix if prefix in FEATURE_GROUPS or prefix == "extra" else "extra"


def unscaled_coefficients(model: Any) -> tuple[Any, float]:
    """把 `StandardScaler + LogisticRegression` 的系数还原到原始特征空间。

    返回 `(beta, beta_0)`，满足 `logit(x) = beta_0 + beta·x`。

    还原公式的由来：
        logit = intercept + Σ coef_i · (x_i − mean_i) / scale_i
              = [intercept − Σ coef_i·mean_i/scale_i] + Σ (coef_i/scale_i)·x_i
    """
    scaler = model.named_steps["scaler"]
    clf = model.named_steps["clf"]
    coef = np.asarray(clf.coef_).ravel().astype(float)
    scale = np.asarray(scaler.scale_, dtype=float)
    mean = np.asarray(scaler.mean_, dtype=float)

    beta = coef / scale
    beta_0 = float(np.asarray(clf.intercept_).ravel()[0] - float((beta * mean).sum()))
    return beta, beta_0


@dataclass(frozen=True)
class Contribution:
    """单个特征的贡献。`shap_value` 是对 log-odds 的加性贡献。"""

    key: str
    name: str
    group: str
    feature_value: float
    shap_value: float

    def as_dict(self) -> dict[str, Any]:
        return {
            "feature": self.key,
            "name": self.name,
            "group": self.group,
            "group_label": GROUP_LABELS.get(self.group, self.group),
            "feature_value": round(self.feature_value, 6),
            "contribution": round(self.shap_value, 6),
        }


@dataclass(frozen=True)
class SingleExplanation:
    """单条预测的解释：基准值 + 逐项贡献 + 恒等式误差。"""

    base_value: float
    prediction_logit: float
    prediction_prob: float
    contributions: tuple[Contribution, ...]
    identity_error: float
    n_features: int

    @property
    def identity_holds(self) -> bool:
        return self.identity_error < IDENTITY_TOL

    def as_dict(self, top_k: int | None = None) -> dict[str, Any]:
        items = sorted(self.contributions, key=lambda c: -abs(c.shap_value))
        if top_k is not None:
            items = items[:top_k]
        return {
            "base_value": round(self.base_value, 6),
            "prediction_logit": round(self.prediction_logit, 6),
            "prediction_prob": round(self.prediction_prob, 6),
            "sum_contributions": round(sum(c.shap_value for c in self.contributions), 6),
            "identity_error": self.identity_error,
            "identity_tolerance": IDENTITY_TOL,
            "identity_holds": self.identity_holds,
            "n_features": self.n_features,
            "contributions": [c.as_dict() for c in items],
        }


def explain_single(
    model: Any,
    background: Any,
    instance: Any,
    names: Sequence[str] | None = None,
    keys: Sequence[str] | None = None,
) -> SingleExplanation:
    """解释一条样本。

    Args:
        model: 已 fit 的 `StandardScaler + LogisticRegression` Pipeline。
        background: 背景集（**只用训练集**，见局限性文档），形状 (n, d)。
        instance: 单条样本，形状 (d,)。
        names / keys: 特征可读名与机器键，长度须为 d。

    Returns:
        `SingleExplanation`，其 `identity_error` 为
        `|base + Σφ − logit|`，线性模型下应在 1e-12 以内。
    """
    beta, beta_0 = unscaled_coefficients(model)
    background = np.asarray(background, dtype=float)
    x = np.asarray(instance, dtype=float).ravel()

    mu = background.mean(axis=0)
    phi = beta * (x - mu)
    base = beta_0 + float((beta * mu).sum())
    logit = beta_0 + float((beta * x).sum())

    error = abs(base + float(phi.sum()) - logit)
    prob = float(1.0 / (1.0 + np.exp(-logit)))

    dim = x.shape[0]
    resolved_keys = list(keys) if keys is not None else [f"f{i}" for i in range(dim)]
    resolved_names = list(names) if names is not None else resolved_keys
    if len(resolved_keys) != dim or len(resolved_names) != dim:
        raise ValueError(
            f"特征名长度与特征维度不一致：keys={len(resolved_keys)} "
            f"names={len(resolved_names)} dim={dim}"
        )

    contributions = tuple(
        Contribution(
            key=resolved_keys[i],
            name=resolved_names[i],
            group=group_of(resolved_keys[i]),
            feature_value=float(x[i]),
            shap_value=float(phi[i]),
        )
        for i in range(dim)
    )
    return SingleExplanation(
        base_value=base,
        prediction_logit=logit,
        prediction_prob=prob,
        contributions=contributions,
        identity_error=error,
        n_features=dim,
    )


def global_importance(
    model: Any,
    background: Any,
    instances: Any,
    names: Sequence[str] | None = None,
    keys: Sequence[str] | None = None,
) -> dict[str, Any]:
    """全局归因：每条样本的 SHAP 矩阵 + mean|SHAP| 排名。

    `mean|SHAP|` 是 SHAP 论文里的全局重要性定义（对所有样本取绝对值再平均），
    与「把模型重训一遍看指标掉多少」的置换重要性不是同一个东西，两者对照才有意义：
    - mean|SHAP| 是**模型内部**的归因，不重训、不看指标；
    - 置换重要性是**预测性能**的敏感度，重训/重算指标，受特征相关性影响更大。
    两者排名一致 → 归因可信；不一致 → 多半是特征间高度相关导致分摊。

    Returns:
        dict，含
            shap_matrix  (n, d) 每条的贡献
            mean_abs     (d,)   mean|SHAP|
            ranking      按 mean|SHAP| 降序的 [{key,name,group,mean_abs,rank}]
            identity_max_error  全部样本里最大的恒等式误差
    """
    beta, beta_0 = unscaled_coefficients(model)
    background = np.asarray(background, dtype=float)
    X = np.asarray(instances, dtype=float)
    if X.ndim == 1:
        X = X.reshape(1, -1)

    mu = background.mean(axis=0)
    phi = (X - mu) * beta
    base = beta_0 + float((beta * mu).sum())
    logits = beta_0 + X @ beta
    identity_max = float(np.abs(base + phi.sum(axis=1) - logits).max())

    mean_abs = np.abs(phi).mean(axis=0)
    dim = mean_abs.shape[0]
    resolved_keys = list(keys) if keys is not None else [f"f{i}" for i in range(dim)]
    resolved_names = list(names) if names is not None else resolved_keys

    order = np.argsort(-mean_abs)
    ranking = [
        {
            "rank": int(rank + 1),
            "feature": resolved_keys[int(i)],
            "name": resolved_names[int(i)],
            "group": group_of(resolved_keys[int(i)]),
            "group_label": GROUP_LABELS.get(group_of(resolved_keys[int(i)]), ""),
            "mean_abs_shap": round(float(mean_abs[int(i)]), 6),
        }
        for rank, i in enumerate(order)
    ]

    return {
        "shap_matrix": phi,
        "feature_values": X,
        "mean_abs": mean_abs,
        "ranking": ranking,
        "base_value": base,
        "logits": logits,
        "identity_max_error": identity_max,
        "n_instances": int(X.shape[0]),
        "n_features": dim,
    }


def grouped_importance(ranking: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """把逐特征 mean|SHAP| 汇总到组，看清「谁在起作用」是画像还是职业侧。"""
    totals: dict[str, float] = {}
    counts: dict[str, int] = {}
    for row in ranking:
        group = str(row["group"])
        totals[group] = totals.get(group, 0.0) + float(row["mean_abs_shap"])
        counts[group] = counts.get(group, 0) + 1
    grand = sum(totals.values()) or 1.0
    return [
        {
            "group": group,
            "group_label": GROUP_LABELS.get(group, group),
            "total_mean_abs_shap": round(value, 6),
            "share": round(value / grand, 4),
            "n_features": counts[group],
        }
        for group, value in sorted(totals.items(), key=lambda kv: -kv[1])
    ]
