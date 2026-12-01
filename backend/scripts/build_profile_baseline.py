#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""build_profile_baseline.py — 从训练画像生成漂移监控参考分布（扩展项 X12）。

为什么：
    monitor.py 默认基线是预测记录的时间切分（ADR-013 最小实现，诚实但只是代理）；
    评分任务书 X12 要求"参考分布来自训练数据（经 manifest 定位）"。本脚本按与
    train_distill 完全相同的生成器参数（种子 / 每职业条数，默认 42 / 150）重放
    训练画像，用 monitor 同源的 _collect 口径折成三个维度分布，写入
    backend/models/baseline_profile_dist.json。文件内记录 manifest 版本与三表
    sha256；monitor --baseline training 读取时重算当前指纹核对，不一致即拒绝，
    不产出"看起来正常"的假结论。

不做的事：
    不训练模型、不读预测记录。生成过程固定种子，删除产物重跑内容逐字节一致。

用法（仓库根目录）：
    python backend/scripts/build_profile_baseline.py
    python backend/scripts/build_profile_baseline.py --out backend/models/baseline_profile_dist.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
SCRIPTS = Path(__file__).resolve().parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import monitor  # noqa: E402  scripts/ 同目录，与 monitor 共享 _collect/_to_ratio 口径
from packages.training import distill  # noqa: E402

DEFAULT_SEED = distill.DEFAULT_SEED
DEFAULT_PER_OCCUPATION = 150
DEFAULT_OUT = BACKEND / "models" / "baseline_profile_dist.json"


def to_monitor_records(profiles: list[dict]) -> list[dict]:
    """把 generate_profiles 的画像折成 monitor._collect 认识的最小记录形。

    monitor 读线上记录时用 profile.skills / profile.evidence_levels 两个字典与
    profile.skill_count；这里逐字段对齐，保证两侧统计口径同源。
    """
    records = []
    for profile in profiles:
        skills = {item["skill_id"]: item["self_level"] for item in profile["skills"]}
        evidences = {item["skill_id"]: item["evidence_level"] for item in profile["skills"]}
        records.append(
            {
                "profile": {
                    "skills": skills,
                    "evidence_levels": evidences,
                    "skill_count": len(skills),
                }
            }
        )
    return records


def build_baseline(
    data_dir: Path,
    seed: int = DEFAULT_SEED,
    per_occupation: int = DEFAULT_PER_OCCUPATION,
    verify: bool = True,
) -> dict:
    """重放训练画像 → 三维度占比；verify=True 时要求三表与 manifest 声明一致。"""
    fingerprint = distill.data_fingerprint(data_dir)
    if verify and not fingerprint["matches_manifest"]:
        raise ValueError(
            f"三表 sha256 与 manifest 不一致（manifest {fingerprint['manifest_version']}），"
            "拒绝在不匹配的数据上生成基线；先复跑数据校验脚本"
        )
    assets = distill.load_assets(data_dir)
    index = distill.build_scoring_index(assets)
    profiles = distill.generate_profiles(assets, index, per_occupation, seed)
    buckets = monitor._collect(to_monitor_records(profiles))
    return {
        "generated_by": "backend/scripts/build_profile_baseline.py",
        "source": "training synthetic profiles (packages.training.distill.generate_profiles)",
        "seed": seed,
        "per_occupation": per_occupation,
        "profile_count": len(profiles),
        "data_fingerprint": {
            "manifest_version": fingerprint["manifest_version"],
            "sha256": fingerprint["sha256_computed"],
        },
        "dimensions": {name: monitor._to_ratio(buckets[name]) for name in monitor.DIMENSIONS},
    }


def parse_args(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(description="从训练画像生成漂移监控参考分布（X12）")
    parser.add_argument(
        "--data-root",
        default=str(BACKEND / "data"),
        help="数据根目录（含 processed/ 三表与 manifest.json），默认 backend/data",
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="随机种子，默认 42（与训练一致）")
    parser.add_argument(
        "--per-occupation",
        type=int,
        default=DEFAULT_PER_OCCUPATION,
        help="每个职业生成的合成画像数，默认 150（与训练一致）",
    )
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="输出 JSON 路径")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        baseline = build_baseline(Path(args.data_root), args.seed, args.per_occupation)
    except ValueError as exc:
        print(f"[baseline] {exc}")
        return 1
    payload = json.dumps(baseline, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    # 显式 newline="\n"：Windows text 模式会把 \n 翻成 CRLF，跨平台重跑将逐字节不一致
    with out.open("w", encoding="utf-8", newline="\n") as file:
        file.write(payload)
    print(f"[baseline] 已写入 {out}")
    print(
        f"[baseline] 画像 {baseline['profile_count']} 条，manifest {baseline['data_fingerprint']['manifest_version']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
