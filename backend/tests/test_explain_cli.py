#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @File       : test_explain_cli.py
# @Path       : backend/tests/test_explain_cli.py
# @Project    : CareerOS
# @Author     : 2428324206代旭
# @Date       : 2026-12-01 20:30:00
# @Version    : v1.0.0
"""`explain 单条命令` 的验收（M6 归代旭的那半条）。

为什么这里不再重测 SHAP 数学
--------------------------
φ 的正确性在 `tests/test_training_pipeline.py` 里已经钉死了：基准值 + 全部贡献 =
原始输出（容差 1e-6），且与 `shap.LinearExplainer` 对照 `atol=1e-8`。这里重复算一遍
只是把同一件事测两遍，跑得更慢。

这组用例守的是**命令本身**：存在、能跑、三种结果能被退出码区分开。
验收原文是一句命令，不是一段函数调用——命令不存在或退出码永远 0，数学再对也过不了。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
MODELS = BACKEND / "models"


def _load_explain():
    """按路径加载 backend/scripts/explain.py（scripts 不是包，不能直接 import）。"""
    script = BACKEND / "scripts" / "explain.py"
    spec = importlib.util.spec_from_file_location("explain_cli", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_explain_cli_closes_the_equation(capsys):
    """正常路径：退出码 0，且 base + Σφ 与模型输出在 1e-6 内闭合（清单判据）。"""
    # --top 0 = 全量贡献：核对等式必须用全量，默认只显示前 10 项，Σ 自然差一截
    code = _load_explain().main(["--sample-id", "sample-1", "--json", "--top", "0"])

    payload = json.loads(capsys.readouterr().out)
    explanation = payload["explanation"]
    total = explanation["base"] + sum(item["contribution"] for item in explanation["contributions"])

    assert code == 0
    assert len(explanation["contributions"]) == explanation["contributions_total"]
    assert payload["prediction"]["occupation_id"]
    assert abs(total - explanation["logit"]) < 1e-6
    assert explanation["residual"] < 1e-6
    assert explanation["passed"] is True
    # 贡献按绝对值降序：解释要能直接从第一条读起
    magnitudes = [abs(item["contribution"]) for item in explanation["contributions"]]
    assert magnitudes == sorted(magnitudes, reverse=True)


def test_explain_cli_rejects_unknown_sample(capsys):
    """样本不存在：退出码 2，并把文件里有哪些 sample_id 列出来。"""
    code = _load_explain().main(["--sample-id", "不存在的样本"])

    err = capsys.readouterr().err
    assert code == 2
    assert "找不到样本" in err
    assert "sample-1" in err  # 给出现有样本，省得人再去翻 CSV


def test_explain_cli_reports_missing_bundle(tmp_path, capsys):
    """模型包缺失/损坏：退出码 3，与"输入错误"区分开。"""
    code = _load_explain().main(["--sample-id", "sample-1", "--bundle", str(tmp_path)])

    err = capsys.readouterr().err
    assert code == 3
    assert "模型包不可用" in err
