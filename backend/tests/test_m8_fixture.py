# -*- coding: utf-8 -*-
"""M8 质量门：小表 fixture 自检。

不需要后端、不需要薛宏博的 load_knowledge 改造即可运行——只校验
``tests/fixtures/m8_small/`` 这份只读源本身是否可信：

  1. 表头逐列照抄冻结表（列数与列名顺序一致）；
  2. 行数符合小表口径（3 / 3 / 7）；
  3. 主键唯一（职业 ID、技能 ID、关联复合键）；
  4. 外键全部命中（关联表的两个 ID 都能在主表找到）；
  5. 格式合规：UTF-8 无 BOM、逗号分隔、LF 换行；
  6. 值域合规：importance 两位小数且在 3.00~4.88，required_level 整数 1~3；
  7. 物理隔离：fixture 与冻结三表内容不同、路径不同，谁都没被谁替换。

fixture 不参与运行，这些用例只读它，不写回。
"""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
FIXTURE = BACKEND / "tests" / "fixtures" / "m8_small"
FROZEN = BACKEND / "data" / "processed"

OCC_HEADER = ["occupation_id", "name", "description", "category", "source", "source_id"]
SKILL_HEADER = ["skill_id", "name", "category", "description", "source", "source_id"]
REL_HEADER = ["occupation_id", "skill_id", "importance", "required_level"]


def _read(name: str) -> list[dict]:
    with (FIXTURE / name).open(encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        assert reader.fieldnames is not None
        return list(reader)


@pytest.fixture(scope="module")
def tables() -> dict[str, list[dict]]:
    return {
        "occupations": _read("occupations.csv"),
        "skills": _read("skills.csv"),
        "relations": _read("occupation_skills.csv"),
    }


@pytest.mark.parametrize(
    ("name", "header"),
    [("occupations.csv", OCC_HEADER), ("skills.csv", SKILL_HEADER), ("occupation_skills.csv", REL_HEADER)],
)
def test_header_matches_frozen_contract(name: str, header: list[str]) -> None:
    """表头逐列照抄冻结表，顺序也必须一致。"""
    with (FIXTURE / name).open(encoding="utf-8", newline="") as file:
        reader = csv.reader(file)
        assert next(reader) == header


def test_row_counts(tables: dict) -> None:
    assert len(tables["occupations"]) == 3
    assert len(tables["skills"]) == 3
    assert len(tables["relations"]) == 7


def test_primary_keys_unique(tables: dict) -> None:
    occ_ids = [r["occupation_id"] for r in tables["occupations"]]
    skill_ids = [r["skill_id"] for r in tables["skills"]]
    rel_keys = [(r["occupation_id"], r["skill_id"]) for r in tables["relations"]]
    assert len(occ_ids) == len(set(occ_ids))
    assert len(skill_ids) == len(set(skill_ids))
    assert len(rel_keys) == len(set(rel_keys))


def test_foreign_keys_hit(tables: dict) -> None:
    occ_ids = {r["occupation_id"] for r in tables["occupations"]}
    skill_ids = {r["skill_id"] for r in tables["skills"]}
    for row in tables["relations"]:
        assert row["occupation_id"] in occ_ids, row
        assert row["skill_id"] in skill_ids, row


@pytest.mark.parametrize("name", ["occupations.csv", "skills.csv", "occupation_skills.csv"])
def test_format_no_bom_lf(name: str) -> None:
    raw = (FIXTURE / name).read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf"), f"{name} 不应有 UTF-8 BOM"
    assert b"\r\n" not in raw, f"{name} 应为 LF 换行"


def test_value_ranges(tables: dict) -> None:
    for row in tables["relations"]:
        im = row["importance"]
        # 两位小数：如 4.75 / 3.00，不允许 4.7 / 4.755
        assert len(im.split(".")[-1]) == 2, im
        assert 3.00 <= float(im) <= 4.88, im
        rl = row["required_level"]
        assert str(int(rl)) == rl, f"required_level 须为整数：{rl}"
        assert 1 <= int(rl) <= 3, rl


def test_physically_isolated_from_frozen() -> None:
    """fixture 与冻结三表内容、路径都必须不同，不能互相替换。"""
    for name in ("occupations.csv", "skills.csv", "occupation_skills.csv"):
        fx = FIXTURE / name
        frozen = FROZEN / name
        assert fx.resolve() != frozen.resolve()
        assert fx.read_bytes() != frozen.read_bytes(), f"{name} fixture 与冻结表内容相同，失去隔离意义"


def test_skill_sets_differ_to_avoid_jaccard_dedup(tables: dict) -> None:
    """三个职业的技能集合必须互不相同，否则 Jaccard=1.0 会被去重到 1 条。"""
    by_occ: dict[str, set[str]] = {}
    for row in tables["relations"]:
        by_occ.setdefault(row["occupation_id"], set()).add(row["skill_id"])
    sets = list(by_occ.values())
    assert len(sets) == len({frozenset(s) for s in sets}), "存在技能集合完全相同的职业，会被 diversity_theta=0.90 去重"
