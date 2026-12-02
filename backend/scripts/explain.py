#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @File       : explain.py
# @Path       : backend/scripts/explain.py
# @Project    : CareerOS
# @Author     : 2428324206代旭
# @Date       : 2026-12-01 20:20:00
# @Version    : v2.0.0
"""单条解释命令（M6 验收：`explain 单条命令`，等式误差 < 1e-6）。

    python backend/scripts/explain.py --sample-id sample-1
    python backend/scripts/explain.py --sample-id sample-1 --json
    python backend/scripts/explain.py --sample-id sample-1 --top 8 --bundle backend/models

退出码：0 等式闭合；1 不闭合；2 输入/样本有问题；3 模型包缺失或与当前环境不兼容。

它和 `predict.py --explain` 的分工
--------------------------------
`predict.py --explain` 是**批量**入口：一次算完整张 CSV，每行给一组贡献。
验收要的是一条命令解释**一条**画像——看的人只想读一个样本的基准值、逐项贡献和一行
等式结论，不想在一屏几十组数字里找。所以这里单独一个入口：一次只喂一行，
把 base 与 φ 原样打印，末尾给残差与是否闭合。

数学部分不是这里做的
------------------
φ（对数几率空间的精确线性 Shapley 值）由 `packages/training/explain.py` 算，
那是赵帝臣的模块（闭式解 + 与 `shap.LinearExplainer` 对照 atol=1e-8）。
本文件只负责三件事：**找到那一条样本、按可读顺序排贡献、做闭合断言**。
把 CLI 与数学分开的好处是：口径要改（换单位、换背景集）只动库，命令行的输出契约不动。

⚠️ 两个容差不是一回事，别混用
--------------------------
* 这里断言的是**对数几率**空间的恒等式：`base + Σφ == logit`，容差 1e-6（清单要求）。
* 前端展示用的自检是 `abs(Σcontribution − match_score) < 5e-4`——那是对
  `SkillGap.contribution`（单位是 match_score）说的，而 `match_score` 只保留 3 位小数，
  舍入上限就是 5e-4。拿 1e-6 去卡 3 位小数必然"看起来不闭合"，拿 5e-4 去卡对数几率
  又会放过真错误。两处口径在 docs/模型包与解释.md §5 写清了。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
SCRIPTS = Path(__file__).resolve().parent
for _path in (str(BACKEND), str(SCRIPTS)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

# 复用 predict.py 的输入读取与校验：同一份 CSV、同一套报错文案，
# 不允许"批量入口说缺列、单条入口说 KeyError"这种两套体验。
import predict as predict_cli  # noqa: E402
from packages.training import explain as explain_mod  # noqa: E402
from packages.training.bundle import BundleError, load_bundle  # noqa: E402

# 清单要求 < 1e-6；收紧到 1e-9 是为了"一出问题就红"，不靠浮点累加运气。
CLOSURE_TOLERANCE = 1e-9


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="CareerOS 单条预测解释（对数几率空间）")
    parser.add_argument("--sample-id", required=True, help="要解释的样本（samples.csv 的 sample_id 列）")
    parser.add_argument(
        "--input",
        default=str(BACKEND / "models" / "samples.csv"),
        help="输入 CSV，默认 backend/models/samples.csv",
    )
    parser.add_argument("--bundle", default=str(BACKEND / "models"), help="模型包目录，默认 backend/models")
    parser.add_argument(
        "--top",
        type=int,
        default=10,
        help="最多显示多少项贡献，默认 10；传 0 表示全部（核对等式时用）",
    )
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    return parser.parse_args(argv)


def _contributions(phi_row, feature_list: list[str], meta: dict, top_n: int | None) -> list[dict]:
    """把 φ 按绝对值降序排成可读列表；0 值项不列（稀释重点）。"""
    skill_names = meta.get("skill_names") or {}
    skill_names_zh = meta.get("skill_names_zh") or {}
    items = []
    for index, feature in enumerate(feature_list):
        value = float(phi_row[index])
        if abs(value) < 1e-12:
            continue
        items.append(
            {
                "feature": feature,
                "skill_name": skill_names.get(feature, feature),
                "skill_name_zh": skill_names_zh.get(feature, ""),
                "contribution": value,
            }
        )
    items.sort(key=lambda item: abs(item["contribution"]), reverse=True)
    return items if top_n is None else items[:top_n]


def main(argv=None) -> int:
    args = parse_args(argv)

    try:
        model, meta = load_bundle(Path(args.bundle))
    except BundleError as exc:
        print(f"模型包不可用：{exc}", file=sys.stderr)
        return 3

    try:
        sample_ids, values = predict_cli.read_samples(Path(args.input), meta["feature_list"])
    except predict_cli.InputError as exc:
        print(f"输入不合规：{exc}", file=sys.stderr)
        return 2

    if args.sample_id not in sample_ids:
        shown = "、".join(sample_ids[:10])
        print(f"找不到样本 {args.sample_id!r}，文件里有：{shown}", file=sys.stderr)
        return 2

    row = sample_ids.index(args.sample_id)
    explanation = explain_mod.explain_samples_with_mean(model, meta["background_mean_scaled"], values[row : row + 1])

    base = float(explanation["base"][0])
    logit = float(explanation["logit"][0])
    phi_row = explanation["phi"][0]
    total = base + float(phi_row.sum())
    residual = abs(total - logit)
    passed = residual <= CLOSURE_TOLERANCE

    occupation_id = str(explanation["predicted"][0])
    occupation_name = (meta.get("occupation_names") or {}).get(occupation_id, occupation_id)
    # --top 0 = 全量。核对等式的人需要看到全部项，否则 Σ 永远差一截
    top_n = None if args.top <= 0 else args.top
    contributions = _contributions(phi_row, meta["feature_list"], meta, top_n)

    if args.json:
        print(
            json.dumps(
                {
                    "sample_id": args.sample_id,
                    "model": {
                        "model_version": meta.get("model_version"),
                        "contribution_unit": meta.get("contribution_unit", "log_odds"),
                        "decision_k": (meta.get("decision_rule") or {}).get("k"),
                    },
                    "prediction": {"occupation_id": occupation_id, "occupation_name": occupation_name},
                    "explanation": {
                        "base": base,
                        "contributions": contributions,
                        "contribution_sum": float(phi_row.sum()),
                        "contributions_total": int((abs(phi_row) > 1e-12).sum()),
                        "logit": logit,
                        "residual": residual,
                        "tolerance": CLOSURE_TOLERANCE,
                        "passed": passed,
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if passed else 1

    print(f"样本 {args.sample_id} → {occupation_id}  {occupation_name}")
    print(f"模型 {meta.get('model_version')}（单位 {meta.get('contribution_unit', 'log_odds')}）")
    print()
    print(f"基准值 base = {base:+.6f}    ← 训练集背景均值处的对数几率")
    print("逐项贡献（正=抬高该职业，负=压低）：")
    for item in contributions:
        name_zh = f" / {item['skill_name_zh']}" if item["skill_name_zh"] else ""
        print(f"  {item['contribution']:+.6f}  {item['skill_name']}{name_zh}")
    if not contributions:
        print("  （该样本没有任何非零贡献）")
    print()
    print(f"base + Σ贡献 = {total:+.6f}")
    print(f"模型原始输出 = {logit:+.6f}")
    print(f"残差         = {residual:.3e}（容差 {CLOSURE_TOLERANCE:.0e}，清单要求 < 1e-6）")

    if passed:
        print("等式闭合 ✅")
        return 0

    print("等式不闭合 ❌ —— 解释与模型不是同一套权重，先对齐再出结论。", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
