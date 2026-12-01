#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""漂移演练：用合成数据验证 monitor 的判定档位（ADR-013「一次人工演练」）。

为什么用合成数据：
    演练要证明的是「监控能识别漂移」，不是「线上真的漂了」。真实预测记录需要有人
    真的调接口，答辩环境样本不一定够；合成数据固定随机种子，结论可复现、可重跑。

三组场景（一正两反）：
    A 无漂移     当前与基线同分布             → 三项都应「稳定」（证明不误报）
    B 轻度漂移   自评等级整体上移一档         → 自评等级「轻微漂移」
    C 显著漂移   证据全变 none + 技能数拉满   → 证据与技能数「显著漂移」

输出：
    默认打印报告；--out 写 markdown，可直接回填 docs/第5章。

用法：
    python backend/scripts/drill.py
    python backend/scripts/drill.py --out docs/漂移监控演练报告.md
"""
from __future__ import annotations

import argparse
import random
import sys
from datetime import datetime
from pathlib import Path

# 直接运行时脚本目录在 sys.path，但被测试 importlib 加载时不保证，这里显式补
sys.path.insert(0, str(Path(__file__).resolve().parent))

from monitor import DIMENSION_LABELS, DIMENSIONS, evaluate  # noqa: E402

SEED = 20261201
SAMPLE_SIZE = 300

LEVEL_CHOICES = (1, 2, 3)
EVIDENCE_CHOICES = (
    "none",
    "self",
    "course",
    "project",
    "work",
    "certificate",
    "test",
)

# 基线画像：2 级为主、证据以自评/课程/项目为主，技能数 3~8
BASE_LEVEL_WEIGHTS = (0.40, 0.40, 0.20)
BASE_EVIDENCE_WEIGHTS = (0.05, 0.35, 0.25, 0.15, 0.15, 0.03, 0.02)
BASE_COUNT_RANGE = (3, 8)

# 场景 B：自评等级整体上移（1 级减少、3 级增多），理论 PSI 约 0.12
DRIFT_LEVEL_WEIGHTS = (0.25, 0.45, 0.30)

# 场景 C：证据全部塌缩为 none、技能数拉满到 9~10
DRIFT_EVIDENCE_WEIGHTS = (1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
DRIFT_COUNT_RANGE = (9, 10)


def synthesize(
    rng: random.Random,
    size: int,
    level_weights: tuple[float, ...] = BASE_LEVEL_WEIGHTS,
    evidence_weights: tuple[float, ...] = BASE_EVIDENCE_WEIGHTS,
    count_range: tuple[int, int] = BASE_COUNT_RANGE,
) -> list[dict]:
    """造一批与 prediction_log.build_record 同构的画像记录。"""
    records: list[dict] = []
    for _ in range(size):
        count = rng.randint(*count_range)
        levels = rng.choices(LEVEL_CHOICES, weights=level_weights, k=count)
        evidences = rng.choices(EVIDENCE_CHOICES, weights=evidence_weights, k=count)
        records.append(
            {
                "profile": {
                    "skill_count": count,
                    "skills": {
                        f"SKILL-{index:03d}": level
                        for index, level in enumerate(levels)
                    },
                    "evidence_levels": {
                        f"SKILL-{index:03d}": evidence
                        for index, evidence in enumerate(evidences)
                    },
                }
            }
        )
    return records


def run_scenario(
    rng: random.Random,
    level_weights: tuple[float, ...] = BASE_LEVEL_WEIGHTS,
    evidence_weights: tuple[float, ...] = BASE_EVIDENCE_WEIGHTS,
    count_range: tuple[int, int] = BASE_COUNT_RANGE,
) -> dict:
    """基线用标准画像，当前用给定参数；合并后按前 50% / 后 50% 切分。"""
    baseline = synthesize(rng, SAMPLE_SIZE)
    current = synthesize(
        rng,
        SAMPLE_SIZE,
        level_weights=level_weights,
        evidence_weights=evidence_weights,
        count_range=count_range,
    )
    return evaluate(baseline + current)


def _render_scenario(title: str, result: dict) -> list[str]:
    lines = [f"## {title}", ""]
    lines.append("| 维度 | PSI | 判定 |")
    lines.append("| --- | ---: | --- |")
    for name in DIMENSIONS:
        item = result["dimensions"][name]
        lines.append(f"| {DIMENSION_LABELS[name]} | {item['psi']:.4f} | {item['level']} |")
    lines.append("")
    return lines


def build_report(scenarios: list[tuple[str, dict]], assertions: list[str]) -> str:
    lines = [
        "# 漂移监控演练报告",
        "",
        f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"- 随机种子：{SEED}（固定，结论可复现）",
        f"- 每场景样本：基线 {SAMPLE_SIZE} 条 + 当前 {SAMPLE_SIZE} 条（合成，结构同预测记录）",
        "- 判定阈值：< 0.1 稳定 / 0.1~0.25 轻微漂移 / ≥ 0.25 显著漂移",
        "",
    ]
    for title, result in scenarios:
        lines.extend(_render_scenario(title, result))
    lines.append("## 断言结果")
    lines.append("")
    for note in assertions:
        lines.append(f"- {note}")
    lines.append("")
    lines.append("## 结论")
    lines.append("")
    lines.append("1. 同分布样本三项均判「稳定」，说明监控不会无端报警。")
    lines.append("2. 自评等级整体上移一档即被识别为漂移，灵敏度和阈值设定一致。")
    lines.append("3. 证据结构塌缩与技能数拉满被判「显著漂移」，能覆盖真实故障形态。")
    lines.append("4. 上线后例行检查：`python backend/scripts/monitor.py`（读 backend/predictions.jsonl）。")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="用合成数据演练 PSI 漂移监控的判定档位（ADR-013）"
    )
    parser.add_argument("--out", help="把 markdown 报告写到指定文件")
    args = parser.parse_args(argv)

    rng = random.Random(SEED)

    case_a = run_scenario(rng)
    case_b = run_scenario(rng, level_weights=DRIFT_LEVEL_WEIGHTS)
    case_c = run_scenario(
        rng,
        evidence_weights=DRIFT_EVIDENCE_WEIGHTS,
        count_range=DRIFT_COUNT_RANGE,
    )

    scenarios = [
        ("场景 A：无漂移（当前与基线同分布）", case_a),
        ("场景 B：轻度漂移（自评等级整体上移一档）", case_b),
        ("场景 C：显著漂移（证据塌缩为 none + 技能数拉满）", case_c),
    ]

    assertions: list[str] = []
    failures: list[str] = []

    def check(condition: bool, ok: str, bad: str) -> None:
        if condition:
            assertions.append(f"PASS  {ok}")
        else:
            assertions.append(f"FAIL  {bad}")
            failures.append(bad)

    psi_a = {name: case_a["dimensions"][name]["psi"] for name in DIMENSIONS}
    check(
        all(value < 0.1 for value in psi_a.values()),
        f"A 三项 PSI 均 < 0.1（{psi_a}）",
        f"A 出现误报：{psi_a}",
    )

    level_b = case_b["dimensions"]["self_level"]
    check(
        0.1 <= level_b["psi"] < 0.25,
        f"B 自评等级 PSI={level_b['psi']:.4f}，落在轻微漂移区间",
        f"B 自评等级 PSI={level_b['psi']:.4f}，未落在 0.1~0.25 区间",
    )

    evidence_c = case_c["dimensions"]["evidence_level"]
    count_c = case_c["dimensions"]["skill_count"]
    check(
        evidence_c["psi"] >= 0.25 and count_c["psi"] >= 0.25,
        f"C 证据 PSI={evidence_c['psi']:.4f}、技能数 PSI={count_c['psi']:.4f}，均显著漂移",
        f"C 未识别显著漂移：证据 {evidence_c['psi']:.4f}、技能数 {count_c['psi']:.4f}",
    )

    report = build_report(scenarios, assertions)
    print(report)

    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(report + "\n", encoding="utf-8")
        print(f"\n[drill] 报告已写入 {path}")

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
