"""X12 漂移监控扩展的单元测试：阈值配置、训练基线指纹核对、训练基线评估。

为什么单独一个文件：
    test_monitor.py 锁的是 PSI 公式与时间切分（M2 交付）；这里锁 X12 新增的
    "参考分布来自训练数据（经 manifest 定位）"链路——指纹不符必须拒绝、
    阈值必须从配置读、训练基线评估的三档判定必须与 PSI 口径一致。

为什么全部现造数据：
    质量门必须在"只有代码和测试"的环境里跑通，本文件不读 backend/data 与
    backend/models 的任何真实产物。
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
SCRIPTS = BACKEND / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(BACKEND))

from tests._synthetic_data import write_tiny_dataset  # noqa: E402


def _load_module(name: str, path: Path):
    import importlib.util

    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


monitor = _load_module("monitor", SCRIPTS / "monitor.py")
baseline_builder = _load_module("build_profile_baseline", SCRIPTS / "build_profile_baseline.py")


def _record(count: int, level: int, evidence: str) -> dict:
    return {
        "profile": {
            "skill_count": count,
            "skills": {f"SKILL-{index:03d}": level for index in range(count)},
            "evidence_levels": {f"SKILL-{index:03d}": evidence for index in range(count)},
        }
    }


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_baseline(tmp_path: Path, data_dir: Path, dimensions: dict, profile_count: int = 3) -> Path:
    processed = data_dir / "processed"
    payload = {
        "generated_by": "test",
        "source": "test",
        "seed": 42,
        "per_occupation": 1,
        "profile_count": profile_count,
        "data_fingerprint": {
            "manifest_version": "0.0.0-test",
            "sha256": {
                name: _sha256(processed / name) for name in ("occupations.csv", "skills.csv", "occupation_skills.csv")
            },
        },
        "dimensions": dimensions,
    }
    path = tmp_path / "baseline.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def test_load_thresholds_defaults_without_file():
    missing = Path("no-such-config.json")
    stable, warn, baseline = monitor.load_thresholds(missing)
    assert (stable, warn, baseline) == (monitor.PSI_STABLE, monitor.PSI_WARN, "records")
    assert not missing.exists()


def test_load_thresholds_reads_config(tmp_path: Path):
    config = tmp_path / "monitor.json"
    config.write_text(json.dumps({"psi_stable": 0.2, "psi_warn": 0.4, "baseline": "training"}), encoding="utf-8")
    assert monitor.load_thresholds(config) == (0.2, 0.4, "training")


def test_load_thresholds_rejects_bad_values(tmp_path: Path):
    config = tmp_path / "monitor.json"
    config.write_text(json.dumps({"baseline": "whatever"}), encoding="utf-8")
    with pytest.raises(ValueError):
        monitor.load_thresholds(config)
    config.write_text(json.dumps({"psi_stable": 0.3, "psi_warn": 0.2}), encoding="utf-8")
    with pytest.raises(ValueError):
        monitor.load_thresholds(config)


def test_verify_training_baseline_accepts_matching_fingerprint(tmp_path: Path):
    data_dir = write_tiny_dataset(tmp_path / "data")
    baseline_path = _write_baseline(tmp_path, data_dir, dimensions={})
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    assert monitor.verify_training_baseline(baseline, data_dir) is None


def test_verify_training_baseline_rejects_changed_data(tmp_path: Path):
    data_dir = write_tiny_dataset(tmp_path / "data")
    baseline_path = _write_baseline(tmp_path, data_dir, dimensions={})
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    (data_dir / "processed" / "skills.csv").write_text("tampered\n", encoding="utf-8")
    problem = monitor.verify_training_baseline(baseline, data_dir)
    assert problem is not None and "skills.csv" in problem


def test_evaluate_with_baseline_levels(tmp_path: Path):
    dimensions = {
        "self_level": {"1": 0.5, "2": 0.5},
        "evidence_level": {"self": 1.0},
        "skill_count": {"1-3": 1.0},
    }
    matching = [_record(2, 1, "self"), _record(2, 2, "self")]
    result = monitor.evaluate_with_baseline(matching, dimensions)
    assert result["baseline_source"] == "training"
    assert result["dimensions"]["self_level"]["level"] == "稳定"

    drifted = [_record(2, 3, "none") for _ in range(10)]
    result = monitor.evaluate_with_baseline(drifted, dimensions)
    assert result["dimensions"]["self_level"]["level"] == "显著漂移"
    assert result["dimensions"]["evidence_level"]["level"] == "显著漂移"


def test_main_training_mode_end_to_end(tmp_path: Path):
    data_dir = write_tiny_dataset(tmp_path / "data")
    dimensions = {
        "self_level": {"1": 0.5, "2": 0.5},
        "evidence_level": {"self": 1.0},
        "skill_count": {"1-3": 1.0},
    }
    baseline_path = _write_baseline(tmp_path, data_dir, dimensions, profile_count=3)
    records_path = tmp_path / "records.jsonl"
    records_path.write_text(
        "\n".join(json.dumps(_record(2, 2, "self"), ensure_ascii=False) for _ in range(4)),
        encoding="utf-8",
    )
    exit_code = monitor.main(
        [
            "--records",
            str(records_path),
            "--baseline",
            "training",
            "--baseline-file",
            str(baseline_path),
            "--data-dir",
            str(data_dir),
            "--config",
            str(tmp_path / "no-config.json"),
            "--json",
        ]
    )
    assert exit_code == 0

    # 数据被改后必须拒绝，不产出假结论
    (data_dir / "processed" / "occupations.csv").write_text("tampered\n", encoding="utf-8")
    exit_code = monitor.main(
        [
            "--records",
            str(records_path),
            "--baseline",
            "training",
            "--baseline-file",
            str(baseline_path),
            "--data-dir",
            str(data_dir),
            "--config",
            str(tmp_path / "no-config.json"),
            "--json",
        ]
    )
    assert exit_code == 1


def test_build_baseline_from_synthetic_data(tmp_path: Path):
    data_dir = write_tiny_dataset(tmp_path / "data")
    baseline = baseline_builder.build_baseline(data_dir, seed=42, per_occupation=2, verify=False)
    assert baseline["profile_count"] == 3 * 2
    assert set(baseline["dimensions"]) == set(monitor.DIMENSIONS)
    for ratios in baseline["dimensions"].values():
        assert abs(sum(ratios.values()) - 1.0) < 1e-9
    assert baseline["data_fingerprint"]["sha256"]["skills.csv"] == _sha256(data_dir / "processed" / "skills.csv")
