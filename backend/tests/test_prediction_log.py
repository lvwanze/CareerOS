"""prediction_log 的单元测试（M2 漂移监控的数据前提）。

为什么补这个文件：
    PR#22 加入预测记录时没有测试，写入路径零覆盖。ADR-013 的漂移监控依赖
    profile.evidence_levels 这一项——如果它没被真正写进文件，monitor.py 会一直
    读到空字典、三项监控退化成两项，却看不出任何异常。这里锁三件事：字段落盘、
    None 归一为 none、写失败不抛给调用方。
"""
from __future__ import annotations

import json
from types import SimpleNamespace

from packages.service import prediction_log


def _skill(skill_id: str, level: int, evidence: str | None = None):
    return SimpleNamespace(skill_id=skill_id, self_level=level, evidence_level=evidence)


def _profile(*skills):
    return SimpleNamespace(skills=list(skills), model_extra={})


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
    prediction_log.record_prediction(
        _profile(_skill("S1", 2, "self")), [], "matcher-v1"
    )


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

