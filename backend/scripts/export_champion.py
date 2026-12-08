#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""export_champion.py — 把注册表 champion 版本导出成可部署的模型包目录。

线上服务仍然只读文件包（不 import mlflow）；注册表负责治理，导出物负责交付。
导出目录包含 model.pkl、bundle_meta.json 与 export_manifest.json（sha256 清单），
默认写 backend/models_champion/（.gitignore 已排除，避免覆盖入库的 backend/models）。

用法（仓库根目录）：
    python backend/scripts/export_champion.py
    python backend/scripts/export_champion.py --output backend/models_champion --version 3

退出码：0 成功；2 没有可导出的版本/产物；1 环境或下载错误。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from packages.training import registry, tracking  # noqa: E402
from packages.training.bundle import load_bundle  # noqa: E402


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="导出 MLflow 注册表 champion 模型包")
    parser.add_argument("--model-name", default=tracking.DEFAULT_REGISTRY_MODEL, help="注册表模型名")
    parser.add_argument("--alias", default=registry.CHAMPION_ALIAS, help="要导出的别名，默认 champion")
    parser.add_argument("--version", default=None, help="显式版本号；缺省取别名当前指向的版本")
    parser.add_argument("--tracking-uri", default=None, help="MLflow tracking URI；缺省读配置/本地 SQLite")
    parser.add_argument(
        "--output",
        default=str(BACKEND / "models_champion"),
        help="导出目录，默认 backend/models_champion",
    )
    return parser.parse_args(argv)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _find_bundle_root(downloaded: Path) -> Path:
    """download_artifacts 可能返回 bundle 目录本身，也可能返回其父目录。"""
    if (downloaded / "model.pkl").is_file() and (downloaded / "bundle_meta.json").is_file():
        return downloaded
    matches = sorted(downloaded.rglob("model.pkl"))
    for candidate in matches:
        parent = candidate.parent
        if (parent / "bundle_meta.json").is_file():
            return parent
    raise FileNotFoundError(f"下载的 artifact 里找不到 model.pkl + bundle_meta.json：{downloaded}")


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
        version = args.version or registry.get_alias_version(client, args.model_name, args.alias)
        if not version:
            print(f"错误：{args.model_name} 没有 alias {args.alias}，也没有显式 --version", file=sys.stderr)
            return 2
        model_version = client.get_model_version(args.model_name, version)
        run_id = getattr(model_version, "run_id", None)
        if not run_id:
            print(f"错误：注册版本 v{version} 没有关联 run_id，无法下载 bundle", file=sys.stderr)
            return 2
    except Exception as exc:
        print(f"错误：读取注册表失败：{exc}", file=sys.stderr)
        return 1

    output = Path(args.output)
    try:
        with tempfile.TemporaryDirectory(prefix="careeros-export-") as tmp:
            downloaded = Path(client.download_artifacts(run_id, "bundle", dst_path=tmp))
            source = _find_bundle_root(downloaded)
            # 先下到临时目录，校验通过后再落 output，避免半成品覆盖旧包。
            staged = Path(tmp) / "staged"
            staged.mkdir()
            shutil.copy2(source / "model.pkl", staged / "model.pkl")
            shutil.copy2(source / "bundle_meta.json", staged / "bundle_meta.json")
            _, meta = load_bundle(staged)
            output.mkdir(parents=True, exist_ok=True)
            shutil.copy2(staged / "model.pkl", output / "model.pkl")
            shutil.copy2(staged / "bundle_meta.json", output / "bundle_meta.json")
    except Exception as exc:
        print(f"错误：导出失败：{exc}", file=sys.stderr)
        return 1

    files = {
        name: {"sha256": _sha256(output / name), "bytes": (output / name).stat().st_size}
        for name in ("model.pkl", "bundle_meta.json")
    }
    manifest = {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "tracking_uri": uri,
        "model_name": args.model_name,
        "version": version,
        "alias": args.alias,
        "run_id": run_id,
        "bundle_version": meta.get("model_version"),
        "data_manifest_version": (meta.get("data_fingerprint") or {}).get("manifest_version"),
        "files": files,
    }
    (output / "export_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    print(f"已导出 {args.model_name} v{version}（alias {args.alias}，run {run_id}）")
    print(f"模型包：{output / 'model.pkl'}")
    print(f"元数据：{output / 'bundle_meta.json'}")
    print(f"导出清单：{output / 'export_manifest.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
