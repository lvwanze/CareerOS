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

基线从哪来（ADR-013 第 2 条）：
    默认按时间切分：前 50% 作基线、后 50% 作当前，可用 --baseline-ratio 调整。
    记录不足 2 条直接报错，不产出"看起来正常"的假结论。

用法：
    python backend/scripts/monitor.py
    python backend/scripts/monitor.py --records backend/predictions.jsonl --json
"""
from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from pathlib import Path

# backend/scripts/monitor.py -> parents[1] 是 backend，预测记录落在 backend 根
DEFAULT_RECORDS = Path(__file__).resolve().parents[1] / "predictions.jsonl"

# PSI 判定阈值（业界通行：0.1 / 0.25）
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


def classify(value: float) -> str:
    """把 PSI 数值翻译成三档判定。"""
    if value < PSI_STABLE:
        return "稳定"
    if value < PSI_WARN:
        return "轻微漂移"
    return "显著漂移"


def evaluate(records: list[dict], baseline_ratio: float = 0.5) -> dict:
    """按时间切分基线与当前，返回三个维度的 PSI 与判定。"""
    if len(records) < 2:
        raise ValueError(
            f"记录数不足：至少需要 2 条才能切分基线与当前，实际 {len(records)} 条"
        )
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
            "level": classify(value),
            "baseline": expected,
            "current": actual,
        }
    return {
        "baseline_size": cut,
        "current_size": len(records) - cut,
        "dimensions": dimensions,
    }


def format_report(result: dict) -> str:
    """把 evaluate 的结果排成可读报告。"""
    lines = [
        "漂移监控报告（PSI）",
        f"基线 {result['baseline_size']} 条 / 当前 {result['current_size']} 条",
        "",
    ]
    for name in DIMENSIONS:
        item = result["dimensions"][name]
        note = ""
        if not item["baseline"] or not item["current"]:
            note = "  ← 缺数据（该维度未记录或为空）"
        # 不用 f-string 定宽对齐：中文标签按字符数填充会歪，冒号分隔更稳
        lines.append(
            f"  {DIMENSION_LABELS[name]}：PSI {item['psi']:.4f}，{item['level']}{note}"
        )
    lines.append("")
    lines.append("阈值：< 0.1 稳定 / 0.1~0.25 轻微漂移 / ≥ 0.25 显著漂移")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="对预测记录计算 PSI 漂移指标（ADR-013 最小实现）"
    )
    parser.add_argument(
        "--records", default=str(DEFAULT_RECORDS), help="预测记录 JSONL 路径"
    )
    parser.add_argument(
        "--baseline-ratio", type=float, default=0.5, help="基线占比，默认前 50%%"
    )
    parser.add_argument("--json", action="store_true", help="以 JSON 输出，供脚本消费")
    args = parser.parse_args(argv)

    path = Path(args.records)
    if not path.exists():
        print(f"[monitor] 未找到预测记录：{path}")
        print(
            "[monitor] 先跑几次 /api/v1/recommendations，"
            "或执行 backend/scripts/drill.py 生成演练数据"
        )
        return 1

    records = load_records(path)
    try:
        result = evaluate(records, args.baseline_ratio)
    except ValueError as exc:
        print(f"[monitor] {exc}")
        return 1

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(format_report(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
