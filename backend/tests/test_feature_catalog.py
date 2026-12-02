"""feature_catalog 单一来源测试（M4）。

锁三件事：
1. 目录声明的列 == 三张成品表表头（目录真的描述数据）；
2. matcher / distill 取列必须经过 `feature_source.read_table`，不再直接 read_csv；
3. 表头漂移（目录漏列、数据多列）当场报错，不静默少读。
"""

import csv
import importlib.util
from pathlib import Path

import pytest
from packages.core import feature_catalog
from packages.core.settings import BACKEND_DIR
from packages.training import distill, matcher
from packages.training.feature_source import read_table

from tests._synthetic_data import write_tiny_dataset

PROCESSED = BACKEND_DIR / "data" / "processed"


def _header(path: Path) -> list[str]:
    with path.open(encoding="utf-8", newline="") as file:
        return next(csv.reader(file))


def test_catalog_columns_match_processed_headers():
    """目录声明的列与三张成品表表头逐列一致（6/6/4）。"""
    catalog = feature_catalog.load()
    for table in feature_catalog.CATALOG_TABLES:
        assert feature_catalog.table_columns(table, catalog) == _header(PROCESSED / table)


def test_regex_fallback_reads_same_columns():
    """无 PyYAML 时的极简解析也要给出同样的列（换机器不因缺依赖而漂移）。"""
    text = feature_catalog.CATALOG_PATH.read_text(encoding="utf-8")
    fallback = feature_catalog._parse_with_regex(text)
    for table in feature_catalog.CATALOG_TABLES:
        assert feature_catalog.table_columns(table, fallback) == _header(PROCESSED / table)


def test_load_missing_explicit_path_raises(tmp_path):
    """显式路径不存在必须报错，不能当「没配」静默回退。"""
    with pytest.raises(FileNotFoundError):
        feature_catalog.load(tmp_path / "nope.yaml")


def test_table_columns_rejects_unknown_table():
    """目录没声明的表名要报出可用表，便于纠正拼写。"""
    with pytest.raises(KeyError, match="occupations.csv"):
        feature_catalog.table_columns("unknown.csv")


def test_read_table_selects_only_declared_columns(tmp_path):
    """表头与目录一致时正常读取，列顺序保持目录（即文件）顺序。"""
    path = tmp_path / "tiny.csv"
    path.write_text("a,b\n1,2\n", encoding="utf-8")
    catalog = {"tables": {"tiny.csv": {"columns": [{"name": "a"}, {"name": "b"}]}}}

    frame = read_table(tmp_path, "tiny.csv", catalog=catalog, dtype=str)
    assert frame.columns.tolist() == ["a", "b"]
    assert frame.iloc[0].tolist() == ["1", "2"]


def test_read_table_rejects_header_drift(tmp_path):
    """数据表多出目录未登记的列时必须报错，不能 usecols 静默忽略。"""
    path = tmp_path / "tiny.csv"
    path.write_text("a,b,c\n1,2,3\n", encoding="utf-8")
    catalog = {"tables": {"tiny.csv": {"columns": [{"name": "a"}, {"name": "b"}]}}}

    with pytest.raises(ValueError, match="不一致"):
        read_table(tmp_path, "tiny.csv", catalog=catalog)


def test_matcher_loads_every_table_through_feature_source(monkeypatch, tmp_path):
    """matcher 三张表全部经 read_table（目录驱动）；顺带在 3×3 合成数据上跑通。"""
    data_root = write_tiny_dataset(tmp_path / "tiny")
    monkeypatch.setenv(matcher.DATA_DIR_ENV, str(data_root / "processed"))
    calls: list[str] = []
    real_read = matcher.read_table

    def spy(processed_dir, table, **kwargs):
        calls.append(table)
        return real_read(processed_dir, table, **kwargs)

    monkeypatch.setattr(matcher, "read_table", spy)
    matcher._CACHE.clear()
    try:
        index = matcher._load_data()
    finally:
        matcher._CACHE.clear()

    assert calls == ["occupations.csv", "skills.csv", "occupation_skills.csv"]
    assert len(index["occupations"]) == 3
    assert len(index["relations"]) == 9


def test_distill_load_assets_uses_feature_source(monkeypatch, tmp_path):
    """训练侧读表同样走目录；3×3 合成数据可完整加载。"""
    data_root = write_tiny_dataset(tmp_path / "tiny")
    calls: list[str] = []
    real_read = distill.read_table

    def spy(processed_dir, table, **kwargs):
        calls.append(table)
        return real_read(processed_dir, table, **kwargs)

    monkeypatch.setattr(distill, "read_table", spy)
    assets = distill.load_assets(data_root)

    assert calls == ["occupations.csv", "skills.csv", "occupation_skills.csv"]
    assert assets.skill_ids == ("SKILL-A", "SKILL-B", "SKILL-C")


def test_check_script_uses_shared_parser():
    """校验脚本不再自带第三份解析器：load_catalog 与 core 解析结果一致。"""
    path = BACKEND_DIR / "scripts" / "check_feature_catalog.py"
    spec = importlib.util.spec_from_file_location("check_feature_catalog", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.load_catalog(feature_catalog.CATALOG_PATH) == feature_catalog.load()
