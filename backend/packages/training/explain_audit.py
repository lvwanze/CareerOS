# -*- coding: utf-8 -*-
"""解释审计（X4 二档）：稳定性 / 领域合理性 / 切片差异。

三件校验全部基于 explain.py 的闭式 Shapley 实现，可离线复算：

1. 稳定性   换背景数据（同训练集的不同随机子集）时，单条解释的基准值与
           逐项贡献的变化幅度必须有限——解释作为交付物不能对背景口径过敏。
2. 合理性   对每条测试样本，检查"预测职业的要求技能（required_level≥2，
           即冻结包的主导要求等级；≥3 的关联仅 35/492 条，太稀疏）"
           出现在正贡献 top-k 里的比例——解释给出的主要因素应当与知识库
           的领域结构一致，而不只是数学上自洽。
3. 切片差异 按画像技能数分箱，比较各切片 mean|SHAP| top-k 与整体的重合度
           （Jaccard）——差异过大说明"主要因素"在人群里不可迁移。

输出全部为可 JSON 化的 dict，由 scripts/evaluate_deep.py 汇入报告。
"""

from __future__ import annotations

import numpy as np
from packages.training import explain


def _selection_phi(model, mean_z, X) -> dict:
    """按预测类取 phi（与 predict.py 同一口径）。"""
    return explain.explain_samples_with_mean(model, mean_z, X)


def background_mean(model, background) -> np.ndarray:
    """全量背景的标准化均值（人群平均向量）。"""
    return np.asarray(explain.background_mean(model, background), dtype=float)


def stability_audit(model, X_probe, background, seeds=(7, 27, 47), subsample=800) -> dict:
    """换背景子集重算解释，与全量背景的参考值对比。"""
    mean_z_ref = background_mean(model, background)
    ref = _selection_phi(model, mean_z_ref, X_probe)
    runs = []
    n = len(background)
    for seed in seeds:
        rng = np.random.default_rng(seed)
        size = min(subsample, n)
        picked = rng.choice(n, size=size, replace=False)
        mean_z = background_mean(model, np.asarray(background)[picked])
        comps = _selection_phi(model, mean_z, X_probe)
        runs.append(
            {
                "seed": int(seed),
                "background_size": int(size),
                "max_abs_delta_base": round(float(np.max(np.abs(comps["base"] - ref["base"]))), 6),
                "max_abs_delta_phi": round(float(np.max(np.abs(comps["phi"] - ref["phi"]))), 6),
            }
        )
    worst = max(run["max_abs_delta_phi"] for run in runs)
    return {
        "reference_background_size": int(n),
        "runs": runs,
        "worst_max_abs_delta_phi": worst,
        "note": "换背景子集的贡献漂移；越小说明解释对背景抽样越不敏感（单位 logit）",
    }


def knowledge_alignment(
    model,
    mean_z,
    X,
    relations,
    skill_ids: tuple[str, ...],
    required_min: int = 2,
    top_k: int = 10,
) -> dict:
    """领域合理性：预测职业的要求技能出现在正贡献 top-k 的比例。"""
    comps = _selection_phi(model, mean_z, X)
    phi = comps["phi"]
    predicted = [str(label) for label in comps["predicted"]]
    required: dict[str, set[str]] = {}
    for row in relations.itertuples(index=False):
        if int(row.required_level) >= required_min:
            required.setdefault(str(row.occupation_id), set()).add(str(row.skill_id))
    hit_rates = []
    for i, occupation_id in enumerate(predicted):
        needed = required.get(occupation_id) or set()
        if not needed:
            continue
        order = np.argsort(-phi[i])
        positive_top = {skill_ids[j] for j in order[:top_k] if phi[i][j] > 0}
        if not positive_top:
            hit_rates.append(0.0)
            continue
        hit_rates.append(len(positive_top & needed) / len(positive_top))
    mean_rate = round(float(np.mean(hit_rates)), 4) if hit_rates else 0.0
    return {
        "required_level_min": required_min,
        "top_k": top_k,
        "samples": len(hit_rates),
        "mean_hit_rate": mean_rate,
        "note": "预测职业要求技能（required_level≥阈值，默认 2=冻结包主导等级）在该条正贡献 top-k 中的平均占比",
    }


def _top_features(phi_matrix: np.ndarray, feature_names: list[str], top_k: int) -> set[str]:
    mean_abs = np.abs(phi_matrix).mean(axis=0)
    order = np.argsort(-mean_abs)
    return {feature_names[j] for j in order[:top_k]}


def slice_interpretation_diff(model, mean_z, X, feature_names, slice_labels, top_k: int = 10) -> dict:
    """切片解释差异：各切片 mean|SHAP| top-k 与整体的 Jaccard 重合度。"""
    comps = _selection_phi(model, mean_z, X)
    phi = comps["phi"]
    overall = _top_features(phi, feature_names, top_k)
    labels = np.asarray(slice_labels)
    slices = {}
    for name in sorted({str(label) for label in labels}):
        mask = labels == name
        top = _top_features(phi[mask], feature_names, top_k)
        union = top | overall
        slices[str(name)] = {
            "size": int(mask.sum()),
            "top_overlap": round(len(top & overall) / len(union), 4) if union else 0.0,
        }
    return {
        "top_k": top_k,
        "overall_top": sorted(overall),
        "slices": slices,
        "note": "各切片与整体 mean|SHAP| top-k 的 Jaccard 重合度；低重合=主要因素随人群切片变化",
    }
