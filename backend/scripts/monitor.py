#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""漂移监控：对预测记录计算 PSI（ADR-013 最小实现 / 收尾清单 M2 第 4 条）。

为什么做：
    ADR-010 原本把 PSI 漂移监控列为第一阶段不做，理由是缺历史数据与稳定基准。
    PR#22 之后预测记录已按请求落盘到 backend/predictions.jsonl，画像三项字段可以
    事后统计，数据前提成立；ADR-013 据此部分反转：落地最小监控，完整成长记录系统
    仍在第二阶段。

监控什么（三项，与 ADR-013 一致）：
    self_level      用户自评等级分布（1 / 2 / 3 三档）
    evidence_level  证据等级分布（2026-11-27 冻结的 7 值枚举）
    skill_count     画像技能数分布（分箱 0 / 1-3 / 4-6 / 7-9 / 10+）

怎么算：
    PSI = Σ (当前占比 - 基线占比) × ln(当前占比 / 基线占比)
    判定：< 0.1 稳定；0.1 ~ 0.25 轻微漂移；≥ 0.25 显著漂移。
    某档在一侧为 0 时用 1e-6 兜底，避免 ln(0) 发散——业界通行做法。

基线从哪来（ADR-013 第 2 条 + 扩展项 X12）：
    两档可选，用 --baseline 或 configs/monitor.json 的 baseline 键指定：
    - records（默认）：按时间切分，前 50% 作基线、后 50% 作当前，--baseline-ratio 可调。
      记录不足 2 条直接报错，不产出"看起来正常"的假结论。
    - training：读 models/baseline_profile_dist.json（由 build_profile_baseline.py 从
      训练画像生成），并重算 data/processed 三表 sha256 与文件内记录的 manifest 指纹
      核对；不一致即拒绝。参考分布来自训练数据、经 manifest 定位。

判定阈值（X12：进配置）：
    configs/monitor.json 存在时读取 psi_stable / psi_warn，缺省回退本文件常量
    0.1 / 0.25（业界通行）。

用法：
    python backend/scripts/monitor.py
    python backend/scripts/monitor.py --baseline training
    python backend/scripts/monitor.py --records backend/predictions.jsonl --json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

# backend/scripts/monitor.py -> parents[1] 是 backend，预测记录落在 backend 根
BACKEND = Path(__file__).resolve().parents[1]
DEFAULT_RECORDS = BACKEND / "predictions.jsonl"
DEFAULT_CONFIG = BACKEND / "configs" / "monitor.json"
DEFAULT_TRAINING_BASELINE = BACKEND / "models" / "baseline_profile_dist.json"
DEFAULT_DATA_DIR = BACKEND / "data"

# PSI 判定阈值缺省值（业界通行：0.1 / 0.25）；configs/monitor.json 可覆盖
PSI_STABLE = 0.1
PSI_WARN = 0.25

# 平滑项：某档在一侧为 0 时 ln 会发散
EPSILON = 1e-6

DIMENSIONS = ("self_level", "evidence_level", "skill_count")

DIMENSION_LABELS = {
    "self_level": "自评等级",
    "evidence_level": "证据等级",
    "skill_count": "技能数分箱",
}


def _skill_count_bin(count: int) -> str:
    """技能数分箱：0 / 1-3 / 4-6 / 7-9 / 10+。"""
    if count <= 0:
        return "0"
    if count <= 3:
        return "1-3"
    if count <= 6:
        return "4-6"
    if count <= 9:
        return "7-9"
    return "10+"


def load_records(path: Path) -> list[dict]:
    """逐行读 JSONL；空行跳过，坏行计数后跳过（记录是旁路产物，不该拖垮监控）。"""
    records: list[dict] = []
    broken = 0
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                broken += 1
    if broken:
        print(f"[monitor] 跳过 {broken} 行无法解析的记录")
    return records


def _collect(records: list[dict]) -> dict[str, Counter]:
    """把一批记录折成三个维度的计数。"""
    buckets: dict[str, Counter] = {name: Counter() for name in DIMENSIONS}
    for record in records:
        profile = record.get("profile") or {}
        for level in (profile.get("skills") or {}).values():
            buckets["self_level"][str(level)] += 1
        for evidence in (profile.get("evidence_levels") or {}).values():
            buckets["evidence_level"][str(evidence)] += 1
        count = profile.get("skill_count")
        if isinstance(count, int):
            buckets["skill_count"][_skill_count_bin(count)] += 1
    return buckets


def _to_ratio(counter: Counter) -> dict[str, float]:
    total = sum(counter.values())
    if total == 0:
        return {}
    return {key: value / total for key, value in counter.items()}


def psi(expected: dict[str, float], actual: dict[str, float]) -> float:
    """Population Stability Index。任一侧面为空时返回 0（无数据不构成漂移证据）。"""
    if not expected or not actual:
        return 0.0
    keys = set(expected) | set(actual)
    value = 0.0
    for key in keys:
        e = max(expected.get(key, 0.0), EPSILON)
        a = max(actual.get(key, 0.0), EPSILON)
        value += (a - e) * math.log(a / e)
    return value


def classify(value: float, stable: float | None = None, warn: float | None = None) -> str:
    """把 PSI 数值翻译成三档判定；阈值缺省用模块常量（可被 configs/monitor.json 覆盖）。"""
    stable = PSI_STABLE if stable is None else stable
    warn = PSI_WARN if warn is None else warn
    if value < stable:
        return "稳定"
    if value < warn:
        return "轻微漂移"
    return "显著漂移"


def load_thresholds(config_path: Path | None = None) -> tuple[float, float, str]:
    """读 configs/monitor.json → (psi_stable, psi_warn, baseline 模式)。

    文件不存在时全部回退缺省（阈值 0.1/0.25、基线 records），保证无配置也能跑。
    """
    stable, warn, baseline = PSI_STABLE, PSI_WARN, "records"
    if config_path is not None and Path(config_path).is_file():
        config = json.loads(Path(config_path).read_text(encoding="utf-8"))
        stable = float(config.get("psi_stable", stable))
        warn = float(config.get("psi_warn", warn))
        baseline = str(config.get("baseline", baseline))
    if baseline not in ("records", "training"):
        raise ValueError(f"configs/monitor.json 的 baseline 只能是 records / training，实际 {baseline!r}")
    if not stable < warn:
        raise ValueError(f"configs/monitor.json 阈值需满足 psi_stable < psi_warn，实际 {stable} / {warn}")
    return stable, warn, baseline


def verify_training_baseline(baseline: dict, data_dir: Path) -> str | None:
    """重算三表 sha256，与训练基线文件记录的指纹核对。返回错误消息或 None（通过）。"""
    recorded = (baseline.get("data_fingerprint") or {}).get("sha256") or {}
    processed = Path(data_dir) / "processed"
    files = ("occupations.csv", "skills.csv", "occupation_skills.csv")
    for name in files:
        path = processed / name
        if not path.is_file():
            return f"找不到 {path}，无法核对基线指纹"
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if recorded.get(name) != actual:
            return (
                f"{name} 的 sha256 与训练基线记录不一致（基线 manifest "
                f"{(baseline.get('data_fingerprint') or {}).get('manifest_version')}）；"
                "数据已更新，请重跑 backend/scripts/build_profile_baseline.py"
            )
    return None


def evaluate(
    records: list[dict],
    baseline_ratio: float = 0.5,
    stable: float | None = None,
    warn: float | None = None,
) -> dict:
    """按时间切分基线与当前，返回三个维度的 PSI 与判定。"""
    if len(records) < 2:
        raise ValueError(f"记录数不足：至少需要 2 条才能切分基线与当前，实际 {len(records)} 条")
    cut = int(len(records) * baseline_ratio)
    cut = max(1, min(cut, len(records) - 1))
    baseline = _collect(records[:cut])
    current = _collect(records[cut:])

    dimensions = {}
    for name in DIMENSIONS:
        expected = _to_ratio(baseline[name])
        actual = _to_ratio(current[name])
        value = psi(expected, actual)
        dimensions[name] = {
            "psi": round(value, 4),
            "level": classify(value, stable, warn),
            "baseline": expected,
            "current": actual,
        }
    return {
        "baseline_size": cut,
        "current_size": len(records) - cut,
        "dimensions": dimensions,
    }


def evaluate_with_baseline(
    records: list[dict],
    baseline_dimensions: dict[str, dict[str, float]],
    stable: float | None = None,
    warn: float | None = None,
    profile_count: int | None = None,
    manifest_version: str | None = None,
) -> dict:
    """用外部参考分布（训练基线）评估当前记录；结构与 evaluate 对齐，额外标注来源。"""
    current = _collect(records)
    dimensions = {}
    for name in DIMENSIONS:
        expected = baseline_dimensions.get(name) or {}
        actual = _to_ratio(current[name])
        value = psi(expected, actual)
        dimensions[name] = {
            "psi": round(value, 4),
            "level": classify(value, stable, warn),
            "baseline": expected,
            "current": actual,
        }
    return {
        "baseline_source": "training",
        "baseline_profile_count": profile_count,
        "baseline_manifest_version": manifest_version,
        "baseline_size": profile_count or 0,
        "current_size": len(records),
        "dimensions": dimensions,
    }


def format_report(result: dict, stable: float | None = None, warn: float | None = None) -> str:
    """把 evaluate / evaluate_with_baseline 的结果排成可读报告。"""
    stable = PSI_STABLE if stable is None else stable
    warn = PSI_WARN if warn is None else warn
    if result.get("baseline_source") == "training":
        header = (
            f"基线来源：训练画像 {result.get('baseline_profile_count')} 条"
            f"（manifest {result.get('baseline_manifest_version')}，指纹已核对）"
            f" / 当前 {result['current_size']} 条"
        )
    else:
        header = f"基线 {result['baseline_size']} 条 / 当前 {result['current_size']} 条"
    lines = [
        "漂移监控报告（PSI）",
        header,
        "",
    ]
    for name in DIMENSIONS:
        item = result["dimensions"][name]
        note = ""
        if not item["baseline"] or not item["current"]:
            note = "  ← 缺数据（该维度未记录或为空）"
        # 不用 f-string 定宽对齐：中文标签按字符数填充会歪，冒号分隔更稳
        lines.append(f"  {DIMENSION_LABELS[name]}：PSI {item['psi']:.4f}，{item['level']}{note}")
    lines.append("")
    lines.append(f"阈值：< {stable} 稳定 / {stable}~{warn} 轻微漂移 / ≥ {warn} 显著漂移")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="对预测记录计算 PSI 漂移指标（ADR-013 最小实现 / X12）")
    parser.add_argument("--records", default=str(DEFAULT_RECORDS), help="预测记录 JSONL 路径")
    parser.add_argument("--baseline-ratio", type=float, default=0.5, help="基线占比，默认前 50%%（records 模式）")
    parser.add_argument(
        "--baseline",
        choices=("records", "training"),
        default=None,
        help="基线来源：records=预测记录时间切分（缺省）；training=训练画像参考分布（需先跑 build_profile_baseline.py）",
    )
    parser.add_argument(
        "--config", default=str(DEFAULT_CONFIG), help="阈值/基线配置文件，缺省 backend/configs/monitor.json"
    )
    parser.add_argument(
        "--baseline-file",
        default=str(DEFAULT_TRAINING_BASELINE),
        help="训练基线 JSON 路径，缺省 backend/models/baseline_profile_dist.json",
    )
    parser.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR), help="数据根目录（用于核对训练基线指纹）")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出，供脚本消费")
    parser.add_argument(
        "--fail-on-drift",
        action="store_true",
        help="任一维度达到显著漂移时退出码 2（定时任务告警用；默认只报告不失败）",
    )
    parser.add_argument(
        "--fail-on-warn",
        action="store_true",
        help="任一维度非稳定（轻微漂移及以上）时退出码 2（更敏感，适合试点期）",
    )
    args = parser.parse_args(argv)

    try:
        stable, warn, config_baseline = load_thresholds(Path(args.config))
    except (ValueError, json.JSONDecodeError) as exc:
        print(f"[monitor] 配置文件无效：{exc}")
        return 1
    baseline_mode = args.baseline or config_baseline

    path = Path(args.records)
    if not path.exists():
        print(f"[monitor] 未找到预测记录：{path}")
        print("[monitor] 先跑几次 /api/v1/recommendations，或执行 backend/scripts/drill.py 生成演练数据")
        return 1

    records = load_records(path)
    try:
        if baseline_mode == "training":
            baseline_path = Path(args.baseline_file)
            if not baseline_path.is_file():
                print(f"[monitor] 未找到训练基线文件：{baseline_path}")
                print("[monitor] 先执行 backend/scripts/build_profile_baseline.py 生成")
                return 1
            baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
            problem = verify_training_baseline(baseline, Path(args.data_dir))
            if problem:
                print(f"[monitor] 训练基线不可用：{problem}")
                return 1
            result = evaluate_with_baseline(
                records,
                baseline.get("dimensions") or {},
                stable,
                warn,
                profile_count=baseline.get("profile_count"),
                manifest_version=(baseline.get("data_fingerprint") or {}).get("manifest_version"),
            )
        else:
            result = evaluate(records, args.baseline_ratio, stable, warn)
    except ValueError as exc:
        print(f"[monitor] {exc}")
        return 1

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(format_report(result, stable, warn))
    levels = [item["level"] for item in result.get("dimensions", {}).values()]
    if args.fail_on_warn and any(level != "稳定" for level in levels):
        return 2
    if args.fail_on_drift and any(level == "显著漂移" for level in levels):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
