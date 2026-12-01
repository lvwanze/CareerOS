#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @File       : explain.py
# @Path       : backend/scripts/explain.py
# @Project    : CareerOS
# @Author     : 2428324206代旭
# @Date       : 2026-12-01 19:35:00
# @Version    : v1.0.0
"""单条解释 CLI（M6 里归代旭的那半条："explain 单条命令，等式误差 <1e-6"）。

用法（仓库根目录）：
    python backend/scripts/explain.py --input backend/data/samples.csv --user-id U001
    python backend/scripts/explain.py --input samples.csv --user-id U001 --json

退出码：0 等式闭合；1 等式不闭合（差 > 1e-6）；2 输入或画像有问题。

这条命令为什么值得单独存在
------------------------
"解释"最容易变成一段读着通顺、却和模型输出对不上的话。所以这里的判据是硬等式：

    基准值 + Σ 各项贡献 == 模型输出（误差 < 1e-6）

不闭合就退出码 1。这比"看着合理"强得多——只要有一项贡献算错、或者解释用的权重
和打分用的不是同一批，等式立刻不成立，答辩现场跑一次就能自证。

贡献从哪来（与 M6 其它部分的分工）
--------------------------------
* 数学部分归赵帝臣：线性模型的 SHAP 值（`shap.LinearExplainer`，对数几率空间）。
* 本 CLI 归代旭：把画像喂进去、把 base 与逐项贡献排好、**做闭合断言**、打印可读输出。
* 当前 matcher 后端（M5 未落地）下，贡献用闭式加法分解：
      c_s = w_s · 达标度_s / Σw，基准值 0（空画像全项未达成）
  这与线性模型下的 φ_j = w_j(x_j - E[x_j]) 结构完全一致——都是"权重 × 与基准的差"，
  所以 M5 的模型一到位，只换贡献来源、不换这里的输出与断言。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# 等式容差。清单写 <1e-6；这里再收紧两个数量级，纯粹为了"一出问题就红"，
# 不依赖浮点累加的运气。
CLOSURE_TOLERANCE = 1e-8


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CareerOS 单条预测解释")
    parser.add_argument("--input", required=True, help="samples.csv 路径")
    parser.add_argument("--user-id", required=True, help="要解释哪一条画像")
    parser.add_argument("--bundle", default=None, help="模型包目录，默认 backend/models/bundle")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args(argv)

    backend_dir = Path(__file__).resolve().parents[1]
    if str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))

    from packages.service.knowledge import load_occupation_requirements
    from packages.training.bundle import (
        DEFAULT_BUNDLE_DIR,
        BundleInputError,
        BundleLoadError,
        ensure_bundle,
        read_samples,
    )

    bundle_dir = Path(args.bundle) if args.bundle else DEFAULT_BUNDLE_DIR
    requirements = load_occupation_requirements()

    try:
        profiles = read_samples(Path(args.input))
    except BundleInputError as exc:
        print(f"输入不合规：{exc}", file=sys.stderr)
        return 2

    profile = next((item for item in profiles if item["user_id"] == args.user_id), None)
    if profile is None:
        known = "、".join(item["user_id"] for item in profiles)
        print(f"找不到画像 {args.user_id!r}，文件里有：{known}", file=sys.stderr)
        return 2

    try:
        bundle = ensure_bundle(bundle_dir, occupation_requirements=requirements)
    except BundleLoadError as exc:
        print(f"模型包校验失败：{exc}", file=sys.stderr)
        return 3

    try:
        result = bundle.predict(profile)
    except BundleInputError as exc:
        print(f"输入不合规：{exc}", file=sys.stderr)
        return 2
    if result["prediction"] is None:
        print("这条画像没有任何职业可排，无法解释。", file=sys.stderr)
        return 2

    explanation = result["explanation"]
    total = explanation["base"] + sum(item["contribution"] for item in explanation["contributions"])
    gap = abs(total - explanation["top1_score"])

    if args.json:
        print(
            json.dumps(
                {
                    "user_id": args.user_id,
                    "bundle": {
                        "path": str(bundle.path),
                        "backend": bundle.meta.backend,
                        "contribution_unit": bundle.meta.contribution_unit,
                    },
                    "prediction": result["prediction"],
                    "explanation": explanation,
                    "closure": {
                        "base_plus_contributions": total,
                        "prediction_score": explanation["top1_score"],
                        "gap": gap,
                        "tolerance": CLOSURE_TOLERANCE,
                        "passed": gap <= CLOSURE_TOLERANCE,
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if gap <= CLOSURE_TOLERANCE else 1

    prediction = result["prediction"]
    print(f"画像 {args.user_id}：{len(profile['skills'])} 项技能自评")
    print(f"预测 {prediction['occupation_id']}  {prediction['occupation_name']}  score={prediction['score']:.4f}")
    print(f"贡献单位 {explanation['unit']}（{bundle.meta.backend} 后端）")
    print()
    print(f"基准值 base = {explanation['base']:.6f}")
    print("逐项贡献（按贡献降序）：")
    for item in explanation["contributions"]:
        print(
            f"  {item['contribution']:+.6f}  {item['skill_id']:<22} {item['skill_name']}"
            f"  自评 {item['level']} / 要求 {item['required_level']}"
        )
    print()
    print(f"base + Σ贡献 = {total:.6f}")
    print(f"模型输出      = {explanation['top1_score']:.6f}")
    print(f"差值          = {gap:.3e}（容差 {CLOSURE_TOLERANCE:.0e}）")

    if gap <= CLOSURE_TOLERANCE:
        print("等式闭合 ✅")
        return 0

    print("等式不闭合 ❌ —— 解释与模型输出不是同一批权重，先对齐再出结论。", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
