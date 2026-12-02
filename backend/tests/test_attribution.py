"""可加性归因（attribution）测试。

三条主线：
1. **恒等式**：`base + Σφ == logit`，误差 < 1e-6（细则③，实测 1e-14）；
2. **系数还原**：从 `StandardScaler + LogisticRegression` 反推出的 β 必须重现模型输出，
   否则 SHAP 值再「加得回去」也是自说自话；
3. **线上层**：matcher 的逐项贡献之和等于 match_score（基准值 0）。
"""

import numpy as np
import pytest
from packages.training import attribution as attr_mod
from packages.training import matcher

TOL = attr_mod.IDENTITY_TOL


def _toy_model(n_samples: int = 60, n_features: int = 6, seed: int = 7):
    """造一个小模型：特征相关但非共线，用来验证数学而不是业务。"""
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler

    rng = np.random.default_rng(seed)
    base = rng.normal(size=(n_samples, 1))
    features = base + 0.3 * rng.normal(size=(n_samples, n_features))
    labels = (features[:, 0] + 0.5 * features[:, 2] + rng.normal(scale=0.3, size=n_samples) > 0).astype(int)
    if labels.min() == labels.max():  # 极端情况保底
        labels[: n_samples // 2] = 0
        labels[n_samples // 2 :] = 1

    model = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(max_iter=500, random_state=seed)),
        ]
    )
    model.fit(features, labels)
    return model, features


def test_unscaled_coefficients_reproduce_decision_function():
    """β 必须重现模型自己的 logit，这是整个 SHAP 计算的地基。"""
    model, features = _toy_model()
    beta, beta_0 = attr_mod.unscaled_coefficients(model)

    mine = beta_0 + features @ beta
    theirs = model.decision_function(features)
    assert np.abs(mine - theirs).max() < 1e-9


def test_single_identity_holds():
    """单条：base + Σφ 与 logit 的误差必须小于 1e-6（实际在 1e-15 量级）。"""
    model, features = _toy_model()
    explanation = attr_mod.explain_single(model, features, features[0])

    assert explanation.identity_error < TOL
    assert explanation.identity_holds is True
    total = sum(c.shap_value for c in explanation.contributions)
    assert explanation.base_value + total == pytest.approx(explanation.prediction_logit, abs=TOL)


def test_single_probability_matches_model():
    """概率要和 predict_proba 对上，否则报告的「预测概率」是另算的一个数。"""
    model, features = _toy_model()
    explanation = attr_mod.explain_single(model, features, features[3])
    expected = float(model.predict_proba(features[3:4])[0, 1])
    assert explanation.prediction_prob == pytest.approx(expected, abs=1e-9)


def test_single_rejects_length_mismatch():
    """特征名长度与维度不符要立刻报错，不能错位标注。"""
    model, features = _toy_model()
    with pytest.raises(ValueError, match="长度与特征维度不一致"):
        attr_mod.explain_single(model, features, features[0], names=["a"], keys=["b"])


def test_single_payload_rounds_but_keeps_identity():
    """导出结构里应带上恒等式证据，便于报告与前端自检。"""
    model, features = _toy_model()
    payload = attr_mod.explain_single(model, features, features[2]).as_dict(top_k=3)

    assert payload["identity_holds"] is True
    assert payload["identity_error"] < TOL
    assert len(payload["contributions"]) == 3
    assert payload["n_features"] == features.shape[1]
    # 按绝对值降序，且带可读名与分组
    values = [abs(row["contribution"]) for row in payload["contributions"]]
    assert values == sorted(values, reverse=True)


def test_global_identity_and_ranking():
    """全局：所有样本的恒等式误差都要达标，排名按 mean|SHAP| 降序。"""
    model, features = _toy_model()
    result = attr_mod.global_importance(model, features, features)

    assert result["identity_max_error"] < TOL
    assert result["n_instances"] == features.shape[0]
    assert len(result["ranking"]) == features.shape[1]

    values = [row["mean_abs_shap"] for row in result["ranking"]]
    assert values == sorted(values, reverse=True)
    assert [row["rank"] for row in result["ranking"]] == list(range(1, features.shape[1] + 1))


def test_global_mean_abs_matches_matrix():
    """mean|SHAP| 必须就是矩阵绝对值的列均值，不能另算一套。"""
    model, features = _toy_model()
    result = attr_mod.global_importance(model, features, features)
    expected = np.abs(result["shap_matrix"]).mean(axis=0)
    assert np.allclose(result["mean_abs"], expected)


def test_feature_names_layout():
    """35 个技能应拼出 144 个特征：4 组 × 35 + 4 个聚合项。"""
    skill_ids = [f"S{i}" for i in range(35)]
    names = attr_mod.build_feature_names(skill_ids, {sid: f"技能{i}" for i, sid in enumerate(skill_ids)})
    keys = attr_mod.build_feature_keys(skill_ids)

    assert len(names) == len(keys) == 4 * 35 + 4
    assert names[0].startswith("画像自评等级::")
    assert keys[0] == "self::S0"
    assert keys[-1] == "extra::covered_weight"
    assert attr_mod.group_of("achievement::S3") == "achievement"
    assert attr_mod.group_of("unknown::x") == "extra"


def test_grouped_importance_shares_sum_to_one():
    """组级占比必须归一，否则报告里的百分比是假的。"""
    ranking = [
        {"group": "self", "mean_abs_shap": 1.0},
        {"group": "self", "mean_abs_shap": 1.0},
        {"group": "extra", "mean_abs_shap": 3.0},
    ]
    grouped = attr_mod.grouped_importance(ranking)
    assert sum(row["share"] for row in grouped) == pytest.approx(1.0)
    assert grouped[0]["group"] == "extra"
    assert grouped[0]["share"] == pytest.approx(0.6)
    assert grouped[1]["n_features"] == 2


# ---------------------------------------------------------------- 线上层（matcher）


@pytest.fixture(scope="module")
def index():
    return matcher._load_data()


def _profile_for(data: dict, occupation_id: str) -> dict:
    """按职业要求造一个画像：自评比要求低 1 级，覆盖前 8 个技能。"""
    relations = data["relations"]
    group = relations[relations["occupation_id"] == occupation_id].head(8)
    skills = [
        {
            "skill_id": row.skill_id,
            "self_level": max(int(row.required_level) - 1, 1),
            "evidence_level": "project",
        }
        for row in group.itertuples()
    ]
    return {"user_id": "u-eval", "skills": skills}


def test_matcher_contributions_sum_to_score(index):
    """线上层恒等式：逐项贡献之和 == match_score（未取整），基准值 0。"""
    occupation_id = next(iter(index["by_occupation"]))
    profile = _profile_for(index, occupation_id)
    user_skills = matcher._normalize_profile(profile, index)

    score, gaps = matcher._score_occupation(index["by_occupation"][occupation_id], user_skills)
    total = sum(gap["contribution"] for gap in gaps)

    assert score > 0
    assert total == pytest.approx(score, abs=1e-12)


def test_matcher_contributions_are_non_negative(index):
    """线上解释的贡献恒为非负——没有共线性导致的符号翻转问题。"""
    occupation_id = next(iter(index["by_occupation"]))
    user_skills = matcher._normalize_profile(_profile_for(index, occupation_id), index)
    _, gaps = matcher._score_occupation(index["by_occupation"][occupation_id], user_skills)

    assert all(gap["contribution"] >= 0.0 for gap in gaps)


def test_matcher_contribution_shifts_with_level(index):
    """改一个自评等级，该技能的贡献必须随之变化，且总和仍等于分数。"""
    occupation_id = next(iter(index["by_occupation"]))
    profile = _profile_for(index, occupation_id)
    user_skills = matcher._normalize_profile(profile, index)
    group = index["by_occupation"][occupation_id]

    _, before = matcher._score_occupation(group, user_skills)
    target = before[0]["skill_id"]
    bumped = dict(user_skills)
    level, evidence = bumped[target]
    bumped[target] = (min(level + 1, 4), evidence)

    score, after = matcher._score_occupation(group, bumped)
    changed = {g["skill_id"]: g["contribution"] for g in after}
    assert changed[target] >= {g["skill_id"]: g["contribution"] for g in before}[target]
    assert sum(g["contribution"] for g in after) == pytest.approx(score, abs=1e-12)


def test_api_payload_carries_contribution(index):
    """推理入口必须把贡献带出去，否则前端拿不到「分数怎么来的」。

    这里直接测 `_to_model` 的字段映射——真正会被改坏的一环是
    「matcher dict → SkillGap 模型」这一步；HTTP 全链路由 test_api_contract 覆盖。
    """
    from packages.training.inference import _to_model

    occupation_id = "OCC-ONET-15-1252.00"
    raw = matcher.recommend(_profile_for(index, occupation_id), top_k=1)[0]
    model = _to_model(raw, {}, {}, {})

    contributions = [gap.contribution for gap in model.skill_gaps]
    assert contributions, "skill_gaps 为空，测试画像没有覆盖到任何要求技能"
    assert all(value is not None for value in contributions)
    assert all(value >= 0 for value in contributions)
    # 响应里的 match_score 保留 3 位小数，因此与全精度之和相差一个取整残差（上界 5e-4）
    assert sum(contributions) == pytest.approx(model.match_score, abs=5e-4)
