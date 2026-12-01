#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @File       : test_model_bundle.py
# @Path       : backend/tests/test_model_bundle.py
# @Project    : CareerOS
# @Author     : 2428324206代旭
# @Date       : 2026-12-01 19:50:00
# @Version    : v1.0.0
"""模型包验收（收尾清单 M7 第 7 条，7 分）。

清单给的验收动作只有一句：「删除 samples.csv 其中一列 → 报错并指明缺失列名」。
这一句背后其实是四类要求，逐条落成用例：
    缺口①包 + 元数据      → test_bundle_meta_is_complete
    缺口②CLI 输出预测/决策/解释 → test_predict_cli_prints_prediction_decision_explanation
    缺口③输入校验          → test_missing_column_* / test_level_* / test_unknown_skill_*
    缺口④加载校验          → test_load_rejects_{version,feature,fingerprint}_mismatch

另有两条兜住"解释不能说谎"（M6 的等式要求在这里也守住）：
    test_explanation_closure_within_tolerance —— base + Σ贡献 == 输出，误差 < 1e-8
    test_score_matches_matcher                —— 包的分数与在线服务同源（防口径漂移）

为什么用例都在 tmp_path 里建包：
    backend/models/bundle 是本机跑 CLI 用的真实产物（已 gitignore）。测试直接改它，
    跑一次测试就把演示用的包换掉了，第二天答辩现场"和昨天截图不一样"。
"""

import csv
import importlib.util
import json
from pathlib import Path

import pytest
from packages.service.knowledge import load_occupation_requirements
from packages.training import matcher
from packages.training.bundle import (
    BUNDLE_VERSION,
    BundleInputError,
    BundleLoadError,
    build_bundle,
    load_bundle,
    read_samples,
)

BACKEND = Path(__file__).resolve().parents[1]
SAMPLES = BACKEND / "data" / "samples.csv"

# 492 条关联只读一次：每个用例都读一遍会让这组测试慢 10 秒
REQUIREMENTS = load_occupation_requirements()


def _build(tmp_path: Path) -> Path:
    """在临时目录建一个 matcher 包，返回目录。"""
    dest = tmp_path / "bundle"
    build_bundle(dest, backend="matcher", occupation_requirements=REQUIREMENTS)
    return dest


def _write_csv(path: Path, header: list[str], rows: list[list[str]]) -> Path:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)
    return path


# ---------------------------------------------------------------------------
# 缺口①：包与元数据
# ---------------------------------------------------------------------------
def test_bundle_meta_is_complete(tmp_path):
    """meta.json 六项齐全，且每项都能被下游直接使用（不是占位符）。"""
    dest = _build(tmp_path)
    meta = json.loads((dest / "meta.json").read_text(encoding="utf-8"))

    assert meta["bundle_version"] == BUNDLE_VERSION
    assert meta["backend"] == "matcher"
    assert meta["contribution_unit"] == "score"
    # 特征清单：知识库里被职业引用过的技能（当前 33 条；另 2 条零引用不进输入空间）
    assert len(meta["feature_names"]) == len(set(meta["feature_names"]))
    assert all(name.startswith("SKILL-ONET-") for name in meta["feature_names"])
    # 决策规则：模式 + top_k + 阈值三项都要在，阈值允许 None 但要显式写出来
    assert meta["decision_rule"]["mode"] == "rank_top_k"
    assert meta["decision_rule"]["top_k"] == matcher.TOP_K_DEFAULT
    assert "threshold" in meta["decision_rule"]
    # 数据指纹：版本 + 三表 sha256（长度 64 的十六进制）
    fingerprint = meta["data_fingerprint"]
    assert fingerprint["dataset_version"]
    assert set(fingerprint["sha256"]) == {"occupations.csv", "skills.csv", "occupation_skills.csv"}
    assert all(len(value) == 64 for value in fingerprint["sha256"].values())
    # 训练指纹：规则后端没有训练过程，如实留空而不是编一个种子
    assert meta["training_fingerprint"]["seed"] is None
    assert "matcher-v1" in meta["training_fingerprint"]["label_source"]


# ---------------------------------------------------------------------------
# 缺口④：加载校验（版本 / 清单 / 指纹，任一不符即拒绝）
# ---------------------------------------------------------------------------
def test_load_rejects_version_mismatch(tmp_path):
    dest = _build(tmp_path)
    meta = json.loads((dest / "meta.json").read_text(encoding="utf-8"))
    meta["bundle_version"] = "0.0.1"
    (dest / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(BundleLoadError, match="包版本"):
        load_bundle(dest, occupation_requirements=REQUIREMENTS)


def test_load_rejects_feature_mismatch(tmp_path):
    dest = _build(tmp_path)
    meta = json.loads((dest / "meta.json").read_text(encoding="utf-8"))
    dropped = meta["feature_names"].pop()
    (dest / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(BundleLoadError, match="特征清单") as excinfo:
        load_bundle(dest, occupation_requirements=REQUIREMENTS)
    assert dropped in str(excinfo.value)


def test_load_rejects_data_fingerprint_mismatch(tmp_path):
    dest = _build(tmp_path)
    meta = json.loads((dest / "meta.json").read_text(encoding="utf-8"))
    meta["data_fingerprint"]["sha256"]["occupations.csv"] = "0" * 64
    (dest / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(BundleLoadError, match="数据指纹"):
        load_bundle(dest, occupation_requirements=REQUIREMENTS)


# ---------------------------------------------------------------------------
# 缺口③：输入校验（缺列 / 类型 / 越界 / 未知技能）
# ---------------------------------------------------------------------------
def test_missing_column_error_names_the_column(tmp_path):
    """清单的验收动作：删掉一列 → 报错必须点名少的是哪一列。"""
    broken = _write_csv(
        tmp_path / "samples_missing_level.csv",
        ["user_id", "skill_id", "evidence_level"],
        [["U001", "SKILL-ONET-2.A.1.a", "project"]],
    )

    with pytest.raises(BundleInputError) as excinfo:
        read_samples(broken)

    message = str(excinfo.value)
    assert "self_level" in message  # 缺失列名
    assert "user_id" in message  # 顺带告诉他现在有哪些列，省一轮来回


def test_level_must_be_integer(tmp_path):
    broken = _write_csv(
        tmp_path / "samples_bad_type.csv",
        ["user_id", "skill_id", "self_level"],
        [["U001", "SKILL-ONET-2.A.1.a", "abc"]],
    )

    with pytest.raises(BundleInputError, match="不是整数"):
        read_samples(broken)


def test_level_out_of_range_is_rejected(tmp_path):
    broken = _write_csv(
        tmp_path / "samples_out_of_range.csv",
        ["user_id", "skill_id", "self_level"],
        [["U001", "SKILL-ONET-2.A.1.a", "9"]],
    )

    with pytest.raises(BundleInputError, match="超出允许范围"):
        read_samples(broken)


def test_unknown_skill_is_rejected_not_silently_ignored(tmp_path):
    """知识库里有、但没被任何职业引用的技能（Equipment Selection）必须报错。

    这种技能传进 matcher 会被静默忽略、贡献 0 分，接口照样返回 200——
    与"越界等级被静默丢弃"是同一类问题，所以这里要求显式失败。
    """
    path = _write_csv(
        tmp_path / "samples_unknown_skill.csv",
        ["user_id", "skill_id", "self_level"],
        [["U001", "SKILL-ONET-2.B.3.c", "3"]],  # Equipment Selection
    )
    bundle = load_bundle(_build(tmp_path / "b"), occupation_requirements=REQUIREMENTS)

    with pytest.raises(BundleInputError, match="SKILL-ONET-2.B.3.c"):
        bundle.predict(read_samples(path)[0])


# ---------------------------------------------------------------------------
# 缺口②：预测 + 决策 + 解释（外加等式闭合与口径对账）
# ---------------------------------------------------------------------------
def test_prediction_includes_decision_and_explanation(tmp_path):
    bundle = load_bundle(_build(tmp_path), occupation_requirements=REQUIREMENTS)
    profile = read_samples(SAMPLES)[0]

    result = bundle.predict(profile)

    assert set(result) == {"user_id", "prediction", "decision", "explanation"}
    assert result["prediction"]["rank"] == 1
    assert 0.0 <= result["prediction"]["score"] <= 1.0
    assert result["decision"]["mode"] == "rank_top_k"
    assert result["explanation"]["unit"] == "score"
    assert result["explanation"]["contributions"], "解释不能是空列表"


def test_explanation_closure_within_tolerance(tmp_path):
    """M6 的核心断言：base + Σ贡献 必须等于模型输出（< 1e-8，清单要求 1e-6）。"""
    bundle = load_bundle(_build(tmp_path), occupation_requirements=REQUIREMENTS)

    for profile in read_samples(SAMPLES):
        explanation = bundle.predict(profile)["explanation"]
        total = explanation["base"] + sum(item["contribution"] for item in explanation["contributions"])
        assert abs(total - explanation["top1_score"]) < 1e-8, profile["user_id"]
        assert explanation["closure_error"] < 1e-8
        # 贡献按大小降序，不是按技能表顺序——解释要能直接读
        values = [item["contribution"] for item in explanation["contributions"]]
        assert values == sorted(values, reverse=True)


def test_score_matches_matcher(tmp_path):
    """包的分数与在线服务同源：和 matcher.recommend 的 top-1 一致（3 位小数）。

    这条是防"两套权重"的守门员：bundle 里算贡献用的权重如果和 matcher 的
    不是同一批（比如 importance 归一化公式改了但只改了一边），这条立刻红。
    """
    bundle = load_bundle(_build(tmp_path), occupation_requirements=REQUIREMENTS)
    profile = read_samples(SAMPLES)[1]

    ours = bundle.predict(profile)["prediction"]
    theirs = matcher.recommend({"user_id": profile["user_id"], "skills": profile["skills"]}, top_k=5)[0]

    assert ours["occupation_id"] == theirs["occupation_id"]
    assert ours["score"] == theirs["match_score"]


# ---------------------------------------------------------------------------
# CLI 层（清单的两条命令）
# ---------------------------------------------------------------------------
def test_predict_cli_exits_2_on_missing_column(tmp_path, capsys):
    predict = _load_script("predict")

    broken = _write_csv(
        tmp_path / "samples_missing_user.csv",
        ["skill_id", "self_level"],
        [["SKILL-ONET-2.A.1.a", "3"]],
    )

    code = predict.main(["--input", str(broken), "--bundle", str(_build(tmp_path))])

    assert code == 2
    assert "user_id" in capsys.readouterr().err


def test_explain_cli_closes_the_equation(tmp_path, capsys):
    explain = _load_script("explain")

    dest = _build(tmp_path)
    first_user = read_samples(SAMPLES)[0]["user_id"]

    code = explain.main(
        ["--input", str(SAMPLES), "--user-id", first_user, "--bundle", str(dest)]
    )

    out = capsys.readouterr().out
    assert code == 0
    assert "等式闭合" in out
    assert "基准值 base" in out


def test_explain_cli_rejects_unknown_user(tmp_path, capsys):
    explain = _load_script("explain")

    code = explain.main(
        ["--input", str(SAMPLES), "--user-id", "NOPE", "--bundle", str(_build(tmp_path))]
    )

    assert code == 2
    assert "找不到画像" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# 脚本导入垫片：backend/scripts 不是包，用 importlib 按路径加载
# ---------------------------------------------------------------------------
def _load_script(module_name: str):
    script_path = BACKEND / "scripts" / f"{module_name}.py"
    spec = importlib.util.spec_from_file_location(f"{module_name}_script", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
