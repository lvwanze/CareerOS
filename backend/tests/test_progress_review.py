"""每周进步回顾接口（/api/v1/progress-review）测试。

LLM 路径用 monkeypatch 伪造，不发真实网络请求；
未配置密钥时的降级路径（source=fallback + 三段规则总结）必须始终可用。
"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from packages.service.main import app
from packages.service.routers import learning_advice as advice_module

client = TestClient(app)

OCCUPATION_ID = "OCC-ONET-15-1252.00"
SKILL_ID = "SKILL-ONET-2.A.1.a"


@pytest.fixture(autouse=True)
def _isolate_local_env_file(monkeypatch):
    """本机 backend/.env 可能配了真实密钥：单测一律不读，避免真实网络与计费。"""
    monkeypatch.setattr(advice_module, "_ENV_FILE", Path("missing.env"))


def _payload(**overrides) -> dict:
    payload = {
        "occupation_id": OCCUPATION_ID,
        "skill_id": SKILL_ID,
        "current_level": 1,
        "required_level": 3,
        "week_start": "2026-11-30",
        "entries": [
            {"date": "2026-11-30", "minutes": 45, "activity": "课程学习", "note": "绪论"},
            {"date": "2026-12-01", "minutes": 30, "activity": "动手练习"},
        ],
    }
    payload.update(overrides)
    return payload


def setup_function() -> None:
    advice_module._REVIEW_CACHE.clear()


def test_fallback_review_when_llm_not_configured(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)

    response = client.post("/api/v1/progress-review", json=_payload())

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["source"] == "fallback"
    assert data["model"] is None
    assert data["count"] == 2
    assert data["total_minutes"] == 75
    assert data["active_days"] == 2
    for heading in ("本周总结", "下一步目标", "学习资料"):
        assert heading in data["review"]
    assert "检索" in data["review"]


def test_empty_week_fallback_still_returns_review(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)

    response = client.post("/api/v1/progress-review", json=_payload(entries=[]))

    data = response.json()["data"]
    assert data["count"] == 0
    assert data["total_minutes"] == 0
    assert "还没有学习记录" in data["review"]


def test_ai_source_when_llm_returns_content(monkeypatch):
    calls: list[list[dict]] = []

    def fake_call(messages: list[dict]) -> tuple[str | None, str | None]:
        calls.append(messages)
        return "【本周总结】AI 正文", "fake-model"

    monkeypatch.setattr(advice_module, "_call_llm", fake_call)

    response = client.post("/api/v1/progress-review", json=_payload())

    data = response.json()["data"]
    assert data["source"] == "ai"
    assert data["model"] == "fake-model"
    assert data["review"] == "【本周总结】AI 正文"
    user_prompt = calls[0][1]["content"]
    assert "本周学习记录" in user_prompt
    assert "45 分钟" in user_prompt


def test_cache_keyed_by_entries(monkeypatch):
    calls: list[int] = []

    def fake_call(messages: list[dict]) -> tuple[str | None, str | None]:
        calls.append(1)
        return "缓存测试", "fake-model"

    monkeypatch.setattr(advice_module, "_call_llm", fake_call)

    client.post("/api/v1/progress-review", json=_payload())
    client.post("/api/v1/progress-review", json=_payload())
    assert len(calls) == 1

    changed = _payload(
        entries=[{"date": "2026-12-01", "minutes": 60, "activity": "项目实践"}]
    )
    client.post("/api/v1/progress-review", json=changed)
    assert len(calls) == 2


def test_unknown_occupation_returns_404_envelope():
    response = client.post(
        "/api/v1/progress-review", json=_payload(occupation_id="OCC-NOT-EXIST")
    )

    assert response.status_code == 404
    body = response.json()
    assert body["code"] == 404
    assert "职业不存在" in body["message"]


def test_unknown_skill_returns_422_with_field():
    response = client.post(
        "/api/v1/progress-review", json=_payload(skill_id="SKILL-NOT-EXIST")
    )

    assert response.status_code == 422
    body = response.json()
    assert body["data"]["errors"][0]["field"] == "skill_id"


def test_level_out_of_range_returns_422():
    response = client.post("/api/v1/progress-review", json=_payload(current_level=5))

    assert response.status_code == 422
    assert response.json()["code"] == 422
