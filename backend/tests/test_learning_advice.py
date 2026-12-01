"""学习建议接口（/api/v1/learning-advice）测试。

LLM 路径用 monkeypatch 伪造，不发真实网络请求；
未配置密钥时的降级路径（source=fallback）是本接口的兜底承诺，必须始终可用。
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
        "evidence_level": "self",
    }
    payload.update(overrides)
    return payload


def setup_function() -> None:
    advice_module._CACHE.clear()


def test_fallback_when_llm_not_configured(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)

    response = client.post("/api/v1/learning-advice", json=_payload())

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    data = body["data"]
    assert data["source"] == "fallback"
    assert data["model"] is None
    assert "学习目标" in data["advice"]
    assert "分阶段规划" in data["advice"]
    assert "如何记录进步" in data["advice"]


def test_ai_source_when_llm_returns_content(monkeypatch):
    calls: list[list[dict]] = []

    def fake_call(messages: list[dict]) -> tuple[str | None, str | None]:
        calls.append(messages)
        return "AI 建议正文", "fake-model"

    monkeypatch.setattr(advice_module, "_call_llm", fake_call)

    response = client.post("/api/v1/learning-advice", json=_payload())

    data = response.json()["data"]
    assert data["source"] == "ai"
    assert data["advice"] == "AI 建议正文"
    assert data["model"] == "fake-model"
    user_prompt = calls[0][1]["content"]
    assert "用户自评" in user_prompt
    assert "职业要求" in user_prompt


def test_cache_prevents_duplicate_llm_calls(monkeypatch):
    calls: list[int] = []

    def fake_call(messages: list[dict]) -> tuple[str | None, str | None]:
        calls.append(1)
        return "缓存测试", "fake-model"

    monkeypatch.setattr(advice_module, "_call_llm", fake_call)

    client.post("/api/v1/learning-advice", json=_payload())
    client.post("/api/v1/learning-advice", json=_payload())

    assert len(calls) == 1


def test_unknown_occupation_returns_404_envelope():
    response = client.post(
        "/api/v1/learning-advice", json=_payload(occupation_id="OCC-NOT-EXIST")
    )

    assert response.status_code == 404
    body = response.json()
    assert body["code"] == 404
    assert "职业不存在" in body["message"]
    assert body["data"] is None


def test_unknown_skill_returns_422_with_field():
    response = client.post(
        "/api/v1/learning-advice", json=_payload(skill_id="SKILL-NOT-EXIST")
    )

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == 422
    assert body["data"]["errors"][0]["field"] == "skill_id"


def test_level_out_of_range_returns_422():
    response = client.post("/api/v1/learning-advice", json=_payload(current_level=5))

    assert response.status_code == 422
    assert response.json()["code"] == 422


def test_evidence_defaults_to_self_when_omitted(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    payload = _payload()
    payload.pop("evidence_level")

    response = client.post("/api/v1/learning-advice", json=payload)

    assert response.status_code == 200
    assert "只是自述" in response.json()["data"]["advice"]


def test_env_proxy_parse_failure_falls_back_to_direct(monkeypatch):
    """NO_PROXY 含 [::1] 等条目时 httpx 解析代理配置崩溃，应重试直连而不是降级。"""
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    trust_env_values: list[bool] = []

    class _FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"choices": [{"message": {"content": "直连成功"}}]}

    def fake_post(url, *, headers, json, timeout, trust_env=True):
        trust_env_values.append(trust_env)
        if trust_env:
            raise advice_module.httpx.InvalidURL("Invalid port: ':1]'")
        return _FakeResponse()

    monkeypatch.setattr(advice_module.httpx, "post", fake_post)

    content, model = advice_module._call_llm([{"role": "user", "content": "hi"}])

    assert content == "直连成功"
    assert model == advice_module.DEFAULT_MODEL
    assert trust_env_values == [True, False]
