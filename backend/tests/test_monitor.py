"""monitor.py 的单元测试：PSI 计算、阈值判定、切分与边界（M2 漂移监控）。

为什么单独测：
    漂移监控的风险是「算错了但看起来正常」——PSI 公式方向写反、阈值等号取错、
    空分布返回 0 还是报错，都会让报告给出错误结论却不报错。这里锁住这几个点。

为什么用 importlib 加载：
    backend/scripts 不是包，也没有 __init__.py；与 test_artifact_freshness.py
    加载校验脚本的做法保持一致。
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
MONITOR_PATH = BACKEND / "scripts" / "monitor.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("_careeros_monitor", MONITOR_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


monitor = _load_module()


def _record(count: int, level: int, evidence: str) -> dict:
    """造一条与 prediction_log.build_record 同构的记录。"""
    return {
        "profile": {
            "skill_count": count,
            "skills": {f"SKILL-{index:03d}": level for index in range(count)},
            "evidence_levels": {
                f"SKILL-{index:03d}": evidence for index in range(count)
            },
        }
    }


def test_psi_same_distribution_is_zero():
    dist = {"1": 0.4, "2": 0.4, "3": 0.2}
    assert monitor.psi(dist, dist) == pytest.approx(0.0, abs=1e-12)


def test_psi_disjoint_distribution_exceeds_threshold():
    """两期完全没有交集时，PSI 必须显著大于 0.25，而不是因为平滑项被压到阈值下。"""
    assert monitor.psi({"a": 1.0}, {"b": 1.0}) > 0.25


def test_psi_empty_side_returns_zero():
    """缺数据不等于漂移：任一侧为空返回 0，由报告层标注「缺数据」。"""
    assert monitor.psi({}, {"a": 1.0}) == 0.0
    assert monitor.psi({"a": 1.0}, {}) == 0.0


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (0.0, "稳定"),
        (0.0999, "稳定"),
        (0.1, "轻微漂移"),
        (0.2499, "轻微漂移"),
        (0.25, "显著漂移"),
        (9.0, "显著漂移"),
    ],
)
def test_classify_boundaries(value, expected):
    """0.1 与 0.25 的等号归属是判定口径的一部分，改阈值必须同时改这里。"""
    assert monitor.classify(value) == expected


@pytest.mark.parametrize(
    ("count", "expected"),
    [
        (0, "0"),
        (1, "1-3"),
        (3, "1-3"),
        (4, "4-6"),
        (6, "4-6"),
        (7, "7-9"),
        (9, "7-9"),
        (10, "10+"),
    ],
)
def test_skill_count_bins(count, expected):
    assert monitor._skill_count_bin(count) == expected


def test_evaluate_returns_three_dimensions():
    records = [_record(5, 2, "course") for _ in range(10)]
    result = monitor.evaluate(records)
    assert set(result["dimensions"]) == set(monitor.DIMENSIONS)
    assert result["baseline_size"] + result["current_size"] == 10


def test_evaluate_rejects_single_record():
    """只有一条记录时无法切分基线与当前，必须报错而不是给出 0。"""
    with pytest.raises(ValueError):
        monitor.evaluate([_record(5, 2, "course")])


def test_legacy_record_without_evidence_field_reports_zero():
    """旧记录没有 evidence_levels 字段：该项 PSI 为 0，不得抛异常。"""
    legacy = [
        {"profile": {"skill_count": 3, "skills": {"a": 2, "b": 2, "c": 1}}}
        for _ in range(10)
    ]
    result = monitor.evaluate(legacy)
    assert result["dimensions"]["evidence_level"]["psi"] == 0.0
