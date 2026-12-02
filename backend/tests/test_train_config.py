"""train_config 训练参数注册表测试。

与 `test_model_config.py` 同口径，重点锁三件事：
1. 默认值与历史硬编码常量逐位相同——否则一次「配置化」就把入库报告改了；
2. `distill` / `train_distill.py` 实际消费配置，而不是两处各写一份；
3. 坏配置当场报错，不能静默沿用默认值跑完一次训练。
"""

import json
from pathlib import Path

import pytest
from packages.core.settings import BACKEND_DIR
from packages.training import distill, train_config
from packages.training.train_config import DEFAULT_CONFIG_PATH, TrainingConfig, load

# 2026-12-02 前写死在 train_distill.py / distill.py 里的训练参数原值。
# 数组按 as_dict() 的导出形态（list）记录；元组形态另在首个用例里断言。
HISTORICAL_DEFAULTS = {
    "seed": 42,
    "per_occupation": 150,
    "split_ratios": [0.7, 0.15, 0.15],
    "k_options": [3, 5, 8],
    "k_efficiency": 0.98,
    "logistic_max_iter": 2000,
    "logistic_c": 1.0,
    "tree_max_depth": 12,
}

# 入库 train_report.json 的 config 段格式（键顺序也一致，便于人工 diff）。
HISTORICAL_REPORT_CONFIG = {
    "seed": 42,
    "per_occupation": 150,
    "split_ratios": [0.7, 0.15, 0.15],
    "k_options": [3, 5, 8],
    "k_criterion": "验证集 Hit@K 达到 K=8 时 Hit 的 98% 的最小 K",
    "model": {"type": "LogisticRegression", "max_iter": 2000, "C": 1.0, "scaler": "StandardScaler"},
    "features": "skills.csv 全列顺序，自评等级 0-4，未填写按 0",
    "label_source": distill.LABEL_SOURCE,
}


def _load_script(name: str):
    """按路径加载 backend/scripts 下的训练入口（scripts 不是包）。"""
    import importlib.util

    path = BACKEND_DIR / "scripts" / name
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_defaults_match_historical_constants():
    """内置默认值逐字段等于配置化之前的硬编码值（数组在对象内保持元组形态）。"""
    config = TrainingConfig()
    assert config.split_ratios == (0.7, 0.15, 0.15)
    assert config.k_options == (3, 5, 8)
    assert config.as_dict() == HISTORICAL_DEFAULTS


def test_repo_config_file_matches_builtin_defaults():
    """入库的 backend/configs/training.json 与代码默认值一致，两处不许漂移。"""
    assert DEFAULT_CONFIG_PATH.is_file()
    assert load(DEFAULT_CONFIG_PATH).as_dict() == HISTORICAL_DEFAULTS


def test_distill_constants_sourced_from_config():
    """distill 暴露的常量必须与 DEFAULTS 同源，防止旧常量留在模块顶部漂移。"""
    assert distill.DEFAULT_SEED == train_config.DEFAULTS.seed
    assert distill.K_OPTIONS == train_config.DEFAULTS.k_options
    assert distill.K_EFFICIENCY == train_config.DEFAULTS.k_efficiency


def test_load_without_path_returns_repo_config(monkeypatch):
    """既没环境变量也没显式路径时，默认读入库配置文件。"""
    monkeypatch.delenv(train_config.CONFIG_ENV_VAR, raising=False)
    assert load().as_dict() == HISTORICAL_DEFAULTS


def test_load_overrides_only_given_keys(tmp_path):
    """只覆盖出现的键，其余保持默认。"""
    path = tmp_path / "training.json"
    path.write_text(json.dumps({"seed": 7, "logistic_c": 0.5}), encoding="utf-8")

    config = load(path)
    assert config.seed == 7
    assert config.logistic_c == 0.5
    assert config.per_occupation == 150  # 未出现的键保持默认


def test_load_rejects_unknown_key(tmp_path):
    """拼错参数名必须报错，不能静默沿用默认值。"""
    path = tmp_path / "training.json"
    path.write_text(json.dumps({"learning_rate": 0.1}), encoding="utf-8")
    with pytest.raises(ValueError, match="未知参数"):
        load(path)


def test_load_rejects_bad_split_ratios(tmp_path):
    """切分比例之和必须为 1，否则训练/验证/测试覆盖不完整。"""
    path = tmp_path / "training.json"
    path.write_text(json.dumps({"split_ratios": [0.8, 0.15, 0.15]}), encoding="utf-8")
    with pytest.raises(ValueError, match="split_ratios"):
        load(path)


def test_load_rejects_bool_as_int(tmp_path):
    """JSON 的 true 会被 Python 当成 1，必须挡住。"""
    path = tmp_path / "training.json"
    path.write_text(json.dumps({"seed": True}), encoding="utf-8")
    with pytest.raises(ValueError, match="布尔"):
        load(path)


def test_load_explicit_missing_path_raises(tmp_path):
    """显式给的路径不存在是配置事故，不能当「没配」放过去。"""
    with pytest.raises(FileNotFoundError):
        load(tmp_path / "nope.json")


def test_build_config_keeps_report_format():
    """报告 config 段的键、顺序与值保持历史格式，config_fingerprint 才能复现。"""
    module = _load_script("train_distill.py")
    config = TrainingConfig()
    built = module.build_config(config, config.seed, config.per_occupation)

    assert built == HISTORICAL_REPORT_CONFIG
    assert list(built) == list(HISTORICAL_REPORT_CONFIG)
    assert built["model"] == HISTORICAL_REPORT_CONFIG["model"]


def test_config_fingerprint_matches_committed_report():
    """代码生成的 config 指纹必须与入库报告一致——配置化不许改动已训练模型的身份。"""
    report_path = Path(BACKEND_DIR) / "reports" / "train_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    module = _load_script("train_distill.py")
    config = TrainingConfig()
    built = module.build_config(config, config.seed, config.per_occupation)

    assert distill.config_fingerprint(built) == report["config_fingerprint"]


def test_select_k_criterion_text_stable():
    """select_k 的规则文案随配置生成，默认配置下与历史报告逐字相同。"""
    rankings = [["A", "B", "C"], ["B", "A", "C"]]
    teacher = [["A", "B", "C"], ["B", "A", "C"]]
    decision = distill.select_k(rankings, teacher)
    assert decision["criterion"] == HISTORICAL_REPORT_CONFIG["k_criterion"]
    assert decision["options"] == [3, 5, 8]
