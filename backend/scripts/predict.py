#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @File       : predict.py
# @Path       : backend/scripts/predict.py
# @Project    : CareerOS
# @Author     : 2428324206代旭
# @Date       : 2026-12-01 19:20:00
# @Version    : v1.0.0
"""批量推理 CLI（M7 缺口②：CLI 推理入口，输出预测 + 决策 + 解释）。

用法（仓库根目录）：
    python backend/scripts/predict.py --input backend/data/samples.csv
    python backend/scripts/predict.py --input backend/data/samples.csv --json
    python backend/scripts/predict.py --input x.csv --bundle /tmp/bundle --top-k 3

退出码：0 正常；2 输入不合规（缺列/类型/越界/未知技能，**报错会指明列名与行号**）；
        3 模型包校验失败（版本/特征清单/数据指纹对不上）。

为什么"输入校验"单独算一条验收（缺口③）：
    pandas 读 CSV 缺列只会 KeyError，栈里是 pandas 内部帧，看不到"少的是 self_level"；
    越界等级会被静默截断成合法值，跑出来的分数看着很正常。这两类错误如果不在进模型前
    拦住，错误会一路走到答辩屏幕上，而没有任何人会当场发现。
    所以本入口的校验顺序是：列 → 行（空值/类型/越界/未知技能）→ 才进模型。

为什么同时打印"决策"和"解释"：
    只有分数的话，评审没法判断"这个职业为什么排第一"；
    只有解释没有决策规则的话，同一份解释可以被解释成任何结论。
    两者一起给，才叫"可复核的推理入口"。
"""

from __future__ import annotations

import argparse
import json
import sys
import unicodedata
from pathlib import Path


def _display_width(text: str) -> int:
    """按终端显示宽度算长度（中日韩全角占 2 列），避免表头和数据行错位。"""
    return sum(2 if unicodedata.east_asian_width(char) in "WF" else 1 for char in text)


def _print_profile(result: dict, top_n: int = 5) -> None:
    user_id = result.get("user_id")
    prediction = result.get("prediction")
    print(f"=== {user_id} ===")
    if not prediction:
        print("预测  无（没有任何职业可排）")
        print()
        return

    print(
        f"预测  {prediction['occupation_id']}  {prediction['occupation_name']}"
        f"（score {prediction['score']:.4f}，第 {prediction['rank']} 位）"
    )

    decision = result["decision"]
    threshold = decision.get("threshold")
    print(
        f"决策  {decision.get('mode')}，top_k={decision.get('top_k')}，"
        f"阈值={'未设' if threshold is None else threshold}"
        f"（候选 {decision.get('candidates')} 个）"
    )

    explanation = result["explanation"]
    print(
        f"解释  单位={explanation['unit']}，基准值={explanation['base']:.4f}，"
        f"闭合误差={explanation['closure_error']:.2e}"
    )
    for item in explanation["contributions"][:top_n]:
        print(
            f"      {item['contribution']:+.4f}  {item['skill_name']}"
            f"（{item['level']}/{item['required_level']} 级，权重 {item['weight']:.2f}）"
        )
    hidden = len(explanation["contributions"]) - top_n
    if hidden > 0:
        print(f"      …… 另有 {hidden} 项非零贡献未显示")
    print()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CareerOS 模型包批量推理")
    parser.add_argument("--input", required=True, help="samples.csv 路径（长表：user_id,skill_id,self_level）")
    parser.add_argument("--bundle", default=None, help="模型包目录，默认 backend/models/bundle")
    parser.add_argument("--top-k", type=int, default=None, help="决策用的 top_k，默认取包内决策规则")
    parser.add_argument("--json", action="store_true", help="输出 JSON（机器可读）")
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

    try:
        bundle = ensure_bundle(bundle_dir, occupation_requirements=requirements)
    except BundleLoadError as exc:
        print(f"模型包校验失败：{exc}", file=sys.stderr)
        return 3

    try:
        results = [bundle.predict(profile, top_k=args.top_k) for profile in profiles]
    except BundleInputError as exc:
        # 技能不在包的特征清单里，同属"输入不合规"，走同一个出口
        print(f"输入不合规：{exc}", file=sys.stderr)
        return 2

    if args.json:
        print(
            json.dumps(
                {
                    "bundle": {
                        "path": str(bundle.path),
                        "backend": bundle.meta.backend,
                        "model_version": bundle.meta.model_version,
                        "contribution_unit": bundle.meta.contribution_unit,
                        "dataset_version": bundle.meta.data_fingerprint.get("dataset_version"),
                    },
                    "results": results,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    print(f"模型包：{bundle.path}（backend={bundle.meta.backend}，{bundle.meta.model_version}）")
    print(f"输入：{args.input}（{len(results)} 条画像）\n")
    for result in results:
        _print_profile(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
