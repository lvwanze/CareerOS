# -*- coding: utf-8 -*-
"""SHAP 解释层：线性模型的精确 Shapley 值 + 全局/单条解释（M6）。

为什么是闭式实现而不是 shap.KernelExplainer：
    StandardScaler + LogisticRegression 是线性链，Shapley 值有精确闭式解
    phi[n, f, c] = coef[c, f] × (z[n, f] − E_bg[z_f])，
    与 shap.LinearExplainer(interventional, 背景=训练集均值) 数学等价。
    测试里用 shap 库对同一输入做数值对照，保证"说的是 SHAP、算的就是 SHAP"。
    背景数据只从训练集抽，不外泄验证/测试集。

贡献单位：对数几率（logit）。恒等式 base[c] + Σ_f phi[n, f, c] == logit[n, c]
在浮点误差内成立；单条解释只针对"预测类 c"。
"""

from __future__ import annotations

import numpy as np


class ExplainError(RuntimeError):
    """模型结构不符合预期的 Pipeline(scaler → model)。"""


def _parts(model):
    try:
        scaler = model.named_steps["scaler"]
        clf = model.named_steps["model"]
    except (KeyError, AttributeError) as exc:
        raise ExplainError("模型不是预期的 Pipeline(scaler → model) 结构，无法做线性 SHAP 解释。") from exc
    if not hasattr(clf, "coef_"):
        raise ExplainError("Pipeline 末尾模型缺少 coef_，不是线性模型。")
    return scaler, clf


def background_mean(model, background) -> list[float]:
    """训练集在标准化空间的均值向量——随模型包导出，解释端无需再拿训练数据。"""
    scaler, _ = _parts(model)
    return [float(value) for value in scaler.transform(background).mean(axis=0)]


def _components_from_mean(model, mean_z, X) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    scaler, clf = _parts(model)
    z = scaler.transform(X)
    coef = np.asarray(clf.coef_)
    intercept = np.asarray(clf.intercept_)
    phi = np.einsum("cf,nf->nfc", coef, z - mean_z)
    base = intercept + coef @ mean_z
    logits = z @ coef.T + intercept
    return phi, base, logits


def shap_components(model, background, X) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """精确线性 Shapley 值。返回 (phi, base, logits)，形状分别为 (n,F,C)、(C,)、(n,C)。"""
    scaler, _ = _parts(model)
    mean_z = scaler.transform(background).mean(axis=0)
    return _components_from_mean(model, mean_z, X)


def shap_components_with_mean(model, mean_z, X) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """用导出的背景均值计算，口径与 shap_components 完全一致。"""
    return _components_from_mean(model, np.asarray(mean_z, dtype=float), X)


def explain_samples(model, background, X) -> dict:
    """每条样本解释其预测类：返回各样本选中的 phi、基准值、原始输出与恒等式误差。"""
    return _explain_with_components(model, shap_components(model, background, X), X)


def explain_samples_with_mean(model, mean_z, X) -> dict:
    return _explain_with_components(model, shap_components_with_mean(model, mean_z, X), X)


def _explain_with_components(model, components, X) -> dict:
    _, clf = _parts(model)
    phi, base, logits = components
    classes = np.asarray(clf.classes_)
    class_index = {str(label): i for i, label in enumerate(classes)}
    predicted = model.predict(X)
    idx = np.array([class_index[str(label)] for label in predicted])
    rows = np.arange(len(idx))
    phi_selected = phi[rows, :, idx]
    base_selected = base[idx]
    logit_selected = logits[rows, idx]
    residual = float(np.max(np.abs(base_selected + phi_selected.sum(axis=1) - logit_selected)))
    return {
        "phi": phi_selected,
        "base": base_selected,
        "logit": logit_selected,
        "predicted": predicted,
        "classes": classes,
        "max_residual": residual,
    }


def mean_abs_shap(comps: dict, feature_names: list[str], top_n: int = 10) -> list[dict]:
    mean_abs = np.abs(comps["phi"]).mean(axis=0)
    order = np.argsort(-mean_abs)
    return [{"feature": feature_names[j], "mean_abs_shap": round(float(mean_abs[j]), 4)} for j in order[:top_n]]


def permutation_importance_top(
    model,
    X,
    labels,
    feature_names: list[str],
    seed: int,
    n_repeats: int = 5,
    top_n: int = 10,
) -> list[dict]:
    """置换重要性（准确率下降），与 SHAP 全局排序对照用。"""
    from sklearn.inspection import permutation_importance

    result = permutation_importance(
        model, X, np.asarray(labels), n_repeats=n_repeats, random_state=seed, scoring="accuracy"
    )
    means = result.importances_mean
    order = np.argsort(-means)
    return [{"feature": feature_names[j], "importance": round(float(means[j]), 4)} for j in order[:top_n]]


def save_beeswarm(comps: dict, X, feature_names: list[str], path) -> None:
    """蜂群图：每行一个特征，点为样本，横轴为对预测类的 logit 贡献。"""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import shap

    figure = plt.figure(figsize=(10, 6))
    shap.summary_plot(comps["phi"], X, feature_names=list(feature_names), max_display=15, show=False)
    plt.tight_layout()
    from pathlib import Path

    Path(path).parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(path, dpi=150, metadata={"Software": None, "Creation Time": None})
    plt.close(figure)


def compare_with_permutation(shap_top: list[dict], permutation_top: list[dict]) -> tuple[str, list[dict]]:
    """生成对照结论文字，并把置换重要性排名并入 SHAP 的表。"""
    permutation_rank = {item["feature"]: rank for rank, item in enumerate(permutation_top, start=1)}
    merged = [{**item, "permutation_rank": permutation_rank.get(item["feature"], ">10")} for item in shap_top]
    overlap = len({item["feature"] for item in shap_top} & set(permutation_rank))
    missing_from_perm = [item["feature"] for item in shap_top if item["feature"] not in permutation_rank]
    if missing_from_perm:
        conclusion = (
            f"SHAP 前 10 与置换重要性前 10 重合 {overlap} 项；"
            f"仅在 SHAP 榜出现：{', '.join(missing_from_perm[:3])}。"
            "重合度高说明两种口径大致一致；差异项多为相关特征的分摊差异"
            "（线性模型里共线特征的贡献会按系数比例拆开，置换重要性则按打乱后的整体损失计）。"
        )
    else:
        conclusion = f"SHAP 前 10 与置换重要性前 10 重合 {overlap} 项，两种口径一致。"
    return conclusion, merged
