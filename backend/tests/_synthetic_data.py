# -*- coding: utf-8 -*-
"""测试内现造的 3 职业 × 3 技能小数据（契约列齐全），供 M5/M6/M8 测试共用。

质量门必须在"只有代码和测试"的环境里跑通，所以这里不读 data/processed。
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

TINY_SKILLS = [
    ("SKILL-A", "Skill A"),
    ("SKILL-B", "Skill B"),
    ("SKILL-C", "Skill C"),
]

TINY_OCCUPATIONS = [
    ("OCC-1", "Occupation One", [("SKILL-A", 5.0, 3), ("SKILL-B", 4.0, 2), ("SKILL-C", 3.0, 1)]),
    ("OCC-2", "Occupation Two", [("SKILL-A", 3.0, 1), ("SKILL-B", 5.0, 3), ("SKILL-C", 4.0, 2)]),
    ("OCC-3", "Occupation Three", [("SKILL-A", 3.0, 1), ("SKILL-B", 3.0, 1), ("SKILL-C", 5.0, 3)]),
]

TINY_FEATURE_IDS = [skill_id for skill_id, _ in TINY_SKILLS]


def write_tiny_dataset(root: Path) -> Path:
    """按 data_contract 的列结构写三张表 + 一个占位 manifest，返回数据根目录。"""
    root = Path(root)
    processed = root / "processed"
    processed.mkdir(parents=True, exist_ok=True)

    with (processed / "occupations.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["occupation_id", "name", "description", "category", "source", "source_id"])
        for occupation_id, name, _ in TINY_OCCUPATIONS:
            writer.writerow([occupation_id, name, "", "Computer and Mathematical", "ONET", occupation_id])

    with (processed / "skills.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["skill_id", "name", "category", "description", "source", "source_id"])
        for skill_id, name in TINY_SKILLS:
            writer.writerow([skill_id, name, "essential", "", "ONET", skill_id])

    with (processed / "occupation_skills.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["occupation_id", "skill_id", "importance", "required_level"])
        for occupation_id, _, relations in TINY_OCCUPATIONS:
            for skill_id, importance, required_level in relations:
                writer.writerow([occupation_id, skill_id, f"{importance:.2f}", required_level])

    (root / "manifest.json").write_text(json.dumps({"version": "0.0.0-test", "files": {}}), encoding="utf-8")
    return root
