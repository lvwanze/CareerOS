#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""promote_model.py — 注册表晋升门禁：候选版本 → champion 别名。

默认规则（backend/packages/training/registry.py）：
    * 候选 test_hit_at_5 ≥ 0.95；
    * 有 champion 时，候选不得比 champion 低超过 0.01；
    * champion 指标缺失时 fail closed，不允许"读不到当没退步"。

用法（仓库根目录）：
    python backend/scripts/promote_model.py --version 3
    python backend/scripts/promote_model.py --version 3 --dry-run
    python backend/scripts/promote_model.py --version 3 --force   # 人工兜底，必须写理由

退出码：0 晋升/预演通过；2 门禁拒绝；1 环境或注册表错误。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from packages.training import registry, tracking  # noqa: E402


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="把候选模型版本晋升为 champion（MLflow alias）")
    parser.add_argument("--model-name", default=tracking.DEFAULT_REGISTRY_MODEL, help="注册表模型名")
    parser.add_argument("--version", default=None, help="候选版本号；缺省取注册表最新版本")
    parser.add_argument("--tracking-uri", default=None, help="MLflow tracking URI；缺省读配置/本地 SQLite")
    parser.add_argument("--metric", default=registry.DEFAULT_METRIC, help="门禁指标名，默认 hit_at_5")
    parser.add_argument("--min-metric", type=float, default=registry.DEFAULT_MIN_METRIC, help="候选绝对下限，默认 0.95")
    parser.add_argument(
        "--max-regression",
        type=float,
        default=registry.DEFAULT_MAX_REGRESSION,
        help="相对 champion 允许的最大回退，默认 0.01",
    )
    parser.add_argument("--force", action="store_true", help="人工绕过门禁（仍记录原因，需在复盘里说明）")
    parser.add_argument("--dry-run", action="store_true", help="只打印判定，不移动别名/不写标签")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出判定结果")
    return parser.parse_args(argv)


def _format(value: float | None) -> str:
    return "缺失" if value is None else f"{value:.4f}"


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
        candidate_version = args.version or registry.latest_version(client, args.model_name)
        champion_version = registry.get_alias_version(client, args.model_name, registry.CHAMPION_ALIAS)
        candidate_metrics = registry.get_version_metrics(client, args.model_name, candidate_version)
        champion_metrics = (
            registry.get_version_metrics(client, args.model_name, champion_version) if champion_version else None
        )
        decision = registry.evaluate_promotion(
            candidate_metrics,
            champion_metrics,
            metric=args.metric,
            min_metric=args.min_metric,
            max_regression=args.max_regression,
        )
    except Exception as exc:
        print(f"错误：读取注册表失败：{exc}", file=sys.stderr)
        return 1

    payload = {
        "model_name": args.model_name,
        "tracking_uri": uri,
        "candidate_version": candidate_version,
        "champion_version": champion_version,
        "decision": decision.as_dict(),
        "forced": bool(args.force),
        "dry_run": bool(args.dry_run),
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print("模型注册表晋升门禁")
        print(f"  模型：{args.model_name}")
        print(f"  候选版本：v{candidate_version}（{args.metric}={_format(decision.candidate_metric)}）")
        print(
            f"  champion：v{champion_version}（{args.metric}={_format(decision.champion_metric)}）"
            if champion_version
            else "  champion：无（首次晋升只需满足绝对下限）"
        )
        print(f"  阈值：绝对下限 {decision.min_metric:.4f}；允许回退 {decision.max_regression:.4f}")
        print(f"  结论：{'通过' if decision.promoted else '拒绝'}" + ("（--force 人工放行）" if args.force else ""))
        for reason in decision.reasons:
            print(f"    - {reason}")

    if not decision.promoted and not args.force:
        return 2
    if args.dry_run:
        if not args.json:
            print("预演模式：未修改任何别名或标签。")
        return 0

    now = datetime.now(timezone.utc).isoformat()
    try:
        if champion_version and champion_version != candidate_version:
            registry.set_version_tags(
                client,
                args.model_name,
                champion_version,
                {"promotion.status": "retired", "promotion.retired_at": now},
            )
        registry.set_alias(client, args.model_name, registry.CHAMPION_ALIAS, candidate_version)
        registry.set_version_tags(
            client,
            args.model_name,
            candidate_version,
            {
                "promotion.status": "champion",
                "promotion.promoted_at": now,
                "promotion.previous_champion": champion_version,
                "promotion.candidate_metric": decision.candidate_metric,
                "promotion.champion_metric_before": decision.champion_metric,
                "promotion.decision": "forced" if args.force else "gate_passed",
                "promotion.reasons": "；".join(decision.reasons),
            },
        )
    except Exception as exc:
        print(f"错误：移动 champion 别名失败：{exc}", file=sys.stderr)
        return 1

    if not args.json:
        print(f"已晋升：{args.model_name} v{candidate_version} → alias {registry.CHAMPION_ALIAS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
