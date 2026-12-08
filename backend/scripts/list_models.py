#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""list_models.py — 查看注册表版本、别名与关键指标（运维排障用）。

用法（仓库根目录）：
    python backend/scripts/list_models.py
    python backend/scripts/list_models.py --tracking-uri http://127.0.0.1:5000

只读，不移动任何别名。指标取注册版本关联 run 的 ``test_hit_at_5``；
没有 run_id 的版本如实显示「—」，不猜。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from packages.training import registry, tracking  # noqa: E402


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="列出 MLflow 注册表模型版本与别名")
    parser.add_argument("--model-name", default=tracking.DEFAULT_REGISTRY_MODEL, help="注册表模型名")
    parser.add_argument("--tracking-uri", default=None, help="MLflow tracking URI；缺省读配置/本地 SQLite")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    if not tracking.mlflow_available():
        print(f"错误：未安装 mlflow。安装：{tracking.INSTALL_HINT}", file=sys.stderr)
        return 1

    import mlflow

    uri = tracking.resolve_tracking_uri(args.tracking_uri)
    mlflow.set_tracking_uri(uri)
    client = mlflow.tracking.MlflowClient()

    try:
        versions = client.search_model_versions(f"name='{args.model_name}'")
    except Exception as exc:
        print(f"错误：读取注册表失败：{exc}", file=sys.stderr)
        return 1
    if not versions:
        print(f"注册表里没有模型 {args.model_name}（tracking: {uri}）")
        return 0

    champion = registry.get_alias_version(client, args.model_name, registry.CHAMPION_ALIAS)
    challenger = registry.get_alias_version(client, args.model_name, registry.CHALLENGER_ALIAS)
    rows = []
    for item in sorted(versions, key=lambda row: int(row.version)):
        metrics = registry.get_version_metrics(client, args.model_name, str(item.version))
        hit_at_5 = registry.extract_metric(metrics)
        aliases = []
        if str(item.version) == champion:
            aliases.append("champion")
        if str(item.version) == challenger:
            aliases.append("challenger")
        rows.append(
            {
                "version": str(item.version),
                "run_id": getattr(item, "run_id", "") or "—",
                "hit_at_5": "—" if hit_at_5 is None else f"{hit_at_5:.4f}",
                "aliases": ",".join(aliases) or "—",
                "status": getattr(item, "status", ""),
            }
        )

    print(f"模型：{args.model_name}（tracking: {uri}）")
    print(f"{'版本':<6} {'Hit@5':<8} {'别名':<16} {'状态':<10} run_id")
    for row in rows:
        print(f"{row['version']:<6} {row['hit_at_5']:<8} {row['aliases']:<16} {row['status']:<10} {row['run_id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
