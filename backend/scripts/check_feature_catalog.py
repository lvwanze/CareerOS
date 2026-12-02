"""check_feature_catalog.py — 校验特征目录与成品表列名一致（M1-P0-3）

用途：
    1. 保证 configs/feature_catalog.yaml 声明的列名与 data/processed/ 三张 CSV 表头一一对应；
    2. 与生产读取共用同一个解析器（`packages.core.feature_catalog`），
       字段元数据只有一个来源，校验脚本不再自带第三份解析逻辑。

运行：python backend/scripts/check_feature_catalog.py（或在 backend/ 下 `python scripts/check_feature_catalog.py`）
退出码：全部一致 0；不一致或非空错误 1。
"""

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from packages.core import feature_catalog  # noqa: E402

CATALOG = ROOT / "configs" / "feature_catalog.yaml"
PROCESSED = ROOT / "data" / "processed"

TABLES = feature_catalog.CATALOG_TABLES


def load_catalog(path):
    """读取特征目录（解析实现见 packages.core.feature_catalog，两种解析器共用）。"""
    return feature_catalog.load(path)


def csv_header(path):
    with path.open(encoding="utf-8", newline="") as f:
        return next(csv.reader(f))


def main():
    if not CATALOG.exists() or CATALOG.stat().st_size == 0:
        print(f"[FAIL] 特征目录缺失或为空：{CATALOG}")
        return 1
    try:
        catalog = load_catalog(CATALOG)
    except Exception as exc:  # noqa: BLE001
        print(f"[FAIL] 解析特征目录失败：{exc}")
        return 1

    tables = catalog.get("tables") or {}
    ok = True
    for name in TABLES:
        declared = [c["name"] for c in (tables.get(name) or {}).get("columns", [])]
        header = csv_header(PROCESSED / name)
        if declared == header:
            print(f"[OK] {name}: 目录列 {len(declared)} 个，与表头一一对应")
        else:
            ok = False
            print(f"[FAIL] {name}: 目录列 {declared}")
            print(f"       表头列 {header}")
    if ok:
        print("特征目录校验通过：三张成品表列名与 configs/feature_catalog.yaml 完全一致。")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
