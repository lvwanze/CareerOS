# -*- coding: utf-8 -*-
"""M5/M6 单元测试：蒸馏链路、SHAP 加和与模型包防护。全部用测试内现造小数据。"""

from __future__ import annotations

import json

import numpy as np
import pytest
from packages.training import bundle as bundle_mod
from packages.training import distill, explain

from tests._synthetic_data import TINY_OCCUPATIONS, write_tiny_dataset


@pytest.fixture()
def trained(tmp_path):
    data_root = write_tiny_dataset(tmp_path / "data")
    assets = distill.load_assets(data_root)
    index = distill.build_scoring_index(assets)
    profiles = distill.generate_profiles(assets, index, per_occupation=40, seed=7)
    matrix = distill.build_feature_matrix(profiles, assets.skill_ids)
    scores = distill.teacher_score_matrix(matrix, index, assets.occupation_ids)
    teacher = distill.rank_rows(scores, assets.occupation_ids)
    labels = [ranking[0] for ranking in teacher]
    model = distill.build_pipeline(seed=7)
    model.fit(matrix, np.asarray(labels))
    return {
        "data_root": data_root,
        "assets": assets,
        "index": index,
        "profiles": profiles,
        "matrix": matrix,
        "teacher": teacher,
        "labels": labels,
        "model": model,
    }


def test_vectorized_teacher_matches_production_entry(trained):
    """训练用的向量化打分与生产入口 matcher 排序一致（防两套口径漂移）。"""
    reference = distill.teacher_rankings_reference(trained["index"], trained["profiles"][:20], len(TINY_OCCUPATIONS))
    for i, expected in enumerate(reference):
        actual = trained["teacher"][i]
        assert actual[0] == expected[0]
        assert len(set(actual[:3]) & set(expected[:3])) >= 2


def test_stratified_split_covers_all_labels(trained):
    train_idx, val_idx, test_idx = distill.stratified_split(trained["labels"], seed=7)
    labels = np.asarray(trained["labels"])
    for indices in (train_idx, val_idx, test_idx):
        assert set(labels[indices]) == {occupation[0] for occupation in TINY_OCCUPATIONS}
    all_indices = np.concatenate([train_idx, val_idx, test_idx])
    assert sorted(all_indices.tolist()) == list(range(len(labels)))


def test_decision_rule_prefers_smallest_k_reaching_98_percent():
    ids = [f"O{i}" for i in range(1, 9)]
    teacher = [ids[:] for _ in range(10)]
    # 教师标签（O1）位于模型第 4 位：hit@3=0，hit@5=1，hit@8=1 → 应选 K=5
    rankings = [[ids[1], ids[2], ids[3], ids[0], *ids[4:]] for _ in range(10)]
    decision = distill.select_k(rankings, teacher)
    assert decision["hit_at_k_on_validation"] == {"3": 0.0, "5": 1.0, "8": 1.0}
    assert decision["k"] == 5
    assert decision["selected_on"] == "validation"


def test_shap_additivity_holds(trained):
    """基准值 + 全部贡献 = 原始输出（对数几率空间，容差 1e-6）。"""
    model = trained["model"]
    comps = explain.explain_samples(model, trained["matrix"], trained["matrix"])
    assert comps["max_residual"] < 1e-6
    reconstructed = comps["base"] + comps["phi"].sum(axis=1)
    assert np.allclose(reconstructed, comps["logit"], atol=1e-6)


def test_shap_matches_library(trained):
    """与 shap.LinearExplainer 数值对照：说的是 SHAP，算的就是 SHAP。"""
    import shap

    model = trained["model"]
    scaler = model.named_steps["scaler"]
    clf = model.named_steps["model"]
    z = scaler.transform(trained["matrix"])
    # shap 默认把背景下采样到 100 条；这里显式用全量背景，保证与闭式实现同均值
    masker = shap.maskers.Independent(z, max_samples=z.shape[0])
    explainer = shap.LinearExplainer(clf, masker=masker)
    library_phi = np.asarray(explainer.shap_values(z))
    our_phi, _, _ = explain.shap_components(model, trained["matrix"], trained["matrix"])
    assert library_phi.shape == our_phi.shape
    assert np.allclose(library_phi, our_phi, atol=1e-8)


def test_bundle_roundtrip_and_guards(trained, tmp_path):
    model = trained["model"]
    meta = bundle_mod.build_meta(
        model_version="test-v0",
        label_source=distill.LABEL_SOURCE,
        feature_list=[str(skill_id) for skill_id in trained["assets"].skill_ids],
        occupation_ids=[str(label) for label in model.classes_],
        occupation_names=dict(trained["assets"].occupation_names),
        skill_names=dict(trained["assets"].skill_names),
        skill_names_zh={},
        background_mean_scaled=explain.background_mean(model, trained["matrix"]),
        decision_rule={"type": "top_k", "k": 3},
        training_metrics={},
        config={"seed": 7},
        config_fingerprint=distill.config_fingerprint({"seed": 7}),
        data_fingerprint={"matches_manifest": False},
        dependencies=distill.dependency_versions(),
    )
    bundle_dir = tmp_path / "bundle"
    bundle_mod.save_bundle(model, meta, bundle_dir)

    loaded, loaded_meta = bundle_mod.load_bundle(bundle_dir)
    assert loaded_meta["model_version"] == "test-v0"
    sample = trained["matrix"][:5]
    assert np.allclose(loaded.predict_proba(sample), model.predict_proba(sample))

    meta_path = bundle_dir / bundle_mod.META_FILENAME
    good_meta = json.loads(meta_path.read_text(encoding="utf-8"))

    tampered = dict(good_meta)
    tampered["feature_list"] = good_meta["feature_list"][:-1]
    meta_path.write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(bundle_mod.BundleError, match="特征"):
        bundle_mod.load_bundle(bundle_dir)

    tampered = json.loads(json.dumps(good_meta))
    tampered["dependencies"]["scikit-learn"] = "0.1.0"
    meta_path.write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(bundle_mod.BundleError, match="scikit-learn"):
        bundle_mod.load_bundle(bundle_dir)

    meta_path.unlink()
    with pytest.raises(bundle_mod.BundleError, match="train_distill.py"):
        bundle_mod.load_bundle(bundle_dir)
