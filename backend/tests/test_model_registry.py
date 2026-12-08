# -*- coding: utf-8 -*-
"""MLOps 注册表门禁：纯策略测试 + MLflow 集成的可选验收。

纯策略部分不依赖 mlflow（服务侧/CI 质量门只装 requirements.txt 也能跑）。
集成用例用 importorskip：mlflow 只装在开发/流水线环境，没装时跳过而不是假装通过。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from packages.training import registry, tracking


def test_first_promotion_needs_only_absolute_floor():
    decision = registry.evaluate_promotion({"test_hit_at_5": 0.96}, None, min_metric=0.95)

    assert decision.promoted
    assert decision.reasons == ()
    assert decision.candidate_metric == pytest.approx(0.96)
    assert decision.champion_metric is None


def test_promotion_rejects_below_floor():
    decision = registry.evaluate_promotion({"hit_at_5": 0.94}, None, min_metric=0.95)

    assert not decision.promoted
    assert any("低于绝对下限" in reason for reason in decision.reasons)


def test_promotion_rejects_regression_beyond_allowance():
    decision = registry.evaluate_promotion(
        {"test_hit_at_5": 0.955},
        {"test_hit_at_5": 0.97},
        max_regression=0.01,
    )

    assert not decision.promoted
    assert decision.champion_metric == pytest.approx(0.97)
    assert any("允许回归" in reason for reason in decision.reasons)


def test_promotion_allows_small_regression():
    decision = registry.evaluate_promotion(
        {"test_hit_at_5": 0.965},
        {"test_hit_at_5": 0.97},
        max_regression=0.01,
    )

    assert decision.promoted
    assert decision.reasons == ()


def test_champion_missing_metric_fails_closed():
    decision = registry.evaluate_promotion({"test_hit_at_5": 0.99}, {"test_mrr": 0.8})

    assert not decision.promoted
    assert any("无法比较" in reason for reason in decision.reasons)


def test_extract_metric_accepts_search_runs_prefix():
    assert registry.extract_metric({"metrics.test_hit_at_5": 0.91}) == pytest.approx(0.91)


def test_threshold_validation():
    with pytest.raises(ValueError, match="min_metric"):
        registry.evaluate_promotion({"hit_at_5": 1.0}, min_metric=1.1)
    with pytest.raises(ValueError, match="max_regression"):
        registry.evaluate_promotion({"hit_at_5": 1.0}, max_regression=-0.1)


# ---------------------------------------------------------------------------
# MLflow 集成：训练 run + 模型注册 + challenger 别名
# ---------------------------------------------------------------------------
def _tiny_model_and_bundle(tmp_path: Path):
    import pandas as pd
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler

    x = pd.DataFrame({"a": [0.0, 1.0, 0.0, 1.0], "b": [0.0, 0.0, 1.0, 1.0]})
    y = ["A", "A", "B", "B"]
    model = Pipeline([("scaler", StandardScaler()), ("model", LogisticRegression())]).fit(x, y)

    bundle_dir = tmp_path / "bundle"
    bundle_dir.mkdir()
    (bundle_dir / "model.pkl").write_bytes(b"placeholder")
    meta = {
        "model_version": "test-v0",
        "label_source": "unit-test",
        "config_fingerprint": "fingerprint",
        "data_fingerprint": {"manifest_version": "0.5.0"},
    }
    (bundle_dir / "bundle_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    reports_dir = tmp_path / "reports"
    reports_dir.mkdir()
    (reports_dir / "train_report.json").write_text("{}", encoding="utf-8")
    return model, x, bundle_dir, reports_dir, meta


def test_training_run_logs_metrics_and_registers_challenger(tmp_path):
    pytest.importorskip("mlflow", reason="mlflow 只在开发/流水线环境安装")
    model, input_example, bundle_dir, reports_dir, meta = _tiny_model_and_bundle(tmp_path)
    uri = f"sqlite:///{(tmp_path / 'mlflow.db').as_posix()}"
    model_name = "careeros_test_model"

    result = tracking.log_training_run(
        model=model,
        meta=meta,
        bundle_dir=bundle_dir,
        reports_dir=reports_dir,
        params={"seed": 42, "split_ratios": [0.7, 0.15, 0.15]},
        metrics={"test_hit_at_5": 0.96, "test_mrr": 0.8},
        input_example=input_example,
        model_name=model_name,
        register=True,
        alias="challenger",
        tracking_uri=uri,
    )

    assert result["registry"]["version"] == "1"
    assert result["registry"]["alias"] == "challenger"
    written = json.loads((bundle_dir / "bundle_meta.json").read_text(encoding="utf-8"))
    assert written["registry"]["run_id"] == result["run_id"]

    import mlflow

    mlflow.set_tracking_uri(uri)
    client = mlflow.tracking.MlflowClient()
    version = client.get_model_version_by_alias(model_name, "challenger")
    assert str(version.version) == "1"
    run = client.get_run(result["run_id"])
    assert run.data.metrics["test_hit_at_5"] == pytest.approx(0.96)
    # MLflow 3 把 sklearn 模型记成 logged model（models:/...），不再落在 run 的
    # model/ 目录；bundle/reports 仍是普通 run artifact，导出链路依赖这两个。
    artifacts = client.list_artifacts(result["run_id"])
    assert {item.path for item in artifacts} >= {"bundle", "reports"}
    registered = client.get_model_version(model_name, "1")
    assert registered.run_id == result["run_id"]
    assert registered.source
