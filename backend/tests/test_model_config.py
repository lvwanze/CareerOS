"""model_config 参数注册表测试。

重点不是「配置能读」，而是三件事：
1. 默认值必须等于历史硬编码常量——否则一次重构就把 D4 基线改了；
2. matcher 的模块级常量必须与配置同源，不能两处各写一份；
3. 坏配置必须当场报错，不能静默沿用默认值。
"""

import json

import pytest
from packages.training import matcher, model_config
from packages.training.model_config import MatcherConfig, load, parameter_table

# 2026-11-27 版 matcher.py 顶部的硬编码常量原值。
# 这份表是「重构不许改分数」的唯一凭据，改动它等于改基线，必须先过 smoke_test。
HISTORICAL_DEFAULTS = {
    "model_version": "matcher-v1",
    "top_k_default": 5,
    "diversity_theta": 0.90,
    "level_min": 0,
    "level_max": 4,
    "importance_min": 1.0,
    "importance_max": 5.0,
    "idf_smooth": 1.0,
    "idf_offset": 1.0,
    "achievement_cap": 1.0,
    "reason_limit": 4,
    "reason_mastered_limit": 2,
    "reason_gap_threshold": 2,
}


def test_defaults_match_historical_constants():
    """默认配置逐字段等于重构前的硬编码值。"""
    assert MatcherConfig().as_dict() == HISTORICAL_DEFAULTS


def test_matcher_constants_sourced_from_config():
    """matcher 暴露的常量必须与 ACTIVE_CONFIG 一致，防止两处各写一份后漂移。"""
    assert matcher.MODEL_VERSION == model_config.ACTIVE_CONFIG.model_version
    assert matcher.TOP_K_DEFAULT == model_config.ACTIVE_CONFIG.top_k_default
    assert matcher.DIVERSITY_THETA == model_config.ACTIVE_CONFIG.diversity_theta
    assert matcher.LEVEL_MIN == model_config.ACTIVE_CONFIG.level_min
    assert matcher.LEVEL_MAX == model_config.ACTIVE_CONFIG.level_max


def test_importance_norm_endpoints():
    """IM 归一化：原始 1 → 0，5 → 1，3 → 0.5，与 (IM-1)/4 完全等价。"""
    config = MatcherConfig()
    assert config.importance_span == pytest.approx(4.0)
    assert config.importance_norm(1.0) == pytest.approx(0.0)
    assert config.importance_norm(3.0) == pytest.approx(0.5)
    assert config.importance_norm(5.0) == pytest.approx(1.0)


def test_achievement_cap_default_is_one():
    """达成度封顶为 1：自评超过要求不再加分。"""
    assert matcher._achievement(4, 2) == pytest.approx(1.0)
    assert matcher._achievement(1, 4) == pytest.approx(0.25)
    assert matcher._achievement(0, 3) == pytest.approx(0.0)


def test_build_reasons_uses_config_limits(monkeypatch):
    """理由条数与「已达标」上限来自配置，改配置后行为应随之变化。"""
    gaps = [
        {"skill_name": "A", "status": matcher.STATUS_MASTERED, "gap": 0},
        {"skill_name": "B", "status": matcher.STATUS_MASTERED, "gap": 0},
        {"skill_name": "C", "status": matcher.STATUS_MASTERED, "gap": 0},
        {"skill_name": "D", "status": matcher.STATUS_IMPROVE, "gap": 3},
        {"skill_name": "E", "status": matcher.STATUS_IMPROVE, "gap": 3},
    ]
    # 默认：最多 2 条已达标 + 最多 4 条总数
    assert matcher._build_reasons(gaps) == ["A 已达标", "B 已达标", "D 还差 3 级", "E 还差 3 级"]

    # 换成只允许 1 条已达标、总共 2 条
    tightened = MatcherConfig(reason_mastered_limit=1, reason_limit=2)
    monkeypatch.setattr(matcher, "ACTIVE_CONFIG", tightened)
    assert matcher._build_reasons(gaps) == ["A 已达标", "D 还差 3 级"]


def test_build_reasons_respects_gap_threshold(monkeypatch):
    """缺口未达阈值（默认 2）不写进理由。"""
    gaps = [{"skill_name": "X", "status": matcher.STATUS_IMPROVE, "gap": 1}]
    assert matcher._build_reasons(gaps) == []
    monkeypatch.setattr(matcher, "ACTIVE_CONFIG", MatcherConfig(reason_gap_threshold=1))
    assert matcher._build_reasons(gaps) == ["X 还差 1 级"]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"top_k_default": 0},
        {"top_k_default": -3},
        {"diversity_theta": 1.5},
        {"diversity_theta": -0.1},
        {"level_min": 4, "level_max": 4},
        {"importance_min": 5.0, "importance_max": 1.0},
        {"idf_smooth": -1.0},
        {"achievement_cap": 0.0},
        {"model_version": "   "},
        {"reason_limit": 0},
    ],
)
def test_validate_rejects_bad_values(kwargs):
    """越界参数必须当场抛错，不能带病上线。"""
    with pytest.raises(ValueError):
        MatcherConfig(**kwargs).validate()


def test_load_without_path_returns_defaults(monkeypatch):
    """没配、也没有环境变量时直接返回默认值。"""
    monkeypatch.delenv(model_config.CONFIG_ENV_VAR, raising=False)
    assert load().as_dict() == HISTORICAL_DEFAULTS


def test_load_overrides_only_given_keys(tmp_path):
    """只覆盖出现的键，其余保持默认。"""
    path = tmp_path / "model_config.json"
    path.write_text(json.dumps({"diversity_theta": 0.8, "top_k_default": 3}), encoding="utf-8")

    config = load(path)
    assert config.diversity_theta == 0.80
    assert config.top_k_default == 3
    assert config.importance_max == 5.0  # 未出现的键保持默认


def test_load_rejects_unknown_key(tmp_path):
    """拼错参数名必须报错——静默沿用默认值是调参事故的主要来源。"""
    path = tmp_path / "model_config.json"
    path.write_text(json.dumps({"diversity_teta": 0.8}), encoding="utf-8")
    with pytest.raises(ValueError, match="未知参数"):
        load(path)


def test_load_rejects_bool_as_int(tmp_path):
    """JSON 的 true 会被 Python 当成 1，必须挡住，否则 top_k 静默变 1。"""
    path = tmp_path / "model_config.json"
    path.write_text(json.dumps({"top_k_default": True}), encoding="utf-8")
    with pytest.raises(ValueError, match="布尔"):
        load(path)


def test_load_rejects_fractional_int(tmp_path):
    """整数参数收到 2.5 必须报错，不能悄悄截断成 2。"""
    path = tmp_path / "model_config.json"
    path.write_text(json.dumps({"top_k_default": 2.5}), encoding="utf-8")
    with pytest.raises(ValueError, match="小数"):
        load(path)


def test_load_rejects_bool_as_float(tmp_path):
    """浮点参数收到 true 也要挡住：True 会被 float() 转成 1.0，静默改掉阈值。"""
    path = tmp_path / "model_config.json"
    path.write_text(json.dumps({"diversity_theta": True}), encoding="utf-8")
    with pytest.raises(ValueError, match="布尔"):
        load(path)


def test_load_rejects_non_object_json(tmp_path):
    """JSON 顶层不是对象时必须明说，而不是抛一个难懂的 TypeError。"""
    path = tmp_path / "model_config.json"
    path.write_text(json.dumps([{"diversity_theta": 0.8}]), encoding="utf-8")
    with pytest.raises(ValueError, match="顶层必须是对象"):
        load(path)


def test_load_explicit_missing_path_raises(tmp_path):
    """显式给的路径不存在是配置事故，不能当「没配」放过去。"""
    with pytest.raises(FileNotFoundError):
        load(tmp_path / "nope.json")


def test_load_env_var_missing_file_falls_back(monkeypatch, tmp_path):
    """环境变量指向的文件不存在时回退默认值（部署环境常见，不阻断启动）。"""
    monkeypatch.setenv(model_config.CONFIG_ENV_VAR, str(tmp_path / "gone.json"))
    assert load().as_dict() == HISTORICAL_DEFAULTS


def test_load_validates_merged_result(tmp_path):
    """覆盖值合法但组合后越界（min >= max）也必须拦下。"""
    path = tmp_path / "model_config.json"
    path.write_text(json.dumps({"importance_min": 6.0}), encoding="utf-8")
    with pytest.raises(ValueError, match="importance_min"):
        load(path)


def test_parameter_table_covers_every_field():
    """注册表要覆盖全部字段，否则新增参数会漏进文档与答辩材料。"""
    rows = parameter_table()
    assert {row["name"] for row in rows} == set(HISTORICAL_DEFAULTS)
    for row in rows:
        assert row["desc"] and row["contract"], f"{row['name']} 缺说明或契约出处"
        assert isinstance(row["value"], (int, float, str))


def test_dump_roundtrips_through_load(tmp_path):
    """导出 JSON 能被 load 原样读回——快照可用于复现某次实验的参数。"""
    path = tmp_path / "snapshot.json"
    path.write_text(model_config.dump(), encoding="utf-8")
    assert load(path).as_dict() == HISTORICAL_DEFAULTS
