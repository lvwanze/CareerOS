#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @File       : test_mlflow_tracking.py
# @Path       : backend/tests/test_mlflow_tracking.py
# @Project    : CareerOS
# @Author     : 2428324206代旭
# @Date       : 2026-12-01 11:20:00
# @Version    : v1.0.0
"""MLflow 追踪链路验收（收尾清单 M3 第 11 条：MLflow 追踪链路可正常使用）。

清单的验收原文是"`mlflow ui` 能看到 ≥2 个 run 且参数/指标可比较"。
"能看到"靠人眼看截图，"可比较"可以变成断言：两个 run 的参数落在不同列、
指标能被按 run 取出来。这里把后半句钉住，前半句交给 mlflow_smoke.py 出截图。

为什么整个文件用 importorskip 而不是让它失败：
    mlflow 在 backend/requirements-dev.txt（生产镜像不装它，见 tracking.py 的说明）。
    CI 只装 requirements.txt，所以这一组用例在 CI 里会被跳过——这是设计如此，
    不是"测试没跑"。本机装了 mlflow 就必须真的跑，不能静默跳过。

另有一条守卫用例：服务侧不许 import mlflow。这是加分项四的原话
（"只在离线评估运行里记 run，服务侧不接"），写进测试才算数。
"""

import re
from pathlib import Path

import pytest
from packages.core.settings import get_settings

PACKAGES = Path(__file__).resolve().parents[1] / "packages"


@pytest.fixture
def temp_tracking(tmp_path, monkeypatch):
    """把配置指向临时目录，实验库落在 tmp_path/mlflow，不碰本机真实实验记录。"""
    pytest.importorskip("mlflow", reason="mlflow 只在开发环境安装（requirements-dev.txt）")
    monkeypatch.setenv("CAREEROS_DATA_DIR", str(tmp_path / "data"))
    get_settings.cache_clear()
    yield tmp_path
    # 还原：清缓存，让后续用例读回真实环境
    monkeypatch.undo()
    get_settings.cache_clear()
    get_settings()


def test_tracking_uri_is_absolute_sqlite(temp_tracking):
    """tracking URI 必须是绝对路径的 sqlite。

    相对路径在 mlflow 里按当前工作目录展开：从 backend/ 起和从仓库根起会落到
    两个不同的库，症状是"我刚记的 run 不见了"。绝对路径是这条的唯一解。
    """
    from packages.training.tracking import resolve_tracking_uri

    uri = resolve_tracking_uri()

    assert uri.startswith("sqlite:///")
    db_path = Path(uri.removeprefix("sqlite:///"))
    assert db_path.is_absolute()
    assert db_path.parent.is_dir()
    assert db_path.parent == temp_tracking / ".mlflow"


def test_two_runs_params_and_metrics_are_comparable(temp_tracking):
    """记 2 个 run 后能读回来，且参数、指标按 run 分列可取——"可比较"的可执行版本。"""
    from packages.training.tracking import list_runs, log_evaluation_run

    run_a = log_evaluation_run(
        params={"model_version": "matcher-v1", "diversity_theta": 0.90},
        metrics={"hit_at_5": 0.42, "mrr": 0.31},
        run_name="smoke-a",
    )
    run_b = log_evaluation_run(
        params={"model_version": "matcher-v1", "diversity_theta": 0.80},
        metrics={"hit_at_5": 0.51, "mrr": 0.35},
        run_name="smoke-b",
    )

    assert run_a != run_b
    runs = {row["run_id"]: row for row in list_runs()}
    assert {run_a, run_b} <= set(runs)

    assert runs[run_a]["params.model_version"] == "matcher-v1"
    # 注意：mlflow 的 param 一律按字符串存（读回来是 '0.8' 而不是 0.8），
    # 只有 metric 是数值。做"参数可比较"的断言时得自己 float()，否则会比较成字符串。
    assert float(runs[run_b]["params.diversity_theta"]) == pytest.approx(0.80)
    assert runs[run_a]["metrics.hit_at_5"] == pytest.approx(0.42)
    assert runs[run_b]["metrics.mrr"] == pytest.approx(0.35)
    assert runs[run_a]["tags.mlflow.runName"] == "smoke-a"


def test_service_layer_never_imports_mlflow():
    """服务侧不接 MLflow：backend/packages/service 下不得出现 mlflow 导入。

    加这条的理由很实际：服务侧多 import 一个 mlflow，生产镜像会直接 ImportError
    起不来（镜像按 requirements.txt 装，没有 mlflow）。静态扫一遍比等构建失败早得多。
    """
    pattern = re.compile(r"^\s*(import\s+mlflow|from\s+mlflow)", re.MULTILINE)
    offenders = [
        path.relative_to(PACKAGES).as_posix()
        for path in sorted((PACKAGES / "service").rglob("*.py"))
        if pattern.search(path.read_text(encoding="utf-8"))
    ]

    assert offenders == [], f"服务层不得导入 mlflow（只在离线评估用）：{offenders}"
