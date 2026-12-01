# -*- coding: utf-8 -*-
"""M8：在 tmp 现造的小数据上跑通 prepare(载入) → train → predict 完整链路。

用 subprocess 调真实入口脚本，验证的是"一条命令能跑"本身，
而不是函数级拼装；同时覆盖删列报错、模型包防篡改与报告确定性。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from tests._synthetic_data import write_tiny_dataset

BACKEND = Path(__file__).resolve().parents[1]


def _run(*args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
    )


def _train(data_root: Path, models_dir: Path, reports_dir: Path) -> subprocess.CompletedProcess:
    return _run(
        str(BACKEND / "scripts" / "train_distill.py"),
        "--data-root",
        str(data_root),
        "--models-dir",
        str(models_dir),
        "--reports-dir",
        str(reports_dir),
        "--per-occupation",
        "40",
    )


def test_e2e_prepare_train_predict(tmp_path):
    data_root = write_tiny_dataset(tmp_path / "data")
    models_dir = tmp_path / "models"
    reports_dir = tmp_path / "reports"

    result = _train(data_root, models_dir, reports_dir)
    assert result.returncode == 0, result.stderr

    report = json.loads((reports_dir / "train_report.json").read_text(encoding="utf-8"))
    assert set(report["metrics"]["model"]) == {"top1_agreement", "hit_at_5", "mrr", "ndcg_at_5"}
    assert set(report["metrics"]["comparison_model"]) == {"top1_agreement", "hit_at_5", "mrr", "ndcg_at_5"}
    assert set(report["metrics"]["baselines"]) == {"random", "popularity"}
    assert report["decision_rule"]["selected_on"] == "validation"
    # X1：决策树对比行必须出现在代码生成的报告里（同口径三/四行并排）
    report_md = (reports_dir / "train_report.md").read_text(encoding="utf-8")
    assert "决策树（对比模型）" in report_md

    meta = json.loads((models_dir / "bundle_meta.json").read_text(encoding="utf-8"))
    feature_list = list(meta["feature_list"])
    assert feature_list == ["SKILL-A", "SKILL-B", "SKILL-C"]

    samples = tmp_path / "samples.csv"
    rows = [
        "sample_id," + ",".join(feature_list),
        "s1," + ",".join(str((i + 3) % 5) for i in range(len(feature_list))),
        "s2," + ",".join(str((i + 1) % 5) for i in range(len(feature_list))),
    ]
    samples.write_text("\n".join(rows) + "\n", encoding="utf-8")

    result = _run(
        str(BACKEND / "scripts" / "predict.py"),
        "--input",
        str(samples),
        "--bundle",
        str(models_dir),
        "--explain",
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    k = payload["decision_rule"]["k"]
    assert payload["sample_count"] == 2
    assert all(0 < len(item["predictions"]) <= k for item in payload["predictions"])
    assert payload["additivity_max_residual"] < 1e-6
    # X4①：每条预测返回基准值 + 全部特征的贡献（非 top-N），后端按 |贡献| 降序排好
    explanation = payload["explanations"][0]
    assert explanation["unit"].startswith("logit")
    assert len(explanation["contributions"]) == len(feature_list)
    magnitudes = [abs(item["contribution_logit"]) for item in explanation["contributions"]]
    assert magnitudes == sorted(magnitudes, reverse=True)
    assert "contributions_note" in explanation
    assert {"skill_id", "skill_name", "skill_name_zh", "contribution_logit"} <= set(explanation["contributions"][0])
    # X4 二档：基准值取人群平均（全训练集），随模型包导出
    assert len(meta["background_mean_scaled"]) == len(feature_list)

    # 破坏实验一：删掉一个特征列 → 明确报错并点名缺失列
    broken = tmp_path / "broken.csv"
    broken_rows = [
        "sample_id," + ",".join(feature_list[1:]),
        "s1," + ",".join("2" for _ in feature_list[1:]),
    ]
    broken.write_text("\n".join(broken_rows) + "\n", encoding="utf-8")
    result = _run(
        str(BACKEND / "scripts" / "predict.py"),
        "--input",
        str(broken),
        "--bundle",
        str(models_dir),
    )
    assert result.returncode == 2
    assert feature_list[0] in result.stderr

    # 破坏实验二：元数据特征清单被篡改 → 拒绝加载
    tampered = json.loads((models_dir / "bundle_meta.json").read_text(encoding="utf-8"))
    tampered["feature_list"] = feature_list[:-1]
    (models_dir / "bundle_meta.json").write_text(json.dumps(tampered), encoding="utf-8")
    result = _run(
        str(BACKEND / "scripts" / "predict.py"),
        "--input",
        str(samples),
        "--bundle",
        str(models_dir),
    )
    assert result.returncode == 3
    assert "特征" in result.stderr


def test_train_report_is_deterministic(tmp_path):
    """删掉重跑内容不变：两次独立训练产出的报告逐字节一致。"""
    data_root = write_tiny_dataset(tmp_path / "data")
    first = _train(data_root, tmp_path / "models-a", tmp_path / "reports-a")
    second = _train(data_root, tmp_path / "models-b", tmp_path / "reports-b")
    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    for name in ("train_report.json", "train_report.md"):
        assert (tmp_path / "reports-a" / name).read_bytes() == (tmp_path / "reports-b" / name).read_bytes()


def test_e2e_deep_eval_report(tmp_path):
    """X2/X4：evaluate_deep.py 在 tmp 小数据上跑通，产物齐全且两次逐字节一致。"""
    data_root = write_tiny_dataset(tmp_path / "data")

    def run(tag: str) -> subprocess.CompletedProcess:
        reports_dir = tmp_path / f"reports-{tag}"
        result = _run(
            str(BACKEND / "scripts" / "evaluate_deep.py"),
            "--data-root",
            str(data_root),
            "--reports-dir",
            str(reports_dir),
            "--per-occupation",
            "40",
            "--bootstrap",
            "20",
        )
        return result

    first = run("a")
    second = run("b")
    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    for name in ("deep_eval.json", "deep_eval.md"):
        assert (tmp_path / "reports-a" / name).read_bytes() == (tmp_path / "reports-b" / name).read_bytes()

    report = json.loads((tmp_path / "reports-a" / "deep_eval.json").read_text(encoding="utf-8"))
    assert set(report["bootstrap"]) >= {"top1_agreement", "hit_at_5", "mrr", "ndcg_at_5", "n_boot", "seed"}
    assert set(report["slices"]) == {"difficulty", "skill_count", "occupation"}
    # 小数据切片量不足守门门槛时也不报错，checked 为空是合法结果
    assert report["slice_guard"]["difficulty"]["min_slice_size"] == 30
    assert "brier_multiclass" in report["calibration"] and "ece_top1" in report["calibration"]
    assert "top_confusions" in report["errors"]
    audit = report["explain_audit"]
    assert "全训练集" in audit["background"]
    assert set(audit) >= {"background", "stability", "knowledge_alignment", "slice_diff"}
    assert audit["stability"]["worst_max_abs_delta_phi"] >= 0.0
