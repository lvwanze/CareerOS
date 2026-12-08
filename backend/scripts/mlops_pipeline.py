#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""mlops_pipeline.py — 训练 → 深入评估 → 晋升门禁 → 导出 champion 一条流水线。

平台化 MLOps 的离线编排入口。每一步都调用已有脚本，不复制训练/评估逻辑：
    1. 数据指纹预检（与 manifest.json 的 sha256 对齐才继续）；
    2. train_distill.py --register（MLflow run + 注册表 challenger）；
    3. evaluate_deep.py（切片守门，非零即失败）；
    4. promote_model.py（指标门禁，拒绝时退出码 2）；
    5. export_champion.py（导出可部署文件包 + sha256 清单）。

报告默认写 backend/reports/mlops_pipeline.{json,md}；CI 上传为 artifact。
默认把训练产物写到 backend/models_candidate/，不覆盖入库的 backend/models/。

用法（仓库根目录）：
    python backend/scripts/mlops_pipeline.py --tracking-uri http://127.0.0.1:5000
    python backend/scripts/mlops_pipeline.py --skip-deep-eval --skip-promote   # 只训练+记录

退出码：0 成功（晋升或按要求跳过）；2 候选被门禁拒绝；1 预检/训练/评估/导出失败。
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

BACKEND = Path(__file__).resolve().parent.parent
ROOT = BACKEND.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from packages.training import distill, registry, tracking  # noqa: E402


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="CareerOS MLOps 离线流水线")
    parser.add_argument("--tracking-uri", default=None, help="MLflow tracking URI；缺省读配置/本地 SQLite")
    parser.add_argument("--model-name", default=tracking.DEFAULT_REGISTRY_MODEL, help="注册表模型名")
    parser.add_argument("--data-root", default=str(BACKEND / "data"), help="数据根目录，默认 backend/data")
    parser.add_argument(
        "--models-dir",
        default=str(BACKEND / "models_candidate"),
        help="本次训练产物目录，默认 backend/models_candidate（不覆盖入库模型包）",
    )
    parser.add_argument("--reports-dir", default=str(BACKEND / "reports"), help="报告输出目录")
    parser.add_argument(
        "--export-dir",
        default=str(BACKEND / "models_champion"),
        help="champion 导出目录，默认 backend/models_champion",
    )
    parser.add_argument("--per-occupation", type=int, default=None, help="每职业合成画像数（默认读训练配置）")
    parser.add_argument("--seed", type=int, default=None, help="随机种子（默认读训练配置）")
    parser.add_argument("--bootstrap", type=int, default=300, help="深入评估 bootstrap 次数，默认 300（CI 友好）")
    parser.add_argument("--metric", default=registry.DEFAULT_METRIC, help="晋升门禁指标名，默认 hit_at_5")
    parser.add_argument(
        "--min-metric",
        type=float,
        default=registry.DEFAULT_MIN_METRIC,
        help=f"候选绝对下限，默认 {registry.DEFAULT_MIN_METRIC}",
    )
    parser.add_argument(
        "--max-regression",
        type=float,
        default=registry.DEFAULT_MAX_REGRESSION,
        help=f"相对 champion 允许回退，默认 {registry.DEFAULT_MAX_REGRESSION}",
    )
    parser.add_argument("--explain", action="store_true", help="训练时生成 SHAP 解释图（更慢）")
    parser.add_argument("--skip-deep-eval", action="store_true", help="跳过 evaluate_deep.py")
    parser.add_argument("--skip-promote", action="store_true", help="只训练+注册，不晋升/不导出")
    parser.add_argument(
        "--allow-fingerprint-mismatch",
        action="store_true",
        help="数据指纹与 manifest 不一致时仍继续（只用于调查，不应进正式流水线）",
    )
    parser.add_argument(
        "--result-json", default=None, help="流水线报告 JSON 路径；缺省 reports-dir/mlops_pipeline.json"
    )
    return parser.parse_args(argv)


def _redact(text: str) -> str:
    """命令/URI 里如果带 user:pass@host，日志与报告统一打码。"""
    if "://" not in text:
        return text
    try:
        parts = urlsplit(text)
    except ValueError:
        return text
    if parts.username is None and parts.password is None:
        return text
    host = parts.hostname or ""
    if parts.port:
        host = f"{host}:{parts.port}"
    return urlunsplit((parts.scheme, host, parts.path, parts.query, parts.fragment))


def _run_step(name: str, command: list[str], steps: list[dict], *, capture: bool = False) -> int:
    printable = " ".join(_redact(token) for token in command)
    print(f"\n{'=' * 68}\n>>> {name}\n$ {printable}\n{'=' * 68}", flush=True)
    started = time.perf_counter()
    env = os.environ.copy()
    # 子进程统一 UTF-8：Windows 默认 GBK 会把中文 JSON 标签解坏，报告解析就失败。
    env.setdefault("PYTHONIOENCODING", "utf-8")
    completed = subprocess.run(
        command,
        cwd=ROOT,
        check=False,
        capture_output=capture,
        text=capture,
        encoding="utf-8" if capture else None,
        env=env,
    )
    seconds = round(time.perf_counter() - started, 2)
    step = {
        "name": name,
        "command": printable,
        "returncode": completed.returncode,
        "seconds": seconds,
        "status": "passed" if completed.returncode == 0 else "failed",
        "stdout": completed.stdout if capture else "",
    }
    steps.append(step)
    if capture and completed.stdout:
        print(completed.stdout, end="", flush=True)
    if capture and completed.stderr:
        print(completed.stderr, end="", file=sys.stderr, flush=True)
    print(f"<<< {name}：exit={completed.returncode}，{seconds}s", flush=True)
    return completed.returncode


def _write_report(report: dict, result_json: Path, result_md: Path) -> None:
    result_json.parent.mkdir(parents=True, exist_ok=True)
    result_json.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    lines = [
        "# MLOps 流水线报告",
        "",
        f"> 生成时间：{report['generated_at']}",
        f"> 状态：**{report['status']}**",
        f"> tracking：`{_redact(str(report['tracking_uri']))}`",
        f"> 模型：`{report['model_name']}`",
        "",
        "## 1. 步骤",
        "",
        "| 步骤 | 状态 | 退出码 | 耗时(s) |",
        "|---|---|---|---|",
    ]
    for step in report["steps"]:
        lines.append(f"| {step['name']} | {step['status']} | {step['returncode']} | {step['seconds']} |")
    lines.extend(["", "## 2. 数据指纹", "", f"- manifest：{report['data_fingerprint'].get('manifest_version')}"])
    lines.append(f"- 三表 sha256 与 manifest 一致：{report['data_fingerprint'].get('matches_manifest')}")
    candidate = report.get("candidate") or {}
    lines.extend(["", "## 3. 候选模型", ""])
    if candidate:
        lines.append(f"- 注册版本：v{candidate.get('registry_version')}（run `{candidate.get('run_id')}`）")
        lines.append(f"- 测试集 Hit@5：{candidate.get('hit_at_5')}")
    else:
        lines.append("- 未产出（训练未成功）")
    promotion = report.get("promotion") or {}
    lines.extend(["", "## 4. 晋升门禁", ""])
    if promotion:
        lines.append(f"- 结论：{'通过' if promotion.get('promoted') else '拒绝'}")
        lines.append(f"- 候选指标：{promotion.get('candidate_metric')}；champion：{promotion.get('champion_metric')}")
        for reason in promotion.get("reasons") or []:
            lines.append(f"- 原因：{reason}")
    else:
        lines.append("- 未执行")
    export = report.get("export") or {}
    lines.extend(["", "## 5. 导出", ""])
    if export:
        lines.append(f"- 目录：`{export.get('output')}`")
        lines.append(f"- 版本：v{export.get('version')}（alias {export.get('alias')}）")
    else:
        lines.append("- 未执行")
    lines.extend(
        [
            "",
            "---",
            "",
            "边界：线上服务仍读文件包（backend/models/），注册表是治理面；"
            "本流水线导出的 champion 包需按发布流程替换服务包，不自动重启服务。",
        ]
    )
    result_md.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    args = parse_args(argv)
    data_root = Path(args.data_root)
    reports_dir = Path(args.reports_dir)
    models_dir = Path(args.models_dir)
    export_dir = Path(args.export_dir)
    result_json = Path(args.result_json) if args.result_json else reports_dir / "mlops_pipeline.json"
    result_md = result_json.with_suffix(".md")
    tracking_result = reports_dir / "train_tracking.json"

    uri = tracking.resolve_tracking_uri(args.tracking_uri)
    report: dict = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "running",
        "tracking_uri": uri,
        "model_name": args.model_name,
        "reports_dir": str(reports_dir),
        "models_dir": str(models_dir),
        "export_dir": str(export_dir),
        "steps": [],
        "data_fingerprint": {},
        "candidate": {},
        "promotion": {},
        "export": {},
    }

    def finish(status: str, code: int, message: str = "") -> int:
        report["status"] = status
        report["message"] = message
        _write_report(report, result_json, result_md)
        print(f"\n流水线{('：' + status) if status else ''}{('（' + message + '）') if message else ''}")
        print(f"报告：{result_json}")
        return code

    # 0) 数据指纹预检：训练报告本身也标不一致，但流水线不该带着错数据跑完再让人看图。
    fingerprint = distill.data_fingerprint(data_root)
    report["data_fingerprint"] = fingerprint
    print(f"数据指纹：manifest {fingerprint.get('manifest_version')}，一致={fingerprint.get('matches_manifest')}")
    if not fingerprint.get("matches_manifest") and not args.allow_fingerprint_mismatch:
        return finish("failed", 1, "数据 sha256 与 manifest 不一致，先核对数据包")
    report["steps"].append(
        {
            "name": "data-fingerprint",
            "command": "(built-in)",
            "returncode": 0,
            "seconds": 0.0,
            "status": "passed",
        }
    )

    # 1) MLflow 健康检查（HTTP 才需要；本地 SQLite 没有服务可等）
    if uri.startswith(("http://", "https://")):
        health_cmd = [
            sys.executable,
            str(ROOT / "scripts" / "wait_for_mlflow.py"),
            "--url",
            uri,
            "--timeout",
            "120",
        ]
        if _run_step("mlflow-health", health_cmd, report["steps"]) != 0:
            return finish("failed", 1, "MLflow tracking server 未就绪")

    # 2) 训练 + 注册（challenger）
    tracking_result.unlink(missing_ok=True)
    train_cmd = [
        sys.executable,
        str(BACKEND / "scripts" / "train_distill.py"),
        "--register",
        "--tracking-uri",
        uri,
        "--model-name",
        args.model_name,
        "--models-dir",
        str(models_dir),
        "--reports-dir",
        str(reports_dir),
        "--tracking-result",
        str(tracking_result),
    ]
    if args.per_occupation is not None:
        train_cmd.extend(["--per-occupation", str(args.per_occupation)])
    if args.seed is not None:
        train_cmd.extend(["--seed", str(args.seed)])
    if args.explain:
        train_cmd.append("--explain")
    if _run_step("train-register", train_cmd, report["steps"]) != 0:
        return finish("failed", 1, "训练或注册失败")

    try:
        train_result = json.loads(tracking_result.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return finish("failed", 1, f"读不到训练追踪结果：{exc}")
    registry_info = train_result.get("registry") or {}
    candidate_version = registry_info.get("version")
    if not candidate_version:
        return finish("failed", 1, "训练结束但没有注册版本（检查 --register 与 MLflow）")
    candidate_metrics = train_result.get("metrics") or {}
    candidate = {
        "registry_version": candidate_version,
        "run_id": train_result.get("run_id"),
        "hit_at_5": registry.extract_metric(candidate_metrics, args.metric),
        "metrics": candidate_metrics,
    }
    report["candidate"] = candidate

    # 3) 深入评估（切片守门）
    if args.skip_deep_eval:
        report["steps"].append(
            {
                "name": "deep-eval",
                "command": "(skipped)",
                "returncode": 0,
                "seconds": 0.0,
                "status": "skipped",
            }
        )
    else:
        deep_cmd = [
            sys.executable,
            str(BACKEND / "scripts" / "evaluate_deep.py"),
            "--data-root",
            str(data_root),
            "--reports-dir",
            str(reports_dir),
            "--bootstrap",
            str(args.bootstrap),
        ]
        if args.per_occupation is not None:
            deep_cmd.extend(["--per-occupation", str(args.per_occupation)])
        if args.seed is not None:
            deep_cmd.extend(["--seed", str(args.seed)])
        if _run_step("deep-eval", deep_cmd, report["steps"]) != 0:
            return finish("failed", 1, "深入评估/切片守门未通过")

    # 4) 晋升门禁
    if args.skip_promote:
        report["steps"].append(
            {
                "name": "promote",
                "command": "(skipped)",
                "returncode": 0,
                "seconds": 0.0,
                "status": "skipped",
            }
        )
        return finish("trained", 0, "按要求跳过晋升；训练产物与注册版本已保留")

    promote_cmd = [
        sys.executable,
        str(BACKEND / "scripts" / "promote_model.py"),
        "--tracking-uri",
        uri,
        "--model-name",
        args.model_name,
        "--version",
        candidate_version,
        "--metric",
        args.metric,
        "--min-metric",
        str(args.min_metric),
        "--max-regression",
        str(args.max_regression),
        "--json",
    ]
    promote_code = _run_step("promote", promote_cmd, report["steps"], capture=True)
    decision_payload: dict = {}
    try:
        decision_payload = json.loads(report["steps"][-1].get("stdout") or "{}")
    except json.JSONDecodeError:
        decision_payload = {}
    decision = decision_payload.get("decision") or {}
    if promote_code == 2:
        report["promotion"] = {
            "promoted": False,
            "candidate_metric": decision.get("candidate_metric"),
            "champion_metric": decision.get("champion_metric"),
            "reasons": decision.get("reasons") or ["promote_model.py 门禁拒绝，详见步骤输出"],
        }
        return finish("rejected", 2, "候选未通过晋升门禁（champion 未移动）")
    if promote_code != 0:
        return finish("failed", 1, "晋升命令执行失败")
    report["promotion"] = {
        "promoted": True,
        "candidate_metric": decision.get("candidate_metric"),
        "champion_metric": decision.get("champion_metric"),
        "candidate_version": decision_payload.get("candidate_version"),
        "champion_version_before": decision_payload.get("champion_version"),
        "reasons": [],
    }

    # 5) 导出 champion 文件包
    export_cmd = [
        sys.executable,
        str(BACKEND / "scripts" / "export_champion.py"),
        "--tracking-uri",
        uri,
        "--model-name",
        args.model_name,
        "--output",
        str(export_dir),
    ]
    if _run_step("export-champion", export_cmd, report["steps"]) != 0:
        return finish("failed", 1, "champion 导出失败")
    report["export"] = {"output": str(export_dir), "version": candidate_version, "alias": "champion"}

    return finish("promoted", 0, "候选已晋升并导出 champion 模型包")


if __name__ == "__main__":
    raise SystemExit(main())
