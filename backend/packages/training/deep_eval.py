# -*- coding: utf-8 -*-
"""深入评估层（X2）：bootstrap 置信区间 / 切片评估与差距守门 / 概率校准 / 错误分析。

四项与训练报告共用同一测试集、同一指标函数（distill.evaluate_rankings），
所有随机过程固定种子，产物可逐字节复现（JSON/MD 由 scripts/evaluate_deep.py 渲染）。

切片差距守门（"至少一项进自动检查"的落点）：
    slice_gap_guard 对每个切片计算 Hit@5 与整体的差距；
    任一切片（样本量 ≥ SLICE_MIN_SIZE）差距超过 SLICE_GAP_MAX 即抛
    SliceGapError，评估脚本以非零码退出——把"模型在某类人群上明显变差"
    从口头结论变成会让构建变红的检查。
"""

from __future__ import annotations

from collections import Counter
from typing import Any

import numpy as np
from packages.training.distill import evaluate_rankings


class SliceGapError(RuntimeError):
    """切片指标与整体差距超限。"""


SLICE_GAP_MAX = 0.30
SLICE_MIN_SIZE = 30


def bootstrap_interval(
    rankings: list[list[str]],
    teacher_rankings: list[list[str]],
    n_boot: int = 1000,
    seed: int = 42,
    alpha: float = 0.05,
) -> dict:
    """对测试集指标做 bootstrap 重采样，返回各指标均值与 percentile 区间。

    重采样对象是"测试样本"（成对重抽 ranking 与 teacher），不重训模型——
    衡量的是测试集有限样本带来的不确定性，与训练随机性无关，报告里写明。
    """
    rng = np.random.default_rng(seed)
    n = len(rankings)
    point = evaluate_rankings(rankings, teacher_rankings)
    samples: dict[str, list[float]] = {name: [] for name in point}
    for _ in range(n_boot):
        idx = rng.integers(0, n, n)
        replicate = evaluate_rankings(
            [rankings[i] for i in idx],
            [teacher_rankings[i] for i in idx],
        )
        for name, value in replicate.items():
            samples[name].append(value)
    result: dict[str, Any] = {}
    for name, values in samples.items():
        lo = float(np.percentile(values, 100 * alpha / 2))
        hi = float(np.percentile(values, 100 * (1 - alpha / 2)))
        result[name] = {
            "point": point[name],
            "mean": round(float(np.mean(values)), 4),
            "ci95": [round(lo, 4), round(hi, 4)],
        }
    result["n_boot"] = n_boot
    result["seed"] = seed
    result["resampled"] = "测试样本（成对重抽），模型不重训"
    return result


def slice_report(
    rankings: list[list[str]],
    teacher_rankings: list[list[str]],
    slice_keys: list[str],
) -> dict[str, dict]:
    """按切片键分组评估；每片给出样本量与四个指标。"""
    keys = np.asarray(slice_keys)
    report: dict[str, dict] = {}
    for name in sorted({str(key) for key in keys}):
        mask = keys == name
        indices = np.where(mask)[0]
        metrics = evaluate_rankings(
            [rankings[i] for i in indices],
            [teacher_rankings[i] for i in indices],
        )
        report[str(name)] = {"size": int(mask.sum()), **metrics}
    return report


def slice_gap_guard(
    slices: dict[str, dict],
    overall: dict,
    metric: str = "hit_at_5",
    max_gap: float = SLICE_GAP_MAX,
    min_size: int = SLICE_MIN_SIZE,
) -> dict:
    """切片差距守门：样本量达标的切片与整体差距超 max_gap 即抛 SliceGapError。"""
    evaluated = []
    breaches = []
    for name, item in slices.items():
        if item["size"] < min_size:
            continue
        gap = round(float(overall[metric]) - float(item[metric]), 4)
        evaluated.append({"slice": name, "size": item["size"], "gap": gap})
        if abs(gap) > max_gap:
            breaches.append({"slice": name, "size": item["size"], "gap": gap})
    if breaches:
        detail = "; ".join(f"{item['slice']}（n={item['size']}）差距 {item['gap']:+.4f}" for item in breaches)
        raise SliceGapError(
            f"{metric} 切片差距超限（阈值 {max_gap}）：{detail}。"
            "模型在该切片上明显变差，需在报告里给出解释或调整数据/模型后再放行。"
        )
    return {
        "metric": metric,
        "max_gap_allowed": max_gap,
        "min_slice_size": min_size,
        "checked": evaluated,
        "skipped_small": sorted(name for name, item in slices.items() if item["size"] < min_size),
    }


def calibration_analysis(
    proba: np.ndarray,
    class_ids: tuple[str, ...],
    true_labels: list[str],
    n_bins: int = 10,
) -> dict:
    """多分类校准：Brier 分数、top-1 置信度 ECE 与校准曲线表（等宽分箱）。"""
    proba = np.asarray(proba, dtype=float)
    true = np.asarray(true_labels)
    position = {label: j for j, label in enumerate(class_ids)}
    one_hot = np.zeros_like(proba)
    for i, label in enumerate(true):
        one_hot[i, position[str(label)]] = 1.0
    brier = float(np.mean(np.sum((proba - one_hot) ** 2, axis=1)))

    confidence = proba.max(axis=1)
    predicted = np.asarray([class_ids[j] for j in proba.argmax(axis=1)])
    correct = (predicted == true).astype(float)

    edges = np.linspace(0.0, 1.0, n_bins + 1)
    bins = []
    ece = 0.0
    for low, high in zip(edges[:-1], edges[1:]):
        if high < 1.0:
            mask = (confidence >= low) & (confidence < high)
        else:
            mask = (confidence >= low) & (confidence <= high)
        count = int(mask.sum())
        if count == 0:
            bins.append(
                {"range": [round(low, 1), round(high, 1)], "count": 0, "avg_confidence": None, "accuracy": None}
            )
            continue
        avg_confidence = float(confidence[mask].mean())
        accuracy = float(correct[mask].mean())
        ece += count / len(confidence) * abs(accuracy - avg_confidence)
        bins.append(
            {
                "range": [round(low, 1), round(high, 1)],
                "count": count,
                "avg_confidence": round(avg_confidence, 4),
                "accuracy": round(accuracy, 4),
            }
        )
    return {
        "brier_multiclass": round(brier, 6),
        "ece_top1": round(ece, 6),
        "n_bins": n_bins,
        "bins": bins,
        "note": "Brier 为多分类 one-hot 口径；ECE 按 top-1 置信度等宽分箱加权",
    }


def error_analysis(
    predicted_labels: list[str],
    teacher_top1: list[str],
    sample_ids: list[str],
    top_n: int = 5,
) -> dict:
    """错误分析：错分样本按（教师第一, 模型第一）混淆对归类，给出最多 top_n 对。"""
    pairs: Counter[tuple[str, str]] = Counter()
    examples: dict[tuple[str, str], list[str]] = {}
    total = len(teacher_top1)
    for sample_id, teacher, predicted in zip(sample_ids, teacher_top1, predicted_labels):
        if str(teacher) == str(predicted):
            continue
        key = (str(teacher), str(predicted))
        pairs[key] += 1
        examples.setdefault(key, [])
        if len(examples[key]) < 3:
            examples[key].append(str(sample_id))
    errors = sum(pairs.values())
    top = [
        {
            "teacher_label": teacher,
            "model_label": predicted,
            "count": count,
            "share_of_errors": round(count / errors, 4) if errors else 0.0,
            "examples": examples[(teacher, predicted)],
        }
        for (teacher, predicted), count in pairs.most_common(top_n)
    ]
    return {
        "total_samples": total,
        "error_count": errors,
        "error_rate": round(errors / total, 4) if total else 0.0,
        "top_confusions": top,
        "note": "teacher_label=教师排序第一；model_label=模型预测第一；examples 为画像 user_id",
    }


def skill_count_bins(profiles: list[dict]) -> list[str]:
    """把画像技能数折成与监控一致的五个分箱（0 / 1-3 / 4-6 / 7-9 / 10+）。"""
    labels = []
    for profile in profiles:
        count = len(profile.get("skills") or [])
        if count <= 0:
            labels.append("0")
        elif count <= 3:
            labels.append("1-3")
        elif count <= 6:
            labels.append("4-6")
        elif count <= 9:
            labels.append("7-9")
        else:
            labels.append("10+")
    return labels


def confidence_by_slice(
    proba: np.ndarray,
    true_labels: list[str],
    class_ids: tuple[str, ...],
    slice_keys: list[str],
) -> dict[str, dict]:
    """按切片的平均置信度与准确率——用来看"哪类人群模型自己也没把握"。"""
    confidence = np.asarray(proba, dtype=float).max(axis=1)
    predicted = [class_ids[j] for j in np.asarray(proba, dtype=float).argmax(axis=1)]
    correct = np.asarray([str(p) == str(t) for p, t in zip(predicted, true_labels)], dtype=float)
    keys = np.asarray(slice_keys)
    result = {}
    for name in sorted({str(key) for key in keys}):
        mask = keys == name
        result[str(name)] = {
            "size": int(mask.sum()),
            "avg_confidence": round(float(confidence[mask].mean()), 4),
            "accuracy": round(float(correct[mask].mean()), 4),
        }
    return result


def groups_from_labels(labels: list[str]) -> list[str]:
    """按教师标签分组的辅助（列表本身即分组键，留作显式命名用）。"""
    return [str(label) for label in labels]
