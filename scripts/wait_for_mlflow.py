#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""等待 MLflow tracking server 就绪（本地 compose / CI 流水线用）。

MLflow 容器起来后 Postgres 迁移与 gunicorn 启动需要几秒，直接跑训练会撞
"connection refused"。这里轮询 `/health`，超时才失败，比 sleep 固定秒数稳。

用法：
    python scripts/wait_for_mlflow.py --url http://127.0.0.1:5000
"""

from __future__ import annotations

import argparse
import sys
import time
import urllib.error
import urllib.request


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="轮询 MLflow /health 直到就绪")
    parser.add_argument("--url", default="http://127.0.0.1:5000", help="MLflow 根地址")
    parser.add_argument("--timeout", type=float, default=120.0, help="总超时秒数，默认 120")
    parser.add_argument("--interval", type=float, default=2.0, help="轮询间隔秒数，默认 2")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    health = args.url.rstrip("/") + "/health"
    deadline = time.monotonic() + args.timeout
    attempt = 0
    last_error = ""
    while time.monotonic() < deadline:
        attempt += 1
        try:
            with urllib.request.urlopen(health, timeout=5) as response:
                if response.status == 200:
                    print(f"MLflow 就绪：{health}（第 {attempt} 次探测）")
                    return 0
                last_error = f"HTTP {response.status}"
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = str(exc)
        print(f"[wait_for_mlflow] 第 {attempt} 次未就绪：{last_error}")
        time.sleep(args.interval)

    print(f"错误：等待 MLflow 超时（{args.timeout:.0f}s）：{health}；最后错误：{last_error}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
