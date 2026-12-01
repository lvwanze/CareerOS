#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @File       : test_prediction_log.py
# @Path       : backend/tests/test_prediction_log.py
# @Project    : CareerOS
# @Author     : 2428324206代旭
# @Date       : 2026-12-01 10:30:00
# @Version    : v1.0.0
"""预测记录的写、坏行容错、读回与聚合（收尾清单 M3 第 10 条）。

为什么这批测试必须存在：
    加分项二的验收写着"预测记录可持久化、读回"。此前只有写入、没有任何回读出口，
    这条验收其实无从判定——文件里有没有东西、能不能被程序读回来，全靠手工 cat。
    这 6 条用例把整条链路钉住：写进去 → 落盘 → 读回来 → 按职业汇总，
    中间还要求"写失败不影响响应"和"坏行不拖垮整个文件"两条容错。

为什么端到端那条要 monkeypatch 路径而不是清空真实文件：
    backend/predictions.jsonl 是本机跑服务时产生的真实记录，测试直接删了重来
    会把演示用的数据一起清掉。把路径指到 tmp_path，测试与真实数据互不影响。
"""
import importlib.util
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from packages.core.request_context import reset_request_id, set_request_id
from packages.core.schemas import CareerRecommendation, ProfileInput, SkillGap, SkillInput
from packages.service.main import app
from packages.service.prediction_log import (
    aggregate_by_occupation,
    read_records,
    record_prediction,
)

client = TestClient(app)

# 模块里 PREDICTIONS_PATH 是模块级全局，record_prediction 运行时才读；
# 测试用 monkeypatch 换路径时按「模块名.属性」字符串给目标，效果与 setattr 相同，
# 但不必 from packages.service import prediction_log —— 仓库根还留着旧布局的空壳
# packages/service/，那种"整包"导入会被 ruff 判成 first-party，和子模块导入分到
# 两个组、中间强制插空行。统一走子模块路径，ruff 分类才一致。
PREDICTIONS_PATH_TARGET = "packages.service.prediction_log.PREDICTIONS_PATH"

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


def test_record_prediction_appends_one_line_with_request_id(tmp_path, monkeypatch):
    """写一行：字段齐、request_id 取自上下文（与响应体/响应头同源）。"""
    target = tmp_path / "predictions.jsonl"
    monkeypatch.setattr(PREDICTIONS_PATH_TARGET, target)

    token = set_request_id("req_unittest01")
    try:
        record_prediction(
            PROFILE, [_recommendation("OCC-TEST-1", 0.5)], "matcher-v1"
        )
    finally:
        reset_request_id(token)

    lines = target.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["request_id"] == "req_unittest01"
    assert record["model_version"] == "matcher-v1"
    assert record["profile"]["skill_count"] == 1
    assert record["returns"] == [{"occupation_id": "OCC-TEST-1", "match_score": 0.5}]
    # 逐项贡献：只记 gap > 0 的技能，weight = importance × gap
    assert record["contributions"][0]["skill_id"] == "SKILL-ONET-2.A.1.a"
    assert record["contributions"][0]["weight"] == 7.5


def test_record_failure_is_swallowed_and_warned(tmp_path, monkeypatch, caplog):
    """写失败（父路径被一个同名文件占住）只留 warning，不抛异常。

    这条是"旁路"两个字的可执行版本：磁盘满 / 权限错时，推荐接口必须照常返回 200。
    """
    blocker = tmp_path / "blocker"
    blocker.write_text("我不是目录", encoding="utf-8")
    monkeypatch.setattr(PREDICTIONS_PATH_TARGET, blocker / "predictions.jsonl")

    with caplog.at_level("WARNING", logger="packages.service.prediction_log"):
        # 不抛异常本身就是断言：如果内部没吞掉 OSError，这行会直接让用例失败
        record_prediction(
            PROFILE, [_recommendation("OCC-TEST-1", 0.5)], "matcher-v1"
        )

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

    records, broken = read_records(target)

    assert len(records) == 1
    assert records[0]["request_id"] == "req_1"
    assert len(broken) == 2
    assert "第 2 行" in broken[0] and "第 3 行" in broken[1]


def test_read_records_returns_empty_when_file_missing(tmp_path):
    """文件还不存在不是错误：一次推荐都没发过就是这个状态。"""
    records, broken = read_records(tmp_path / "nope.jsonl")

    assert records == []
    assert broken == []


def test_aggregate_by_occupation_counts_exposures_and_top1(tmp_path):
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

    rows = aggregate_by_occupation(records)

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

    这条用例覆盖的是"接线"：路由有没有真的调用 record_prediction、
    request_id 是不是同一个、读回脚本能不能直接吃这份文件。
    任何一环断了，另外 5 条单测都还是绿的，但功能其实没接上。
    """
    target = tmp_path / "predictions.jsonl"
    monkeypatch.setattr(PREDICTIONS_PATH_TARGET, target)

    response = client.post(
        "/api/v1/recommendations",
        json={"profile": {"user_id": "e2e-user", "skills": [{"skill_id": "SKILL-ONET-2.A.1.a", "self_level": 2}]}},
    )

    assert response.status_code == 200
    body = response.json()
    records, broken = read_records(target)
    assert broken == []
    assert len(records) == 1
    assert records[0]["request_id"] == body["request_id"] == response.headers["X-Request-ID"]
    assert len(records[0]["returns"]) == len(body["data"]["recommendations"])
    # 落盘的职业与分数要与响应体逐条一致，不能"记录一套、返回一套"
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
    output = capsys.readouterr().out
    assert "OCC-A" in output


def _load_script():
    """按文件路径加载 backend/scripts/read_predictions.py。

    为什么不直接 import：backend/ 与 backend/scripts/ 都没有 __init__.py，
    `from backend.scripts...` 会 ModuleNotFoundError；为测试去加 __init__.py
    又会改变生产目录结构。importlib 按路径加载不动 sys.path，也不影响别的测试。
    """
    script_path = Path(__file__).resolve().parents[1] / "scripts" / "read_predictions.py"
    spec = importlib.util.spec_from_file_location("read_predictions_script", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
