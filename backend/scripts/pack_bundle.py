#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @File       : pack_bundle.py
# @Path       : backend/scripts/pack_bundle.py
# @Project    : CareerOS
# @Author     : 2428324206代旭
# @Date       : 2026-12-01 19:10:00
# @Version    : v1.0.0
"""生成模型包（M7）：把"当前这套权重 + 这份数据 + 这套决策规则"固化成一个目录。

产出 `backend/models/bundle/`：
    meta.json   版本 / 特征清单 / 决策规则 / 贡献单位 / 数据指纹 / 训练指纹
    model.pkl   仅 linear 后端有（M5 的 train.py 落地后才会出现）

用法（仓库根目录）：
    python backend/scripts/pack_bundle.py                      # matcher 后端（当前可用）
    python backend/scripts/pack_bundle.py --out /tmp/b         # 指定输出目录
    python backend/scripts/pack_bundle.py --backend linear --model backend/models/model.pkl
        ↑ M5 交付 model.pkl 之后才可用，当前会明确报"模型未就绪"

为什么 meta.json 里的数据指纹要算三表 sha256：
    权重是从三表算出来的，数据一换分数就变。不记指纹的话，"这个包是哪份数据训的"
    只能靠人回忆；记了之后加载时能直接拒绝——用旧包解释新数据，比不给解释更糟。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成 CareerOS 模型包")
    parser.add_argument(
        "--out",
        default=None,
        help="输出目录，默认 backend/models/bundle",
    )
    parser.add_argument(
        "--backend",
        default="matcher",
        choices=["matcher", "linear"],
        help="推理后端：matcher（规则，当前可用）/ linear（M5 模型）",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="linear 后端要拷进包的 model.pkl 路径",
    )
    args = parser.parse_args(argv)

    # 脚本直跑时 backend/ 不在 sys.path 上，补一段再导入包
    backend_dir = Path(__file__).resolve().parents[1]
    if str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))

    from packages.service.knowledge import load_occupation_requirements
    from packages.training.bundle import DEFAULT_BUNDLE_DIR, build_bundle

    requirements = load_occupation_requirements()
    dest = Path(args.out) if args.out else DEFAULT_BUNDLE_DIR

    try:
        meta = build_bundle(
            dest,
            backend=args.backend,
            occupation_requirements=requirements,
            model_path=args.model,
        )
    except ValueError as exc:
        print(f"打包失败：{exc}", file=sys.stderr)
        return 2

    print(f"模型包已生成：{dest}")
    print(f"  格式版本   {meta.bundle_version}")
    print(f"  推理后端   {meta.backend}（{meta.model_version}）")
    print(f"  贡献单位   {meta.contribution_unit}")
    print(f"  特征清单   {len(meta.feature_names)} 条技能（例如 {meta.feature_names[0]}）")
    print(f"  决策规则   {meta.decision_rule.get('mode')} / top_k={meta.decision_rule.get('top_k')}")
    print(f"  数据指纹   {meta.data_fingerprint.get('dataset_version')}")
    print(f"  训练指纹   {meta.training_fingerprint.get('label_source')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
