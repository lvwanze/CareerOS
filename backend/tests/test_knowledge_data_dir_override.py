# -*- coding: utf-8 -*-
"""M8：KNOWLEDGE_DATA_DIR 覆盖入口的契约测试。

高帅龙的 e2e 用 tmp_path 现造 3×3 小表 + monkeypatch.setenv 设覆盖目录，
本文件验证这条路径确实生效，且：
1. 未设置时回退冻结表（生产行为不变）；
2. matcher 与 service/knowledge 同名同义，一次 setenv 两侧同时生效；
3. matcher 缓存按目录分键，不同 tmp_path 的小表不串数据；
4. 覆盖不新增 parents[...] 推算点（架构守门另测，此处只测行为）。
"""

from __future__ import annotations

from packages.service import knowledge
from packages.training import matcher

from tests._synthetic_data import TINY_OCCUPATIONS, write_tiny_dataset


def _clear_cache() -> None:
    """每个用例自己清缓存，避免测试间共享 _CACHE 状态。"""
    matcher._CACHE.clear()


def test_default_dir_when_unset(monkeypatch) -> None:
    """未设置覆盖时解析到基线常量，生产路径零变化。"""
    monkeypatch.delenv(matcher.DATA_DIR_ENV, raising=False)
    assert matcher.resolve_data_dir() == matcher.DATA_DIR
    assert knowledge.resolve_processed_dir() == knowledge.PROCESSED_DIR
    assert knowledge.resolve_reference_dir() == knowledge.REFERENCE_DIR
    # 两侧常量本身保持可导入（prediction_log / evaluation 依赖）
    assert knowledge.DATA_DIR.is_dir()
    assert matcher.DATA_DIR.is_dir()


def test_override_applies_to_both_modules(monkeypatch, tmp_path) -> None:
    """一次 setenv，matcher 与 knowledge 都指到小表目录。"""
    data_root = write_tiny_dataset(tmp_path / "data")
    tiny_processed = data_root / "processed"
    monkeypatch.setenv(matcher.DATA_DIR_ENV, str(tiny_processed))

    assert matcher.resolve_data_dir() == tiny_processed
    assert knowledge.resolve_processed_dir() == tiny_processed
    # 参考目录随覆盖推到同级，小表没有该目录 → 读取函数按既有 is_file 逻辑回退
    assert knowledge.resolve_reference_dir() == tiny_processed.parent / "reference"


def test_matcher_reads_tiny_table_and_cache_isolated(monkeypatch, tmp_path) -> None:
    """matcher 从覆盖目录读 3×3 小表；换一份目录不命中旧缓存。"""
    _clear_cache()
    root_a = write_tiny_dataset(tmp_path / "a")
    monkeypatch.setenv(matcher.DATA_DIR_ENV, str(root_a / "processed"))

    index_a = matcher._load_data()
    assert len(index_a["occupations"]) == 3
    assert len(index_a["skills"]) == 3
    # 同目录命中缓存：返回同一对象
    assert matcher._load_data() is index_a

    # 换第二份（内容相同但路径不同）目录：必须重新读，不能命中 A 的缓存
    root_b = write_tiny_dataset(tmp_path / "b")
    monkeypatch.setenv(matcher.DATA_DIR_ENV, str(root_b / "processed"))
    index_b = matcher._load_data()
    assert index_b is not index_a
    assert len(index_b["occupations"]) == 3

    # 切回 A：仍命中 A 的缓存（分键而非单值）
    monkeypatch.setenv(matcher.DATA_DIR_ENV, str(root_a / "processed"))
    assert matcher._load_data() is index_a
    _clear_cache()


def test_recommend_on_tiny_golden(monkeypatch, tmp_path) -> None:
    """3×3 小表 golden：完整 3 条、降序、ID 不重复（高帅龙 e2e 的同款断言）。"""
    _clear_cache()
    data_root = write_tiny_dataset(tmp_path / "data")
    monkeypatch.setenv(matcher.DATA_DIR_ENV, str(data_root / "processed"))

    # OCC-2 最看重 SKILL-B，用它组一份高匹配画像
    profile = {
        "skills": [
            {"skill_id": "SKILL-B", "self_level": 3, "evidence_level": "work"},
            {"skill_id": "SKILL-C", "self_level": 2, "evidence_level": "course"},
        ]
    }
    # write_tiny_dataset 的三个职业技能集合相同（Jaccard=1.0），默认
    # diversity_theta=0.90 会把它们当重复职业去重，只剩 1 条。
    # golden 要验的是"完整列表/降序/ID 不重复"，这里关掉多样性去重。
    result = matcher.recommend(profile, top_k=10, diversity_theta=1.0)

    assert len(result) == 3, "3×3 小表应返回全部三个职业"
    ids = [item["occupation_id"] for item in result]
    assert len(ids) == len(set(ids)), "推荐结果 ID 不得重复"
    scores = [item["match_score"] for item in result]
    assert scores == sorted(scores, reverse=True), "match_score 必须降序"
    expected = {occ[0] for occ in TINY_OCCUPATIONS}
    assert set(ids) == expected, "golden 完整列表应为三张小表的全部职业"
    _clear_cache()


def test_knowledge_reads_tiny_table(monkeypatch, tmp_path) -> None:
    """service 侧读取同样切到小表，reference 缺失时回退英文名而非 500。"""
    data_root = write_tiny_dataset(tmp_path / "data")
    monkeypatch.setenv(knowledge.DATA_DIR_ENV, str(data_root / "processed"))

    rows = knowledge.load_skill_rows()
    assert set(rows) == {"SKILL-A", "SKILL-B", "SKILL-C"}
    occupations = knowledge.load_occupations()
    assert set(occupations) == {"OCC-1", "OCC-2", "OCC-3"}
    # reference 不存在 → 中文名回退为英文名
    assert occupations["OCC-1"]["name_zh"] == "Occupation One"
