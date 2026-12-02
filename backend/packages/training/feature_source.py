"""按特征目录读取成品表——生产代码取列的入口（M4「代码只从这里取」的落点）。

matcher 与 distill 原来各自 `pd.read_csv` 三张表，列名硬编码在算法源码里；
现在统一走 `read_table`：列清单来自 `backend/configs/feature_catalog.yaml`
（经 `packages.core.feature_catalog` 解析），并用 `usecols` 显式限定。

为什么先读表头再 `usecols`
--------------------------
`usecols` 会静默忽略表里多出来的列；如果目录漏登记一列，算法不会报错，
只会悄悄少读一列（或某列缺失时在别处 KeyError）。这里先比对完整表头与目录
声明，完全一致才读数据，失败信息直接指出两边差异，比质量门更早暴露问题。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
from packages.core import feature_catalog


def read_table(
    processed_dir: str | Path,
    table: str,
    *,
    catalog: dict[str, Any] | None = None,
    **read_csv_kwargs: Any,
) -> pd.DataFrame:
    """读取 `processed_dir/table`，列由特征目录声明。

    Args:
        processed_dir: 含三张成品表的目录（`data/processed`）。
        table: 表文件名，如 `occupations.csv`。
        catalog: 已加载的特征目录；None 时读默认文件（测试可就地注入）。
        **read_csv_kwargs: 原样传给 `pandas.read_csv`（如 dtype）。

    Raises:
        ValueError: 实际表头与目录声明不一致（列缺失、多余或顺序不同）。
    """
    path = Path(processed_dir) / table
    declared = feature_catalog.table_columns(table, catalog=catalog)
    header = pd.read_csv(path, nrows=0).columns.tolist()
    if header != declared:
        raise ValueError(
            f"{table} 表头与特征目录不一致：目录 {declared}，实际 {header}；"
            "请同步 backend/configs/feature_catalog.yaml 与数据表"
        )
    return pd.read_csv(path, usecols=declared, **read_csv_kwargs)
