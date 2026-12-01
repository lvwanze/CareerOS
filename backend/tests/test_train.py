"""训练脚本的单元测试。

保护的是「指标算错但跑得通」这一类问题：名次边界、NDCG 归一化、正负样本配比、
以及伪标签是不是真的来自 matcher。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


@pytest.fixture(scope="module")
def train():
    """按文件路径加载 backend/scripts/train.py（scripts 不在 import 路径里）。"""
    spec = importlib.util.spec_from_file_location("careeros_train_script", SCRIPTS / "train.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def tables(train):
    occupations_df, relations, skills_df = train.load_tables()
    skill_ids = [str(s) for s in skills_df["skill_id"]]
    occupations = [str(o) for o in occupations_df["occupation_id"]]
    level_matrix, weight_matrix = train.build_matrices(relations, skill_ids)
    return occupations, skill_ids, level_matrix, weight_matrix


# --------------------------------------------------------------------------
# 数据与特征
# --------------------------------------------------------------------------
def test_build_matrices_shape(tables, train):
    occupations, skill_ids, level_matrix, weight_matrix = tables
    assert level_matrix.shape == (len(occupations), len(skill_ids))
    assert weight_matrix.shape == (len(occupations), len(skill_ids))
    assert not level_matrix.isna().any().any()
    assert level_matrix.to_numpy().max() >= 1


def test_synthesize_profiles_produces_valid_skill_ids(train, tables):
    import random

    occupations, skill_ids, level_matrix, _ = tables
    rng = random.Random(7)
    profiles = train.synthesize_profiles(rng, occupations[:3], level_matrix, skill_ids, 2)
    assert len(profiles) == 6
    for entry in profiles:
        skills = entry["profile"]["skills"]
        assert skills
        for item in skills:
            assert item["skill_id"] in skill_ids
            assert train.LEVEL_MIN <= item["self_level"] <= train.LEVEL_MAX


def test_featurize_dimension_and_achievement_cap(train, tables):
    _, skill_ids, level_matrix, weight_matrix = tables
    occupation = str(level_matrix.index[0])
    required = level_matrix.loc[occupation].to_numpy(dtype=float)
    weight = (weight_matrix / 5.0).loc[occupation].to_numpy(dtype=float)
    self_vec = required.copy() * 10  # 全部远超要求
    vector = train.featurize(self_vec, required, weight)
    assert vector.shape[0] == len(skill_ids) * 4 + 4
    # 达成度必须封顶在 1.0，超配不给额外分
    achievement = vector[len(skill_ids) * 3 : len(skill_ids) * 4]
    assert achievement.max() <= 1.0 + 1e-9


def test_featurize_zero_profile_has_zero_coverage(train, tables):
    _, skill_ids, level_matrix, weight_matrix = tables
    occupation = str(level_matrix.index[0])
    required = level_matrix.loc[occupation].to_numpy(dtype=float)
    weight = (weight_matrix / 5.0).loc[occupation].to_numpy(dtype=float)
    vector = train.featurize(np.zeros(len(skill_ids)), required, weight)
    extras = vector[-4:]
    assert extras[0] == pytest.approx(0.0)  # 覆盖率
    assert extras[1] == pytest.approx(0.0)  # 平均达成度


# --------------------------------------------------------------------------
# 指标
# --------------------------------------------------------------------------
def test_hit_at_k_boundary(train):
    ranked = ["A", "B", "C", "D", "E", "F"]
    assert train.hit_at_k(ranked, {"E"}, 5) == 1.0
    assert train.hit_at_k(ranked, {"F"}, 5) == 0.0
    assert train.hit_at_k(ranked, {"F"}, 8) == 1.0


def test_recall_at_k_counts_overlap(train):
    ranked = ["A", "B", "X", "Y", "Z"]
    assert train.recall_at_k(ranked, {"A", "B", "C", "D"}, 5) == pytest.approx(0.5)
    assert train.recall_at_k(ranked, set(), 5) == 0.0


def test_reciprocal_rank_uses_first_hit(train):
    assert train.reciprocal_rank(["X", "A", "Y"], {"A"}) == pytest.approx(0.5)
    assert train.reciprocal_rank(["X", "Y"], {"A"}) == 0.0


def test_ndcg_perfect_order_is_one(train):
    teacher = ["A", "B", "C"]
    assert train.ndcg_at_k(teacher, teacher, 5) == pytest.approx(1.0)


def test_ndcg_unrelated_order_is_zero(train):
    assert train.ndcg_at_k(["X", "Y", "Z"], ["A", "B", "C"], 5) == pytest.approx(0.0)


def test_ndcg_penalises_reversed_order(train):
    teacher = ["A", "B", "C"]
    forward = train.ndcg_at_k(["A", "B", "C"], teacher, 5)
    backward = train.ndcg_at_k(["C", "B", "A"], teacher, 5)
    assert forward > backward


# --------------------------------------------------------------------------
# 伪标签与数据集
# --------------------------------------------------------------------------
def test_teacher_ranking_returns_real_occupation_ids(train, tables):
    import random

    occupations, skill_ids, level_matrix, _ = tables
    rng = random.Random(11)
    profile = train.synthesize_profiles(rng, occupations[:1], level_matrix, skill_ids, 1)[0]["profile"]
    ranking = train.teacher_ranking(profile, 5)
    assert ranking and len(ranking) <= 5
    assert set(ranking) <= set(occupations)


def test_build_dataset_is_balanced(train, tables):
    import random

    occupations, skill_ids, level_matrix, weight_matrix = tables
    rng = random.Random(13)
    profiles = train.synthesize_profiles(rng, occupations[:5], level_matrix, skill_ids, 2)
    features, labels = train.build_dataset(
        rng, profiles, occupations, skill_ids, level_matrix, weight_matrix
    )
    assert features.shape[0] == labels.shape[0]
    positives = int(labels.sum())
    negatives = len(labels) - positives
    assert positives > 0 and negatives > 0
    assert negatives / positives == pytest.approx(train.NEG_PER_PROFILE / train.LABEL_TOP_K, rel=0.5)


# --------------------------------------------------------------------------
# 训练、评估与输出
# --------------------------------------------------------------------------
@pytest.fixture(scope="module")
def trained(train, tables):
    import random

    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler

    occupations, skill_ids, level_matrix, weight_matrix = tables
    rng = random.Random(17)
    profiles = train.synthesize_profiles(rng, occupations[:6], level_matrix, skill_ids, 3)
    features, labels = train.build_dataset(
        rng, profiles, occupations, skill_ids, level_matrix, weight_matrix
    )
    model = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(max_iter=500, random_state=0)),
        ]
    )
    model.fit(features, labels)
    return model, profiles


def test_predict_ranking_is_permutation(train, tables, trained):
    model, profiles = trained
    occupations, skill_ids, level_matrix, weight_matrix = tables
    ranking = train.predict_ranking(
        model, profiles[0]["profile"], occupations, skill_ids, level_matrix, weight_matrix
    )
    assert len(ranking) == len(occupations)
    assert len(set(ranking)) == len(occupations)


def test_evaluate_reports_every_k(train, tables, trained):
    model, profiles = trained
    occupations, skill_ids, level_matrix, weight_matrix = tables
    result = train.evaluate(
        model, profiles[:5], occupations, skill_ids, level_matrix, weight_matrix
    )
    for k in train.EVAL_KS:
        item = result[str(k)]
        assert 0.0 <= item["hit"] <= 1.0
        assert 0.0 <= item["ndcg"] <= 1.0 + 1e-9
        assert 0.0 <= item["mrr"] <= 1.0
    assert result["n_profiles"] > 0


def test_baseline_metrics_has_both_baselines(train, tables, trained):
    import random

    _, profiles = trained
    occupations, _, _, weight_matrix = tables
    result = train.baseline_metrics(profiles[:5], occupations, weight_matrix, random.Random(19))
    assert set(result) == {"random", "popularity"}
    for name in result:
        assert set(result[name]) == {str(k) for k in train.EVAL_KS}


def test_render_markdown_contains_meta_and_metrics(train):
    payload = {
        "meta": {
            "model_version": "matcher-v1",
            "pipeline": "StandardScaler+LogisticRegression",
            "feature_dim": 144,
            "n_train_profiles": 10,
            "n_val_profiles": 5,
            "n_train_samples": 100,
            "seed": 1,
            "label_top_k": 8,
        },
        "model": {str(k): {"hit": 0.9, "recall": 0.8, "mrr": 0.85, "ndcg": 0.8} for k in train.EVAL_KS},
        "baseline": {
            name: {str(k): {"hit": 0.1, "mrr": 0.1, "ndcg": 0.1} for k in train.EVAL_KS}
            for name in ("random", "popularity")
        },
    }
    text = train.render_markdown(payload)
    assert "StandardScaler+LogisticRegression" in text
    assert "144" in text
    for k in train.EVAL_KS:
        assert f"| {k} |" in text


def test_main_writes_json_and_markdown(train, tmp_path: Path):
    code = train.main(
        [
            "--out-dir",
            str(tmp_path),
            "--per-occupation",
            "2",
            "--val-per-occupation",
            "1",
            "--quiet",
        ]
    )
    assert code == 0
    json_path = tmp_path / "train_metrics.json"
    md_path = tmp_path / "train_metrics.md"
    assert json_path.is_file() and md_path.is_file()

    import json as _json

    payload = _json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["meta"]["seed"] == train.SEED
    assert set(payload["meta"]["metrics_by_k"]) == {str(k) for k in train.EVAL_KS}
    assert "metrics_by_k" in payload["meta"]
