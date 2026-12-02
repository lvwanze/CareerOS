"""特征目录读取层——`backend/configs/feature_catalog.yaml` 的唯一解析入口。

为什么要有这个文件
------------------
M4 要求「特征清单只有一处，代码只从这里取」。原来三张表的列名既写在
`feature_catalog.yaml`，又散落在 matcher / distill 的 `read_csv` 里，
还由 `scripts/check_feature_catalog.py` 用第三份解析器核对。三份定义迟早漂移。
本模块把 YAML 的解析收拢到一个地方：校验脚本与生产读取（`training/feature_source.py`）
共用它，列清单真正只有一个来源。

依赖说明
--------
不强制安装 PyYAML：环境里有就优先用；没有则回退到只支持本文件结构的极简解析
（`tables:` 下 `  xxx.csv:` → `- name: 列名`）。两种方式对当前目录文件给出同一结果，
由 `tests/test_feature_catalog.py` 在两种解析器都可用时对比验证。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Final

from packages.core.settings import BACKEND_DIR

#: 唯一特征目录文件；生产代码不传路径时读它。
CATALOG_PATH: Final = BACKEND_DIR / "configs" / "feature_catalog.yaml"

#: 契约里登记的三张成品表（与 manifest.files 一致）。
CATALOG_TABLES: Final = ("occupations.csv", "skills.csv", "occupation_skills.csv")


def _parse_with_regex(text: str) -> dict[str, Any]:
    """极简解析：只提取 tables: 段落到下一个顶层键之间的表名与列名。"""
    match = re.search(r"^tables:\s*$(.*?)^forbidden_columns:", text, re.M | re.S)
    if not match:
        raise ValueError("feature_catalog.yaml 缺少 tables: 段落")
    block = match.group(1)
    result: dict[str, dict[str, list[dict[str, str]]]] = {}
    current_table: str | None = None
    for line in block.splitlines():
        table_match = re.match(r"^  ([\w.]+\.csv):\s*$", line)
        if table_match:
            current_table = table_match.group(1)
            result[current_table] = {"columns": []}
            continue
        column_match = re.match(r"^\s+- name:\s*(\S+)", line)
        if column_match and current_table:
            result[current_table]["columns"].append({"name": column_match.group(1)})
    return {"tables": result}


def load(path: str | Path | None = None) -> dict[str, Any]:
    """读取特征目录。优先 PyYAML，缺失时回退极简解析。

    Args:
        path: YAML 文件路径；None 时读入库的 `backend/configs/feature_catalog.yaml`。

    Raises:
        FileNotFoundError: 路径不存在。
        ValueError: 文件结构不合法（缺 tables: 段落、顶层不是对象等）。
    """
    target = Path(path) if path is not None else CATALOG_PATH
    if not target.is_file():
        raise FileNotFoundError(f"特征目录不存在：{target}")
    text = target.read_text(encoding="utf-8")
    try:
        import yaml  # type: ignore
    except ImportError:
        return _parse_with_regex(text)
    catalog = yaml.safe_load(text)
    if not isinstance(catalog, dict):
        raise ValueError(f"特征目录顶层必须是对象，实际是 {type(catalog).__name__}")
    return catalog


def table_columns(table: str, catalog: dict[str, Any] | None = None) -> list[str]:
    """返回某张表声明的列名（按目录顺序），供读取代码作 `usecols`。

    Args:
        table: 表文件名，如 `occupations.csv`。
        catalog: 已加载的目录；None 时现读默认文件（便于测试注入临时目录）。

    Raises:
        KeyError: 目录里没有这张表，或表下没有 columns。
    """
    data = catalog if catalog is not None else load()
    tables = data.get("tables") or {}
    entry = tables.get(table)
    if not entry or not entry.get("columns"):
        raise KeyError(f"特征目录未声明表或列：{table}；已声明 {sorted(tables)}")
    columns = [column["name"] for column in entry["columns"]]
    if not all(isinstance(name, str) and name for name in columns):
        raise ValueError(f"特征目录 {table} 存在空列名或非字符串列名：{columns}")
    return columns
