"""离线评估模块的单元测试。

保护的是「指标算错但看起来正常」这一类静默失真：名次边界、未命中记 0、
MRR 截断口径、随机基线是否真的收敛到理论值。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from packages.training.evaluation import (
    CASES_PATH,
    evaluate,
    load_cases,
    main,
    matcher_predictor,
    metrics_of,
    permutation_baseline,
    popularity_ranking,
    random_baseline,
    ranks_of,
    render,
    render_detail,
    stratified,
)


def _case(case_id: str, target: str, stratum: str = "few") -> dict:
    return {
        "case_id": case_id,
        "occupation_id": target,
        "occupation_name": f"name-{target}",
        "stratum": stratum,
        "profile": {"skills": []},
        "profile_generic": {"skills": []},
    }


# --------------------------------------------------------------------------
# 指标口径
# --------------------------------------------------------------------------
def test_ranks_of_marks_hit_at_k_boundary():
    """第 k 名算命中，第 k+1 名不算——差一位就翻盘，必须钉死。"""
    orders = [["A", "B", "C", "D", "E", "F"], ["A", "B", "C", "D", "E", "F"]]
    targets = ["E", "F"]
    assert ranks_of(orders, targets, 5) == [5, 0]


def test_ranks_of_zero_for_missing_target():
    """目标根本不在返回列表里，也只能记 0，不能抛异常。"""
    assert ranks_of([["A", "B"]], ["Z"], 5) == [0]


def test_metrics_of_perfect_and_empty_hits():
    assert metrics_of([1, 1], 5) == {"top1": 1.0, "hitk": 1.0, "mrr": 1.0}
    assert metrics_of([0, 0], 5) == {"top1": 0.0, "hitk": 0.0, "mrr": 0.0}


def test_metrics_of_mrr_uses_reciprocal_rank_not_raw_rank():
    """rank 2 应贡献 0.5 而不是 0.2；未命中贡献 0。"""
    got = metrics_of([2, 0, 4], 5)
    assert got["mrr"] == pytest.approx((0.5 + 0 + 0.25) / 3)
    assert got["hitk"] == pytest.approx(2 / 3)
    assert got["top1"] == 0.0


def test_metrics_of_rejects_empty_sequence():
    with pytest.raises(ValueError):
        metrics_of([], 5)


# --------------------------------------------------------------------------
# 评估与分层
# --------------------------------------------------------------------------
def test_evaluate_uses_predictor_and_reports_detail():
    cases = [_case("c1", "A"), _case("c2", "B", "mid")]
    orders = {"c1": ["A", "X"], "c2": ["X", "B"]}
    run = evaluate(lambda case: orders[case["case_id"]], cases, 5)
    assert run["ranks"] == [1, 2]
    assert run["metrics"]["top1"] == pytest.approx(0.5)
    assert run["detail"][1]["top1_name"] == "X"


def test_stratified_groups_by_stratum():
    cases = [_case("c1", "A", "few"), _case("c2", "B", "many")]
    run = evaluate(lambda case: [case["occupation_id"]], cases, 5)
    groups = stratified(run["detail"], 5)
    assert set(groups) == {"few", "many"}
    assert groups["few"]["hitk"] == 1.0


# --------------------------------------------------------------------------
# 基线
# --------------------------------------------------------------------------
def test_random_baseline_converges_to_theory():
    """随机基线必须收敛到 1/N 与 k/N，否则标注集被特殊挑选过。"""
    universe = [f"OCC-{i}" for i in range(28)]
    cases = [_case(f"c{i}", universe[i]) for i in range(20)]
    got = random_baseline(universe, cases, 5, trials=3000)
    assert got["top1"] == pytest.approx(1 / 28, abs=0.01)
    assert got["hitk"] == pytest.approx(5 / 28, abs=0.01)


def test_permutation_baseline_falls_back_to_random():
    """标签打乱后指标应回落到随机水平，否则说明存在数据泄漏。"""
    import random

    rng = random.Random(20261201)
    targets = [f"OCC-{i}" for i in range(20)]
    orders = []
    for _ in targets:
        shuffled = targets[:] + [f"OCC-{i}" for i in range(20, 28)]
        rng.shuffle(shuffled)
        orders.append(shuffled)
    got = permutation_baseline(orders, targets, 5, trials=1000)
    assert got["hitk"] == pytest.approx(5 / 28, abs=0.03)


def test_popularity_ranking_covers_every_occupation_once():
    """热度排序是固定列表：必须覆盖全部 28 个职业且无重复。"""
    import pandas as pd

    ids = sorted(pd.read_csv(CASES_PATH.parents[1] / "processed" / "occupations.csv")["occupation_id"])
    order = popularity_ranking(ids)
    assert len(order) == len(ids)
    assert set(order) == set(ids)
    assert order[0] != "" and len(order) == len(set(order))


# --------------------------------------------------------------------------
# 标注集与入口
# --------------------------------------------------------------------------
def test_load_cases_returns_twenty_labeled_examples():
    cases = load_cases()
    assert len(cases) == 20
    assert {c["stratum"] for c in cases} == {"few", "mid", "many"}
    for case in cases:
        assert case["profile"]["skills"], f"{case['case_id']} 画像为空"
        assert case["profile_generic"]["skills"], f"{case['case_id']} 通用画像为空"


def test_load_cases_rejects_empty_set(tmp_path: Path):
    path = tmp_path / "empty.json"
    path.write_text(json.dumps({"cases": []}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_cases(path)


def test_load_cases_rejects_missing_field(tmp_path: Path):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"cases": [{"case_id": "x"}]}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_cases(path)


def test_matcher_predictor_rejects_case_without_profile():
    with pytest.raises(ValueError):
        matcher_predictor("profile")({"case_id": "x"})


def test_matcher_predictor_dedup_changes_result_set():
    """关闭去重后返回的职业集合不应变少——去重只会剔除。"""
    case = load_cases()[0]
    with_dedup = matcher_predictor("profile")(case)
    without = matcher_predictor("profile", diversity_theta=1.0)(case)
    assert len(without) >= len(with_dedup)


def test_render_contains_every_row_and_header():
    metrics = {"a": {"top1": 0.5, "hitk": 0.75, "mrr": 0.6}}
    strat = {"few": {"top1": 1.0, "hitk": 1.0, "mrr": 1.0}}
    text = render(metrics, strat, 20, 5)
    assert "Top-K=5" in text and "样本 20 例" in text
    assert "| a |" in text and "75.0%" in text
    assert "技能少（12-15 条）" in text


def test_render_detail_fills_dash_for_miss():
    detail = [{"case_id": "c1", "occupation_name": "n", "stratum": "few", "rank": 0, "top1_name": "x"}]
    assert "| - |" in render_detail(detail, 5)


def test_main_runs_end_to_end_with_small_trials(capsys):
    code = main(["--trials", "200", "--detail"])
    assert code == 0
    out = capsys.readouterr().out
    assert "离线排序质量" in out
    assert "matcher（区分画像，方向性技能）" in out
    assert "基线：随机" in out
