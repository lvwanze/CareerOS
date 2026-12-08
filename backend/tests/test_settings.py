#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @File       : test_settings.py
# @Path       : backend/tests/test_settings.py
# @Project    : CareerOS
# @Author     : 2428324206代旭
# @Date       : 2026-12-01 09:55:00
# @Version    : v1.0.0
"""配置系统验收（收尾清单 M3 第 11 条：配置系统可正常使用）。

清单给的验收只有两句，两句都翻译成用例：
  1. "从任意工作目录 uvicorn packages.service.main:app 都能定位数据"
     → test_data_dir_independent_of_working_directory
  2. "配置键拼错时启动即报错"
     → test_typo_env_key_fails_fast / test_typo_dotenv_key_fails_fast

另外三条兜住"能正常用"：默认值自洽、环境变量可覆盖、老键 LOG_LEVEL 没被改坏。

为什么每条用例后都要清缓存：
    get_settings 是 lru_cache 单例。测试里 monkeypatch 环境变量后如果不 reload，
    读到的是上一个用例留下的对象；不清理，还会把污染带给后面的用例。
    这类"测试之间互相影响"的失败最难查——单跑绿、全量红。
"""

from pathlib import Path

import pytest
from packages.core import settings as settings_module
from packages.core.settings import BACKEND_DIR, Settings, get_settings, reload_settings
from pydantic import ValidationError


@pytest.fixture
def env(monkeypatch):
    """干净的配置缓存 + 自动还原的环境变量。

    退出时先让 monkeypatch 把环境恢复，再重建缓存，保证下一个用例拿到的是
    真实环境的 Settings，而不是本用例造出来的那个。
    """
    get_settings.cache_clear()
    yield monkeypatch
    monkeypatch.undo()
    get_settings.cache_clear()
    get_settings()


def test_default_settings_point_to_backend_data():
    """默认值自洽：data_dir 指向 backend/data，派生的三个路径都在它下面。"""
    settings = Settings()

    assert settings.data_dir == BACKEND_DIR / "data"
    assert settings.processed_dir == settings.data_dir / "processed"
    assert settings.reference_dir == settings.data_dir / "reference"
    assert settings.predictions_path == settings.data_dir.parent / "predictions.jsonl"
    assert settings.mlflow_dir == settings.data_dir.parent / ".mlflow"
    # 默认路径必须真的能用，否则"默认值对"只是字面上的对
    assert (settings.processed_dir / "occupations.csv").is_file()


def test_data_dir_independent_of_working_directory(env, tmp_path):
    """换到任意工作目录，数据目录仍然解析到 backend/data。

    这是清单那句验收的可执行版本。改这一版之前，health.py / occupations.py
    用 parents[3] 自己推，虽然结果也是对的，但"对"依赖每个文件自己的层级；
    现在只有 settings.py 算一次，工作目录彻底参与不进来。
    """
    env.chdir(tmp_path)
    settings = reload_settings()

    assert settings.data_dir == BACKEND_DIR / "data"
    assert settings.data_dir.is_absolute()
    assert (settings.data_dir / "processed" / "occupations.csv").is_file()


def test_env_override_takes_effect(env, tmp_path):
    """CAREEROS_DATA_DIR 能覆盖默认值（镜像挂载、测试用临时目录靠它）。"""
    env.setenv("CAREEROS_DATA_DIR", str(tmp_path))
    settings = reload_settings()

    assert settings.data_dir == tmp_path
    assert settings.processed_dir == tmp_path / "processed"


def test_predictions_file_override(env, tmp_path):
    """预测记录可指到挂载卷：容器重建不丢监控数据。"""
    target = tmp_path / "predictions" / "predictions.jsonl"
    env.setenv("CAREEROS_PREDICTIONS_FILE", str(target))
    settings = reload_settings()

    assert settings.predictions_path == target


def test_mlflow_tracking_uri_override(env):
    """平台化 MLflow：显式 URI 优先于本地 SQLite，标准键也认。"""
    env.delenv("MLFLOW_TRACKING_URI", raising=False)
    env.setenv("CAREEROS_MLFLOW_TRACKING_URI", "http://127.0.0.1:5000")
    assert reload_settings().mlflow_tracking_uri == "http://127.0.0.1:5000"

    env.delenv("CAREEROS_MLFLOW_TRACKING_URI")
    env.setenv("MLFLOW_TRACKING_URI", "http://mlflow:5000")
    assert reload_settings().mlflow_tracking_uri == "http://mlflow:5000"


def test_legacy_and_new_log_level_keys(env):
    """日志级别两个键都认：老键 LOG_LEVEL（compose 在用）与新键 CAREEROS_LOG_LEVEL。"""
    env.delenv("LOG_LEVEL", raising=False)
    env.delenv("CAREEROS_LOG_LEVEL", raising=False)
    assert reload_settings().log_level == "INFO"

    env.setenv("LOG_LEVEL", "DEBUG")
    assert reload_settings().log_level == "DEBUG"

    env.delenv("LOG_LEVEL")
    env.setenv("CAREEROS_LOG_LEVEL", "WARNING")
    assert reload_settings().log_level == "WARNING"


def test_typo_env_key_fails_fast(env):
    """拼错一个字母必须在启动时炸，并指出正确写法。

    pydantic-settings 的 extra="forbid" 不管环境变量（实测 2.16.3：多出来的
    CAREEROS_XXX 被静默忽略）。所以这条用例保护的是我们自己那段扫描逻辑——
    它一旦被删，"写了配置但没生效"就会重新变成答辩现场查不出来的问题。
    """
    env.setenv("CAREEROS_DATA_DRI", "/tmp/x")

    with pytest.raises(ValidationError) as excinfo:
        reload_settings()

    message = str(excinfo.value)
    assert "CAREEROS_DATA_DRI" in message
    assert "CAREEROS_DATA_DIR" in message


def test_typo_dotenv_key_fails_fast(env, tmp_path):
    """写在 .env 里的拼错键同样拦住（.env 是实际最常用的入口）。"""
    env_file = tmp_path / ".env"
    env_file.write_text("CAREEROS_DATA_DRI=/tmp/x\n", encoding="utf-8")
    env.setattr(settings_module, "ENV_FILE", env_file)

    with pytest.raises(ValidationError) as excinfo:
        Settings()

    assert "CAREEROS_DATA_DRI" in str(excinfo.value)


def test_unrelated_env_vars_are_ignored(env):
    """不带本前缀的环境变量一律不管：同机跑别的服务时不该因为它的变量起不来。"""
    env.setenv("SOME_OTHER_SERVICE_DATA_DIR", "/tmp/x")
    env.setenv("LOG_LEVEL_UNUSED", "whatever")

    settings = reload_settings()

    assert settings.data_dir == BACKEND_DIR / "data"


def test_settings_are_frozen():
    """配置对象只读：运行期被某处顺手改掉，比读不到还难查。"""
    settings = Settings()

    with pytest.raises(ValidationError):
        settings.data_dir = Path("/tmp")  # type: ignore[misc]
