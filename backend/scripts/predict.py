#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""predict.py — 模型包推理入口（M7）：加载核对 → 输入校验 → 预测/决策/解释。

用法（仓库根目录）：
    python backend/scripts/predict.py --input backend/models/samples.csv
    python backend/scripts/predict.py --input backend/models/samples.csv --explain

退出码：
    0 成功；2 输入校验失败；3 模型包缺失/损坏/环境不兼容。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from packages.training import distill  # noqa: E402
from packages.training import explain as explain_mod  # noqa: E402
from packages.training.bundle import BundleError, load_bundle  # noqa: E402


class InputError(ValueError):
    """输入文件不满足模型包的特征清单或值域。"""


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="CareerOS 模型包推理入口")
    parser.add_argument("--input", required=True, help="输入 CSV（列见 bundle_meta.feature_list，可选 sample_id）")
    parser.add_argument("--bundle", default=str(BACKEND / "models"), help="模型包目录，默认 backend/models")
    parser.add_argument("--explain", action="store_true", help="输出逐样本 SHAP 贡献（对数几率）")
    parser.add_argument("--output", default=None, help="输出 JSON 路径；缺省打印到标准输出")
    return parser.parse_args(argv)


def _format_columns(columns: list[str], limit: int = 5) -> str:
    shown = ", ".join(columns[:limit])
    return shown + (f"（共 {len(columns)} 列）" if len(columns) > limit else "")


def read_samples(path: Path, feature_list: list[str]) -> tuple[list[str], np.ndarray]:
    """读取并校验输入。缺列、未知列、非整数、越界都给出可定位的报错。"""
    try:
        frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    except FileNotFoundError:
        raise InputError(f"输入文件不存在：{path}") from None
    except pd.errors.ParserError as exc:
        raise InputError(f"输入 CSV 无法解析：{exc}") from None

    columns = list(frame.columns)
    missing = [column for column in feature_list if column not in columns]
    allowed = set(feature_list) | {"sample_id"}
    unknown = [column for column in columns if column not in allowed]
    problems = []
    if missing:
        problems.append(
            f"缺少 {len(missing)} 个特征列（列名须与 bundle_meta.feature_list 一致）：{_format_columns(missing)}"
        )
    if unknown:
        problems.append(f"包含未知列（只允许 sample_id 与特征列）：{_format_columns(unknown)}")
    if problems:
        raise InputError("\n".join(problems))
    if len(frame) == 0:
        raise InputError("输入没有任何样本行。")

    values = np.zeros((len(frame), len(feature_list)), dtype=np.float64)
    value_errors: list[str] = []
    positions = {column: j for j, column in enumerate(columns)}
    for i in range(len(frame)):
        for j, column in enumerate(feature_list):
            raw = str(frame.iat[i, positions[column]]).strip()
            if raw == "":
                value_errors.append(f"第 {i + 1} 行 {column} 为空（0-4 的整数必填）")
                continue
            try:
                level = int(raw)
            except ValueError:
                value_errors.append(f"第 {i + 1} 行 {column}={raw!r} 不是整数")
                continue
            if not 0 <= level <= 4:
                value_errors.append(f"第 {i + 1} 行 {column}={raw} 超出范围 [0, 4]")
                continue
            values[i, j] = level
    if value_errors:
        shown = "\n".join(value_errors[:10])
        if len(value_errors) > 10:
            shown += f"\n… 另有 {len(value_errors) - 10} 条"
        raise InputError("输入值校验失败：\n" + shown)

    if "sample_id" in positions:
        sample_ids = [str(value).strip() or f"row-{i + 1}" for i, value in enumerate(frame["sample_id"])]
    else:
        sample_ids = [f"row-{i + 1}" for i in range(len(frame))]
    return sample_ids, values


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        model, meta = load_bundle(Path(args.bundle))
    except BundleError as exc:
        print(f"模型包错误：{exc}", file=sys.stderr)
        return 3

    feature_list = list(meta["feature_list"])
    try:
        sample_ids, values = read_samples(Path(args.input), feature_list)
    except InputError as exc:
        print(f"输入错误：{exc}", file=sys.stderr)
        return 2

    proba = model.predict_proba(values)
    class_ids = tuple(str(label) for label in model.classes_)
    class_position = {label: j for j, label in enumerate(class_ids)}
    rankings = distill.rank_rows(proba, class_ids)
    k = int(meta["decision_rule"]["k"])
    occupation_names = meta.get("occupation_names", {})
    skill_names = meta.get("skill_names", {})
    skill_names_zh = meta.get("skill_names_zh", {})

    comps = None
    if args.explain:
        comps = explain_mod.explain_samples_with_mean(model, meta["background_mean_scaled"], values)

    predictions = []
    explanations = []
    for i, sample_id in enumerate(sample_ids):
        predictions.append(
            {
                "sample_id": sample_id,
                "predictions": [
                    {
                        "occupation_id": occupation_id,
                        "occupation_name": occupation_names.get(occupation_id, occupation_id),
                        "probability": round(float(proba[i, class_position[occupation_id]]), 4),
                    }
                    for occupation_id in rankings[i][:k]
                ],
            }
        )
        if comps is not None:
            row = comps["phi"][i]
            order = np.argsort(-np.abs(row))
            explanations.append(
                {
                    "sample_id": sample_id,
                    "predicted": str(comps["predicted"][i]),
                    "base_value": round(float(comps["base"][i]), 4),
                    "logit": round(float(comps["logit"][i]), 4),
                    "unit": "logit（预测类的对数几率）",
                    # X4：全部特征的贡献，不只 top-N；排序在后端完成（按 |贡献| 降序），
                    # 前端只按给定顺序展示，不自行重排或截断。
                    "contributions": [
                        {
                            "skill_id": feature_list[j],
                            "skill_name": skill_names.get(feature_list[j], feature_list[j]),
                            "skill_name_zh": skill_names_zh.get(feature_list[j], ""),
                            "contribution_logit": round(float(row[j]), 4),
                        }
                        for j in order
                    ],
                    "contributions_note": "全部特征按 |贡献| 降序；base_value + Σ贡献 = logit（对数几率）",
                }
            )

    payload = {
        "model_version": meta["model_version"],
        "decision_rule": {"type": meta["decision_rule"]["type"], "k": k},
        "sample_count": len(sample_ids),
        "predictions": predictions,
    }
    if comps is not None:
        payload["explanations"] = explanations
        payload["additivity_max_residual"] = round(float(comps["max_residual"]), 12)

    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
        print(f"已写入 {args.output}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
