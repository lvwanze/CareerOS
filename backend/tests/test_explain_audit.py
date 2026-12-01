# -*- coding: utf-8 -*-
"""X4 二档解释审计单元测试：背景稳定性 / 领域合理性 / 切片差异。全部用测试内现造小数据。"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from packages.training import distill, explain_audit

from tests._synthetic_data import TINY_OCCUPATIONS, write_tiny_dataset


@pytest.fixture()
def trained(tmp_path):
    data_root = write_tiny_dataset(tmp_path / "data")
    assets = distill.load_assets(data_root)
    index = distill.build_scoring_index(assets)
    profiles = distill.generate_profiles(assets, index, per_occupation=40, seed=7)
    matrix = distill.build_feature_matrix(profiles, assets.skill_ids)
    labels = [
        ranking[0]
        for ranking in distill.rank_rows(
            distill.teacher_score_matrix(matrix, index, assets.occupation_ids), assets.occupation_ids
        )
    ]
    model = distill.build_pipeline(seed=7)
    model.fit(matrix, np.asarray(labels))
    return {"assets": assets, "profiles": profiles, "matrix": matrix, "model": model}


def _controlled_model():
    """3 技能 × 3 职业的干净数据：OCC-1 只要求 SKILL-A 拉满。"""
    rows = []
    labels = []
    for occupation, feature in (("OCC-1", 0), ("OCC-2", 1), ("OCC-3", 2)):
        for _ in range(20):
            row = [0.0, 0.0, 0.0]
            row[feature] = 4.0
            rows.append(row)
            labels.append(occupation)
    X = np.asarray(rows)
    model = distill.build_pipeline(seed=1)
    model.fit(X, np.asarray(labels))
    relations = pd.DataFrame(
        [
            {"occupation_id": "OCC-1", "skill_id": "SKILL-A", "required_level": 3},
            {"occupation_id": "OCC-2", "skill_id": "SKILL-B", "required_level": 3},
            {"occupation_id": "OCC-3", "skill_id": "SKILL-C", "required_level": 3},
        ]
    )
    return model, X, relations


def test_stability_with_full_background_is_exact(trained):
    """子集大小 = 背景全量时均值不变，偏移必须为 0。"""
    model = trained["model"]
    probe = trained["matrix"][:20]
    result = explain_audit.stability_audit(model, probe, trained["matrix"], seeds=(7,), subsample=10_000)
    assert result["reference_background_size"] == len(trained["matrix"])
    assert result["runs"][0]["background_size"] == len(trained["matrix"])
    assert result["worst_max_abs_delta_phi"] == pytest.approx(0.0, abs=1e-6)


def test_stability_subsample_deltas_are_finite_and_bounded(trained):
    model = trained["model"]
    probe = trained["matrix"][:20]
    result = explain_audit.stability_audit(model, probe, trained["matrix"], seeds=(7, 27), subsample=60)
    assert len(result["runs"]) == 2
    for run in result["runs"]:
        assert run["background_size"] == 60
        assert 0.0 <= run["max_abs_delta_phi"] < 5.0
        assert 0.0 <= run["max_abs_delta_base"] < 5.0


def test_knowledge_alignment_identifies_requirement():
    """受控模型里 OCC-1 的正贡献第一名必须是 SKILL-A，领域对齐率=1。"""
    model, X, relations = _controlled_model()
    mean_z = explain_audit.background_mean(model, X)
    probe = np.asarray([[4.0, 0.0, 0.0]])
    result = explain_audit.knowledge_alignment(
        model,
        mean_z,
        probe,
        relations,
        ("SKILL-A", "SKILL-B", "SKILL-C"),
        required_min=2,
        top_k=1,
    )
    assert result["samples"] == 1
    assert result["mean_hit_rate"] == 1.0


def test_knowledge_alignment_skips_occupations_without_requirements():
    model, X, relations = _controlled_model()
    mean_z = explain_audit.background_mean(model, X)
    only_other = relations[relations["occupation_id"] == "OCC-9"]
    result = explain_audit.knowledge_alignment(
        model,
        mean_z,
        np.asarray([[4.0, 0.0, 0.0]]),
        only_other,
        ("SKILL-A", "SKILL-B", "SKILL-C"),
    )
    assert result["samples"] == 0
    assert result["mean_hit_rate"] == 0.0


def test_slice_interpretation_diff_structure(trained):
    model = trained["model"]
    probe = trained["matrix"][:60]
    names = list(trained["assets"].skill_ids)
    result = explain_audit.slice_interpretation_diff(
        model,
        explain_audit.background_mean(model, trained["matrix"]),
        probe,
        names,
        ["a"] * 30 + ["b"] * 30,
        top_k=2,
    )
    assert set(result["slices"]) == {"a", "b"}
    assert result["slices"]["a"]["size"] == 30
    for item in result["slices"].values():
        assert 0.0 <= item["top_overlap"] <= 1.0
    assert 1 <= len(result["overall_top"]) <= 2


def test_slice_interpretation_same_slices_overlap_one(trained):
    model = trained["model"]
    probe = trained["matrix"][:40]
    names = list(trained["assets"].skill_ids)
    result = explain_audit.slice_interpretation_diff(
        model,
        explain_audit.background_mean(model, trained["matrix"]),
        probe,
        names,
        ["same"] * 40,
        top_k=3,
    )
    assert result["slices"]["same"]["top_overlap"] == 1.0


def test_tiny_dataset_occupations_are_three():
    assert len(TINY_OCCUPATIONS) == 3
