#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @File       : test_prediction_log.py
# @Path       : backend/tests/test_prediction_log.py
# @Project    : CareerOS
# @Author     : 2428324206代旭
# @Date       : 2026-12-01 20:05:00
# @Version    : v1.1.0
"""prediction_log 的单元测试（M2 漂移监控的数据前提 + M3 预测记录回读）。

这个文件合并了两拨用例，因为两边测的是同一个模块的两半：

* **写入路径**（M2，427ded1）——PR#22 加入预测记录时没有测试，写入路径零覆盖。
  ADR-013 的漂移监控依赖 `profile.evidence_levels` 这一项：如果它没被真正写进文件，
  `monitor.py` 会一直读到空字典、三项监控退化成两项，却看不出任何异常。
  这里锁三件事：字段落盘、None 归一为 none、写失败不抛给调用方。
* **回读与聚合**（M3，收尾清单第 10 条）——原来只有写入、没有回读出口，
  "预测记录可持久化、读回"这条验收其实无从判定。这半锁：坏行不拖垮整个文件、
  按职业聚合的口径、以及一次真实请求从落盘到读回 request_id 三处一致。

为什么不拆成两个文件：两条路径共用同一个 `PREDICTIONS_PATH` 和同一份行结构，
拆开后一边改了字段、另一边不一定跟着改，而"写的时候叫这个名、读的时候找另一个名"
这种问题，两个文件各自都能跑绿。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from packages.core.request_context import reset_request_id, set_request_id
from packages.core.schemas import CareerRecommendation, ProfileInput, SkillGap, SkillInput
from packages.service.main import app

from packages.service import prediction_log

client = TestClient(app)

BACKEND = Path(__file__).resolve().parents[1]


def _skill(skill_id: str, level: int, evidence: str | None = None):
    return SimpleNamespace(skill_id=skill_id, self_level=level, evidence_level=evidence)


def _profile(*skills):
    return SimpleNamespace(skills=list(skills), model_extra={})


# ---------------------------------------------------------------------------
# 一、写入路径（M2）
# ---------------------------------------------------------------------------
def test_record_prediction_writes_profile_digest(tmp_path, monkeypatch):
    path = tmp_path / "predictions.jsonl"
    monkeypatch.setattr(prediction_log, "PREDICTIONS_PATH", path)

    prediction_log.record_prediction(
        _profile(_skill("S1", 2, "course"), _skill("S2", 3, None)),
        [],
        "matcher-v1",
    )

    record = json.loads(path.read_text(encoding="utf-8").strip())
    assert record["model_version"] == "matcher-v1"
    assert record["profile"]["skill_count"] == 2
    assert record["profile"]["skills"] == {"S1": 2, "S2": 3}
    # 未传 evidence_level 时记 "none"，与 matcher._normalize_evidence 的归一口径一致
    assert record["profile"]["evidence_levels"] == {"S1": "course", "S2": "none"}


def test_record_prediction_appends_not_overwrites(tmp_path, monkeypatch):
    path = tmp_path / "predictions.jsonl"
    monkeypatch.setattr(prediction_log, "PREDICTIONS_PATH", path)

    profile = _profile(_skill("S1", 2, "self"))
    prediction_log.record_prediction(profile, [], "matcher-v1")
    prediction_log.record_prediction(profile, [], "matcher-v1")

    lines = path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2


def test_record_prediction_swallows_write_error(tmp_path, monkeypatch):
    """记录是旁路：目标路径不可写时只能 warning，不能把异常抛给调用方。"""
    blocker = tmp_path / "predictions.jsonl"
    blocker.mkdir()  # 建成目录，open("a") 必然失败

    monkeypatch.setattr(prediction_log, "PREDICTIONS_PATH", blocker)
    prediction_log.record_prediction(_profile(_skill("S1", 2, "self")), [], "matcher-v1")


def test_record_prediction_captures_weekly_hours(tmp_path, monkeypatch):
    """前端传了每周投入时长时要记下来；三个候选键名只取第一个命中的。"""
    path = tmp_path / "predictions.jsonl"
    monkeypatch.setattr(prediction_log, "PREDICTIONS_PATH", path)

    profile = SimpleNamespace(
        skills=[_skill("S1", 2, "self")],
        model_extra={"weekly_hours": 12, "hours_per_week": 99},
    )
    prediction_log.record_prediction(profile, [], "matcher-v1")

    record = json.loads(path.read_text(encoding="utf-8").strip())
    assert record["profile"]["weekly_hours"] == 12


# ---------------------------------------------------------------------------
# 二、回读与聚合（M3）
# ---------------------------------------------------------------------------
PROFILE = ProfileInput(
    user_id="unit-test-user",
    skills=[SkillInput(skill_id="SKILL-ONET-2.A.1.a", self_level=2)],
)


def _recommendation(occupation_id: str, score: float) -> CareerRecommendation:
    """造一条最小但字段合法的推荐结果，字段口径与 data_contract §3.5 一致。"""
    return CareerRecommendation(
        occupation_id=occupation_id,
        occupation_name="Test Occupation",
        occupation_name_zh="测试职业",
        match_score=score,
        skill_gaps=[
            SkillGap(
                skill_id="SKILL-ONET-2.A.1.a",
                skill_name="Reading Comprehension",
                skill_name_zh="阅读理解",
                gap=2,
                importance=3.75,
                status="needs_improvement",
                current_level=1,
                required_level=3,
            )
        ],
        recommendation_reasons=["测试用"],
        matched_skills=[],
        skills_to_improve=["SKILL-ONET-2.A.1.a"],
        skills_to_verify=[],
    )


def test_record_prediction_uses_request_id_from_context(tmp_path, monkeypatch):
    """request_id 取自上下文，与响应体/响应头同源；顺带锁住逐项贡献的乘积累加。"""
    target = tmp_path / "predictions.jsonl"
    monkeypatch.setattr(prediction_log, "PREDICTIONS_PATH", target)

    token = set_request_id("req_unittest01")
    try:
        prediction_log.record_prediction(PROFILE, [_recommendation("OCC-TEST-1", 0.5)], "matcher-v1")
    finally:
        reset_request_id(token)

    record = json.loads(target.read_text(encoding="utf-8").strip())
    assert record["request_id"] == "req_unittest01"
    assert record["returns"] == [{"occupation_id": "OCC-TEST-1", "match_score": 0.5}]
    # 贡献只记 gap > 0 的技能，weight = importance × gap
    assert record["contributions"][0]["skill_id"] == "SKILL-ONET-2.A.1.a"
    assert record["contributions"][0]["weight"] == 7.5


def test_record_failure_is_warned_not_raised(tmp_path, monkeypatch, caplog):
    """写失败（父路径被同名文件占住）只留 warning，不抛异常——"旁路"的可执行版本。"""
    blocker = tmp_path / "blocker"
    blocker.write_text("我不是目录", encoding="utf-8")
    monkeypatch.setattr(prediction_log, "PREDICTIONS_PATH", blocker / "predictions.jsonl")

    with caplog.at_level("WARNING", logger="packages.service.prediction_log"):
        prediction_log.record_prediction(PROFILE, [_recommendation("OCC-TEST-1", 0.5)], "matcher-v1")

    assert any("预测记录写入失败" in item.getMessage() for item in caplog.records)


def test_read_records_skips_broken_lines(tmp_path):
    """坏行只计数不中断：半行 JSON 与缺字段行都跳过，好行照读。"""
    target = tmp_path / "predictions.jsonl"
    good = {"request_id": "req_1", "returns": [{"occupation_id": "OCC-A", "match_score": 0.6}]}
    target.write_text(
        "\n".join(
            [
                json.dumps(good, ensure_ascii=False),
                '{"request_id": "req_2", "retur',  # 写盘被打断留下的半行
                json.dumps({"request_id": "req_3"}),  # 缺 returns
                "",  # 空行直接忽略，不算坏行
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    records, broken = prediction_log.read_records(target)

    assert len(records) == 1
    assert records[0]["request_id"] == "req_1"
    assert len(broken) == 2
    assert "第 2 行" in broken[0] and "第 3 行" in broken[1]


def test_read_records_returns_empty_when_file_missing(tmp_path):
    """文件还不存在不是错误：一次推荐都没发过就是这个状态。"""
    records, broken = prediction_log.read_records(tmp_path / "nope.jsonl")

    assert records == []
    assert broken == []


def test_aggregate_by_occupation_counts_exposures_and_top1():
    """聚合口径：曝光次数、平均分、最高分、首位次数，按曝光降序。"""
    records = [
        {
            "returns": [
                {"occupation_id": "OCC-A", "match_score": 0.8},
                {"occupation_id": "OCC-B", "match_score": 0.4},
            ]
        },
        {
            "returns": [
                {"occupation_id": "OCC-A", "match_score": 0.6},
                {"occupation_id": "OCC-B", "match_score": 0.2},
            ]
        },
    ]

    rows = prediction_log.aggregate_by_occupation(records)

    # A、B 各曝光 2 次；A 两次都在首位（0.8 / 0.6），B 两次都是次位
    assert [row["occupation_id"] for row in rows] == ["OCC-A", "OCC-B"]
    assert rows[0] == {
        "occupation_id": "OCC-A",
        "exposures": 2,
        "avg_score": 0.7,
        "max_score": 0.8,
        "top1_count": 2,
    }
    assert rows[1] == {
        "occupation_id": "OCC-B",
        "exposures": 2,
        "avg_score": 0.3,
        "max_score": 0.4,
        "top1_count": 0,
    }


def test_end_to_end_record_then_read_back(tmp_path, monkeypatch):
    """端到端：走真实接口发一次推荐 → 记录落盘 → 读回来与响应体对得上。

    覆盖的是"接线"：路由有没有真的调用 record_prediction、request_id 是不是同一个、
    读回脚本能不能直接吃这份文件。任何一环断了，上面几条单测都还是绿的。
    """
    target = tmp_path / "predictions.jsonl"
    monkeypatch.setattr(prediction_log, "PREDICTIONS_PATH", target)

    response = client.post(
        "/api/v1/recommendations",
        json={
            "profile": {
                "user_id": "e2e-user",
                "skills": [{"skill_id": "SKILL-ONET-2.A.1.a", "self_level": 2}],
            }
        },
    )

    assert response.status_code == 200
    body = response.json()
    records, broken = prediction_log.read_records(target)
    assert broken == []
    assert len(records) == 1
    assert records[0]["request_id"] == body["request_id"] == response.headers["X-Request-ID"]
    assert len(records[0]["returns"]) == len(body["data"]["recommendations"])
    assert [item["occupation_id"] for item in records[0]["returns"]] == [
        item["occupation_id"] for item in body["data"]["recommendations"]
    ]


@pytest.mark.parametrize("args", [["--top", "3"], ["--json"]])
def test_read_predictions_script_runs(args, tmp_path, capsys):
    """回读脚本本体：能跑通、能出数（脚本自己的排版逻辑也要有人走一遍）。"""
    target = tmp_path / "predictions.jsonl"
    target.write_text(
        json.dumps(
            {"request_id": "req_1", "returns": [{"occupation_id": "OCC-A", "match_score": 0.5}]},
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    assert _load_script().main(["--path", str(target), *args]) == 0
    assert "OCC-A" in capsys.readouterr().out


def _load_script():
    """按文件路径加载 backend/scripts/read_predictions.py。

    为什么不直接 import：backend/ 与 backend/scripts/ 都没有 __init__.py，
    `from backend.scripts...` 会 ModuleNotFoundError；为测试去加 __init__.py
    又会改变生产目录结构。importlib 按路径加载不动 sys.path，也不影响别的测试。
    """
    script_path = BACKEND / "scripts" / "read_predictions.py"
    spec = importlib.util.spec_from_file_location("read_predictions_script", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
