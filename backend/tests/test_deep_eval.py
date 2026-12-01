# -*- coding: utf-8 -*-
"""X2 深入评估单元测试：bootstrap CI / 切片守门 / 校准 / 错误分析。全部用测试内现造小数组。"""

from __future__ import annotations

import numpy as np
import pytest
from packages.training import deep_eval

IDS = ["O1", "O2", "O3"]
IDS6 = ["O1", "O2", "O3", "O4", "O5", "O6"]
MISS = IDS6[::-1]  # 教师 Top-1（O1）掉到第 6 位：Hit@5 落空


def _teacher(n: int) -> list[list[str]]:
    return [IDS[:] for _ in range(n)]


def _teacher6(n: int) -> list[list[str]]:
    return [IDS6[:] for _ in range(n)]


def test_bootstrap_perfect_rankings_give_degenerate_interval():
    rankings = _teacher(20)
    result = deep_eval.bootstrap_interval(rankings, _teacher(20), n_boot=50, seed=3)
    for name in ("top1_agreement", "hit_at_5", "mrr", "ndcg_at_5"):
        assert result[name]["point"] == 1.0
        assert result[name]["ci95"] == [1.0, 1.0]
    assert result["n_boot"] == 50


def test_bootstrap_interval_covers_point_estimate():
    teacher = _teacher6(10)
    # 5 条命中、5 条把教师 Top-1 挤出前 5
    rankings = [_teacher6(1)[0]] * 5 + [MISS] * 5
    result = deep_eval.bootstrap_interval(rankings, teacher, n_boot=200, seed=11)
    hit = result["hit_at_5"]
    assert hit["point"] == 0.5
    assert hit["ci95"][0] <= hit["point"] <= hit["ci95"][1]
    assert 0.0 <= hit["ci95"][0] <= hit["ci95"][1] <= 1.0


def test_slice_gap_guard_raises_on_large_gap():
    slices = {"正常": {"size": 100, "hit_at_5": 0.95}, "崩了": {"size": 40, "hit_at_5": 0.40}}
    overall = {"hit_at_5": 0.93}
    with pytest.raises(deep_eval.SliceGapError) as excinfo:
        deep_eval.slice_gap_guard(slices, overall, max_gap=0.3)
    assert "崩了" in str(excinfo.value)


def test_slice_gap_guard_passes_and_skips_small_slices():
    slices = {"正常": {"size": 100, "hit_at_5": 0.95}, "小样本": {"size": 5, "hit_at_5": 0.0}}
    overall = {"hit_at_5": 0.93}
    result = deep_eval.slice_gap_guard(slices, overall, max_gap=0.3, min_size=30)
    assert [item["slice"] for item in result["checked"]] == ["正常"]
    assert result["skipped_small"] == ["小样本"]


def test_slice_report_groups_metrics():
    teacher = _teacher6(4)
    rankings = [_teacher6(1)[0], _teacher6(1)[0], MISS, MISS]
    report = deep_eval.slice_report(rankings, teacher, ["a", "a", "b", "b"])
    assert report["a"]["size"] == 2 and report["a"]["hit_at_5"] == 1.0
    assert report["b"]["size"] == 2 and report["b"]["hit_at_5"] == 0.0


def test_calibration_perfect_is_zero():
    proba = np.asarray([[1.0, 0.0], [0.0, 1.0]])
    result = deep_eval.calibration_analysis(proba, ("A", "B"), ["A", "B"])
    assert result["brier_multiclass"] == 0.0
    assert result["ece_top1"] == 0.0


def test_calibration_miscalibrated_hand_values():
    # 置信度 0.9 但全部预测错（真值都是 B）：Brier=0.81+0.81=1.62，ECE=|0-0.9|=0.9
    proba = np.tile(np.asarray([0.9, 0.1]), (10, 1))
    result = deep_eval.calibration_analysis(proba, ("A", "B"), ["B"] * 10)
    assert result["brier_multiclass"] == pytest.approx(1.62, abs=1e-6)
    assert result["ece_top1"] == pytest.approx(0.9, abs=1e-6)
    occupied = [item for item in result["bins"] if item["count"] > 0]
    assert len(occupied) == 1 and occupied[0]["accuracy"] == 0.0


def test_error_analysis_counts_confusions():
    teacher = ["T1", "T1", "T1", "T1", "T2", "T2"]
    predicted = ["T1", "T1", "P1", "P1", "P2", "T2"]
    result = deep_eval.error_analysis(predicted, teacher, [f"u{i}" for i in range(6)], top_n=2)
    assert result["error_count"] == 3
    assert result["error_rate"] == 0.5
    top = result["top_confusions"][0]
    assert (top["teacher_label"], top["model_label"]) == ("T1", "P1")
    assert top["count"] == 2
    assert top["examples"] == ["u2", "u3"]


def test_skill_count_bins_mapping():
    profiles = [
        {"skills": []},
        {"skills": [{}] * 2},
        {"skills": [{}] * 5},
        {"skills": [{}] * 8},
        {"skills": [{}] * 12},
    ]
    assert deep_eval.skill_count_bins(profiles) == ["0", "1-3", "4-6", "7-9", "10+"]


def test_confidence_by_slice():
    proba = np.asarray([[0.9, 0.1], [0.6, 0.4]])
    result = deep_eval.confidence_by_slice(proba, ["A", "B"], ("A", "B"), ["x", "x"])
    assert result["x"]["size"] == 2
    assert result["x"]["avg_confidence"] == pytest.approx(0.75)
    assert result["x"]["accuracy"] == pytest.approx(0.5)
