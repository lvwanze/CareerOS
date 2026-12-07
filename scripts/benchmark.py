#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""推荐接口延迟基线：`POST /api/v1/recommendations` 的 p50 / p95。

口径（写进报告前先读）：
    - 走 `fastapi.testclient.TestClient`，在同一进程内直接进 ASGI，
      **不含**本机回环网络、序列化到 socket、前端渲染的耗时；
    - 固定画像（5 项技能），预热后连续请求；每条的计时包含服务端完整链路
      （校验 → matcher-v1 → 发展树 → 响应序列化）；
    - 报的是基线，不是"性能提升"：换机器、换 Python 版本、换数据表都会变，
      横向比较必须同一口径。

用法（仓库根目录）：
    python scripts/benchmark.py                    # 预热 20 次，测 200 次
    python scripts/benchmark.py --requests 500     # 测 500 次
    python scripts/benchmark.py --output reports/benchmark.json

退出码：0 = 全部请求 200 且信封 code=200；1 = 有请求失败或输出写入失败。
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import platform
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"

# 与 snapshot_openapi.py 相同：脚本自己把 backend 加进搜索路径，只影响本进程。
sys.path.insert(0, str(BACKEND))

from fastapi.testclient import TestClient  # noqa: E402

from packages.service import prediction_log  # noqa: E402
from packages.service.main import app  # noqa: E402

ENDPOINT = "/api/v1/recommendations"

# 固定画像：技能 ID 来自冻结的 skills.csv（28 职业 / 35 技能 / 492 关联）。
# 用固定值而不是随机抽样，保证同一 commit 上重复跑的口径一致。
PAYLOAD = {
    "profile": {
        "user_id": "benchmark",
        "skills": [
            {"skill_id": "SKILL-ONET-2.A.1.a", "self_level": 3},
            {"skill_id": "SKILL-ONET-2.A.2.a", "self_level": 3},
            {"skill_id": "SKILL-ONET-2.B.3.e", "self_level": 3},
            {"skill_id": "SKILL-ONET-2.B.2.i", "self_level": 2},
            {"skill_id": "SKILL-ONET-2.A.1.e", "self_level": 2},
        ],
    }
}


def _percentile(values: list[float], p: float) -> float:
    """线性插值分位数，与 numpy.percentile 的默认口径一致（不引入 numpy 依赖）。"""
    ordered = sorted(values)
    if not ordered:
        return 0.0
    rank = (len(ordered) - 1) * (p / 100.0)
    lower = math.floor(rank)
    upper = math.ceil(rank)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (rank - lower)


def _run(client: TestClient, count: int) -> list[float]:
    samples: list[float] = []
    for _ in range(count):
        started = time.perf_counter()
        response = client.post(ENDPOINT, json=PAYLOAD)
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        if response.status_code != 200 or response.json().get("code") != 200:
            raise RuntimeError(
                f"请求失败：HTTP {response.status_code}，响应 {response.text[:200]}"
            )
        samples.append(elapsed_ms)
    return samples


def main() -> int:
    parser = argparse.ArgumentParser(description="推荐接口延迟基线（进程内 TestClient）")
    parser.add_argument("--requests", type=int, default=200, help="测量请求数（默认 200）")
    parser.add_argument("--warmup", type=int, default=20, help="预热请求数（默认 20）")
    parser.add_argument(
        "--output",
        default="reports/benchmark.json",
        help="结果 JSON 路径，相对仓库根（默认 reports/benchmark.json）",
    )
    args = parser.parse_args()
    if args.requests <= 0 or args.warmup < 0:
        parser.error("--requests 必须 > 0，--warmup 必须 >= 0")

    # 基准测试不污染运行日志与预测回流：业务日志压到 WARNING，
    # predictions.jsonl 指到临时目录。
    logging.getLogger().setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)

    output_path = ROOT / args.output
    with tempfile.TemporaryDirectory(prefix="careeros-benchmark-") as temp_dir:
        original_predictions_path = prediction_log.PREDICTIONS_PATH
        prediction_log.PREDICTIONS_PATH = Path(temp_dir) / "predictions.jsonl"
        try:
            with TestClient(app) as client:
                # 首次请求会触发 matcher 索引/数据读取，预热把它摊掉。
                if args.warmup:
                    _run(client, args.warmup)
                samples = _run(client, args.requests)
        finally:
            prediction_log.PREDICTIONS_PATH = original_predictions_path

    result = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "endpoint": f"POST {ENDPOINT}",
        "transport": "in-process TestClient（httpx ASGI，不含网络与前端渲染）",
        "requests": args.requests,
        "warmup": args.warmup,
        "latency_ms": {
            "p50": round(_percentile(samples, 50), 3),
            "p95": round(_percentile(samples, 95), 3),
            "mean": round(sum(samples) / len(samples), 3),
            "min": round(min(samples), 3),
            "max": round(max(samples), 3),
        },
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
        },
    }

    print(f"接口：{result['endpoint']}（{result['transport']}）")
    print(f"请求：预热 {args.warmup} 次 + 测量 {args.requests} 次")
    print(
        "延迟：p50 {p50} ms / p95 {p95} ms / mean {mean} ms / "
        "min {min} ms / max {max} ms".format(**result["latency_ms"])
    )

    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    except OSError as error:
        print(f"写结果失败：{error}", file=sys.stderr)
        return 1

    print(f"结果：{output_path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
