# -*- coding: utf-8 -*-
# @File       : test_request_id_trace.py
# @Path       : backend/tests/test_request_id_trace.py
# @Project    : CareerOS
# @Author     : 2428324206代旭
# @Date       : 2026-11-30 11:20:00
# @Version    : v1.0.0
"""request_id 三处一致的回归测试（收尾清单 M3 第 2 条）。

背景：中间件给每个请求分配 request_id 之后，响应头 `X-Request-ID` 与响应体
顶层 `request_id` 走的是两条路径（前者中间件直接写 header，后者 ApiResponse
构造时从 contextvar 取）。2026-11-26 人工实测过一次三处相同，但没有任何测试
守着——之后谁改中间件或改信封，都可能让两者分叉而 CI 全绿。这个文件把
「同一次请求、同一个 id、三处都一样」固化成断言。

为什么不用 caplog：request_id 并不在 LogRecord 的属性上，是 JsonLineFormatter
在格式化时从 contextvar 读取的；中间件在请求结束时已经 reset 了 contextvar，
等测试跑完再去读只会拿到默认值 "-"。所以必须在 emit 那一刻就格式化，
拿到的才是真正打到 stdout 的那一行。
"""
import json
import logging

from fastapi.testclient import TestClient
from packages.service.logging_conf import JsonLineFormatter
from packages.service.main import app

client = TestClient(app)

BUSINESS_LOGGER = "packages.training.matcher"

PROFILE = {
    "profile": {
        "user_id": "trace-test",
        "skills": [{"skill_id": "SKILL-ONET-2.A.1.a", "self_level": 2}],
    }
}


class _JsonLineCollector(logging.Handler):
    """挂到 root 上，把业务日志行按真实格式器转成 dict 收集起来。"""

    def __init__(self):
        super().__init__(level=logging.INFO)
        self.lines = []
        self._formatter = JsonLineFormatter()

    def emit(self, record):
        self.lines.append(json.loads(self._formatter.format(record)))


def _collect(call):
    """执行一次请求，同时收集这次请求期间产生的业务日志行。"""
    collector = _JsonLineCollector()
    root = logging.getLogger()
    root.addHandler(collector)
    try:
        response = call()
    finally:
        root.removeHandler(collector)
    return response, collector.lines


def test_request_id_matches_header_body_and_log_line():
    """响应头、响应体、业务日志行三者必须是同一个 req_ 开头的 id。"""
    response, lines = _collect(
        lambda: client.post("/api/v1/recommendations", json=PROFILE)
    )

    assert response.status_code == 200
    header_id = response.headers["x-request-id"]
    body_id = response.json()["request_id"]
    business_lines = [line for line in lines if line["logger"] == BUSINESS_LOGGER]

    assert header_id.startswith("req_"), f"request_id 格式不对：{header_id}"
    assert body_id == header_id, f"响应体 {body_id} 与响应头 {header_id} 不一致"
    assert business_lines, "推荐成功必须留下一条 matcher 业务日志"
    # 用集合比较：matcher 一次请求可能打多行，但 id 只能有一个
    assert {line["request_id"] for line in business_lines} == {header_id}, (
        f"日志行 request_id 与响应头不一致：{business_lines}"
    )


def test_inbound_request_id_is_reused():
    """入站已带 X-Request-ID 时原样复用（网关/前端排查链路要对得上）。"""
    incoming = "req_from_gateway"
    response, lines = _collect(
        lambda: client.post(
            "/api/v1/recommendations", json=PROFILE, headers={"X-Request-ID": incoming}
        )
    )

    assert response.status_code == 200
    assert response.headers["x-request-id"] == incoming
    assert response.json()["request_id"] == incoming
    business_ids = {
        line["request_id"] for line in lines if line["logger"] == BUSINESS_LOGGER
    }
    assert business_ids == {incoming}


def test_two_requests_do_not_share_request_id():
    """contextvar 必须每次请求都还原，否则复用线程时会串号。"""
    first, _ = _collect(lambda: client.post("/api/v1/recommendations", json=PROFILE))
    second, _ = _collect(lambda: client.post("/api/v1/recommendations", json=PROFILE))

    assert first.headers["x-request-id"] != second.headers["x-request-id"]
